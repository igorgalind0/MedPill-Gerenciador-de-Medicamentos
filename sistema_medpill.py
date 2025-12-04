import cv2
import numpy as np
from flask import Flask, Response, jsonify, request
from flask_cors import CORS
import requests
import threading
import time
import sys
from datetime import datetime
from deteccao_box import DetectorBoundingBox

app = Flask(__name__)
CORS(app)

class ConfigSistema:
    def __init__(self):
        # ← CONFIGURE AQUI
        self.ESP32S_IP = "0" # IP do ESP32
        self.ESP32CAM_IP = "0" # IP da ESP32CAM
        
        # Hardware
        self.camera = None
        self.esp32s_online = False
        self.esp32cam_online = False
        
        # Detector BoundingBox
        self.detector = DetectorBoundingBox(num_slots=4)
        self.detector_calibrado = False
        
        # Estado do sistema
        self.horarios_remedio = {}
        self.slots_detectados = {1: False, 2: False, 3: False, 4: False}
        self.historico_tomadas = []
        self.alarmes_ja_tocaram = {}  # {slot_id: "HH:MM"} - registra qual horário já tocou
        self.alarme_ativo = False
        self.compartimento_alarme = None
        
        # Stream
        self.last_frame = None
        self.detector_running = False
        self.system_running = True
        
        # Thread safety
        self.lock = threading.Lock()

config = ConfigSistema()

# CONEXÃO COM HARDWARE

def conectar_esp32s():
    """Conecta ao ESP32S via WiFi"""
    print("\n🔌 Conectando ESP32S...")
    print(f"   URL: {config.ESP32S_IP}")
    
    try:
        response = requests.get(f"{config.ESP32S_IP}/ping", timeout=5)
        
        if response.status_code == 200 and "PONG" in response.text:
            config.esp32s_online = True
            print("✅ ESP32S conectado!")
            
            try:
                status = requests.get(f"{config.ESP32S_IP}/status", timeout=3).json()
                print(f"   IP: {status['ip']}")
                print(f"   Sinal: {status['rssi']} dBm")
            except:
                pass
            
            return True
    except Exception as e:
        print(f"❌ ESP32S não conectado: {e}")
    
    config.esp32s_online = False
    return False

def conectar_esp32cam():
    """Conecta à ESP32CAM via WiFi"""
    print("\n📹 Conectando ESP32CAM...")
    print(f"   URL: {config.ESP32CAM_IP}")
    
    try:
        cap = cv2.VideoCapture(config.ESP32CAM_IP, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        time.sleep(2)
        
        if cap.isOpened():
            for _ in range(10):
                ret, frame = cap.read()
                if ret and frame is not None and frame.size > 0:
                    config.camera = cap
                    config.esp32cam_online = True
                    print("✅ ESP32CAM conectada!")
                    print(f"   Resolução: {frame.shape[1]}x{frame.shape[0]}")
                    return True
                time.sleep(0.5)
            
            cap.release()
            print("❌ Não conseguiu obter frames válidos")
            return False
        
        print("❌ ESP32CAM não responde")
        return False
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

# CONTROLE DE ALARMES (THREAD SEPARADA)

def ativar_alarme_async(slot_id):
    """Ativa alarme em thread separada para não travar"""
    def _ativar():
        try:
            if not config.esp32s_online:
                print(f"   ⚠️ ESP32S offline! Não pode ativar alarme C{slot_id}")
                return
            
            print(f"\n🔔 Ativando alarme para C{slot_id}...")
            response = requests.get(
                f"{config.ESP32S_IP}/alarme",
                params={'comp': slot_id},
                timeout=5
            )
            
            if response.status_code == 200:
                with config.lock:
                    config.alarme_ativo = True
                    config.compartimento_alarme = slot_id
                print(f"   ✅ Alarme C{slot_id} ativado!")
            else:
                print(f"   ⚠️ Erro HTTP {response.status_code}")
                
        except Exception as e:
            print(f"   ❌ Erro ao ativar alarme C{slot_id}: {e}")
    
    # Executa em thread separada
    threading.Thread(target=_ativar, daemon=True).start()

def desligar_alarme_async():
    """Desliga alarme em thread separada"""
    def _desligar():
        try:
            if not config.esp32s_online:
                print("   ⚠️ ESP32S offline!")
                return
            
            print("\n🔕 Desligando alarme...")
            response = requests.get(f"{config.ESP32S_IP}/off", timeout=5)
            
            if response.status_code == 200:
                with config.lock:
                    config.alarme_ativo = False
                    config.compartimento_alarme = None
                print("   ✅ Alarme desligado!")
            else:
                print(f"   ⚠️ Erro HTTP {response.status_code}")
                
        except Exception as e:
            print(f"   ❌ Erro ao desligar alarme: {e}")
    
    # Executa em thread separada
    threading.Thread(target=_desligar, daemon=True).start()

def registrar_tomada(slot_id, remedio, horario):
    """Registra que o remédio foi tomado"""
    tomada = {
        'slot': slot_id,
        'remedio': remedio,
        'horario': horario,
        'timestamp': datetime.now().isoformat()
    }
    
    with config.lock:
        config.historico_tomadas.append(tomada)
    
    print(f"📝 Registrado: C{slot_id} - {remedio} às {horario}")

# DETECTOR THREAD (NUNCA PARA)

def detector_loop():
    """
    Thread do detector - roda continuamente
    """
    print("\n▶️ Iniciando detector thread...")
    
    if config.camera is None:
        print("❌ Câmera não disponível!")
        return
    
    # CALIBRAÇÃO
    print("\n" + "="*60)
    print("🔄 CALIBRAÇÃO AUTOMÁTICA")
    print("="*60)
    print("⚠️  DEIXE TODOS OS SLOTS VAZIOS!")
    print("   Calibrando em 5 segundos...")
    print("="*60)
    
    for i in range(5, 0, -1):
        print(f"   {i}...")
        time.sleep(1)
    
    if config.detector.calibrar(config.camera):
        config.detector_calibrado = True
        print("\n✅ DETECTOR CALIBRADO!")
        print("   Agora pode colocar remédios nos slots")
        print("="*60 + "\n")
    else:
        print("\n❌ FALHA NA CALIBRAÇÃO!")
        return
    
    frame_count = 0
    erros_consecutivos = 0
    
    # LOOP INFINITO DO DETECTOR
    while config.system_running:
        try:
            if config.camera is None or not config.camera.isOpened():
                print("⚠️ Câmera desconectada!")
                erros_consecutivos += 1
                if erros_consecutivos > 10:
                    print("❌ Muitos erros, tentando reconectar...")
                    if conectar_esp32cam():
                        erros_consecutivos = 0
                    else:
                        time.sleep(5)
                time.sleep(1)
                continue
            
            ret, frame = config.camera.read()
            
            if not ret or frame is None:
                erros_consecutivos += 1
                if erros_consecutivos > 10:
                    print("⚠️ Não consegue ler frames")
                time.sleep(0.05)
                continue
            
            # Reset erros
            erros_consecutivos = 0
            frame_count += 1
            
            # DETECTA ESTADOS
            estados = config.detector.detectar_slots(frame)
            
            # Pega horários para exibir
            with config.lock:
                horarios_exibir = config.horarios_remedio.copy()
            
            # DESENHA VISUALIZAÇÃO
            frame_vis = config.detector.desenhar_visualizacao(frame, estados)
            
            h, w = frame_vis.shape[:2]
            
            # Indicador de alarme
            if config.alarme_ativo:
                cv2.rectangle(frame_vis, (w//2-180, h-70), (w//2+180, h-10), (0, 0, 255), -1)
                cv2.putText(frame_vis, "ALARME ATIVO!", (w//2-150, h-30),
                           cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 4)
            
            # ATUALIZA ESTADO GLOBAL
            with config.lock:
                config.slots_detectados = estados.copy()
                
                # Codifica frame
                try:
                    ret2, buf = cv2.imencode('.jpg', frame_vis, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    if ret2:
                        config.last_frame = buf.tobytes()
                except:
                    pass
            
            # Debug
            if frame_count % 90 == 0:
                print(f"\n📊 Frame {frame_count}:")
                for slot_id, ocupado in estados.items():
                    print(f"   C{slot_id}: {'🟢 OCUPADO' if ocupado else '🔴 VAZIO'}")
            
            time.sleep(0.03)
            
        except Exception as e:
            print(f"⚠️ Erro no detector: {e}")
            erros_consecutivos += 1
            time.sleep(0.5)
    
    print("◼️ Detector finalizado")

# MONITOR DE HORÁRIOS (THREAD SEPARADA)

def monitor_horarios():
    """
    Thread que monitora horários e controla alarmes
    """
    print("🕐 Monitor de horários iniciado")
    
    ultimo_estado_slots = {1: False, 2: False, 3: False, 4: False}
    
    while config.system_running:
        try:
            agora = datetime.now()
            hora_atual = agora.strftime('%H:%M')
            
            with config.lock:
                slots_atuais = config.slots_detectados.copy()
                horarios = config.horarios_remedio.copy()
                alarme_ativo = config.alarme_ativo
                comp_alarme = config.compartimento_alarme
            
            # VERIFICA CADA SLOT CADASTRADO
            for slot_id, info in horarios.items():
                horario_remedio = info['horario']
                
                # CHEGOU O HORÁRIO?
                if horario_remedio == hora_atual:
                    # JÁ TOCOU NESTE HORÁRIO HOJE?
                    if config.alarmes_ja_tocaram.get(slot_id) == hora_atual:
                        continue  # Já tocou, pula
                    
                    # SLOT ESTÁ OCUPADO? (remédio não foi tomado)
                    if slots_atuais.get(slot_id, False):
                        print(f"\n⏰ HORÁRIO C{slot_id} CHEGOU!")
                        print(f"   Remédio: {info['remedio']}")
                        print(f"   Status: OCUPADO → Ativando alarme")
                        
                        ativar_alarme_async(slot_id)
                        
                        with config.lock:
                            config.alarmes_ja_tocaram[slot_id] = hora_atual
                    else:
                        # Slot já está vazio
                        print(f"\n✅ C{slot_id} já está vazio às {hora_atual}")
                        registrar_tomada(slot_id, info['remedio'], hora_atual)
                        
                        with config.lock:
                            config.alarmes_ja_tocaram[slot_id] = hora_atual
            
            # SE ALARME ESTÁ ATIVO, MONITORA SE REMÉDIO FOI RETIRADO
            if alarme_ativo and comp_alarme:
                slot_estado_atual = slots_atuais.get(comp_alarme, True)
                slot_estado_anterior = ultimo_estado_slots.get(comp_alarme, True)
                
                # MUDOU DE OCUPADO → VAZIO?
                if slot_estado_anterior and not slot_estado_atual:
                    print(f"\n✅ C{comp_alarme} FICOU VAZIO!")
                    print("   Remédio foi retirado → Desligando alarme")
                    
                    desligar_alarme_async()
                    
                    info = horarios.get(comp_alarme)
                    if info:
                        registrar_tomada(comp_alarme, info['remedio'], hora_atual)
            
            # ATUALIZA ESTADO ANTERIOR
            ultimo_estado_slots = slots_atuais.copy()
            
            # LIMPA ALARMES DE MINUTOS PASSADOS
            with config.lock:
                for slot_id in list(config.alarmes_ja_tocaram.keys()):
                    if config.alarmes_ja_tocaram[slot_id] != hora_atual:
                        # Passou 1 minuto, pode tocar de novo se necessário
                        del config.alarmes_ja_tocaram[slot_id]
            
            time.sleep(2)  # Verifica a cada 2 segundos
            
        except Exception as e:
            print(f"⚠️ Erro no monitor: {e}")
            import traceback
            traceback.print_exc()
            time.sleep(5)
    
    print("◼️ Monitor finalizado")

# STREAM DE VÍDEO

def gerar_frames():
    """Gera frames para streaming HTTP"""
    while config.system_running:
        with config.lock:
            frame_bytes = config.last_frame
        
        if frame_bytes:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        else:
            blank = np.zeros((240, 320, 3), dtype=np.uint8)
            cv2.putText(blank, "Aguardando...", (50, 120),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            ret, buf = cv2.imencode('.jpg', blank, [cv2.IMWRITE_JPEG_QUALITY, 60])
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
        
        time.sleep(0.05)

@app.route('/video_feed')
def video_feed():
    """Endpoint para stream de vídeo"""
    return Response(gerar_frames(),
                   mimetype='multipart/x-mixed-replace; boundary=frame')

# API REST

@app.route('/api/status')
def api_status():
    """Status completo do sistema"""
    with config.lock:
        return jsonify({
            'esp32s_online': config.esp32s_online,
            'esp32cam_online': config.esp32cam_online,
            'detector_calibrado': config.detector_calibrado,
            'slots': config.slots_detectados,
            'horarios': config.horarios_remedio,
            'alarme_ativo': config.alarme_ativo,
            'compartimento_alarme': config.compartimento_alarme,
            'historico': config.historico_tomadas[-20:],
            'timestamp': datetime.now().isoformat()
        })

@app.route('/api/cadastrar', methods=['POST'])
def cadastrar_remedio():
    """Cadastra horário de remédio"""
    try:
        dados = request.json
        slot_id = int(dados['compartimento'])
        remedio = dados['remedio']
        horario = dados['horario']
        
        with config.lock:
            config.horarios_remedio[slot_id] = {
                'remedio': remedio,
                'horario': horario,
                'compartimento': slot_id
            }
        
        print(f"\n✅ Cadastrado: C{slot_id} - {remedio} às {horario}")
        return jsonify({'success': True, 'message': 'Remédio cadastrado!'})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/api/remover', methods=['POST'])
def remover_remedio():
    """Remove cadastro de remédio"""
    try:
        dados = request.json
        slot_id = int(dados['compartimento'])
        
        with config.lock:
            if slot_id in config.horarios_remedio:
                info = config.horarios_remedio[slot_id]
                del config.horarios_remedio[slot_id]
                print(f"\n🗑️ Removido: C{slot_id} - {info['remedio']}")
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/api/desligar_alarme', methods=['POST'])
def api_desligar_alarme():
    """Desliga alarme manualmente"""
    desligar_alarme_async()
    return jsonify({'success': True})

@app.route('/api/testar_alarme', methods=['POST'])
def testar_alarme():
    """Testa alarme"""
    try:
        dados = request.json or {}
        slot_id = int(dados.get('compartimento', 1))
        ativar_alarme_async(slot_id)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/api/recalibrar', methods=['POST'])
def recalibrar():
    """Recalibra o detector"""
    try:
        if config.camera and config.detector_calibrado:
            print("\n🔄 Recalibrando detector...")
            print("⚠️  Deixe os slots VAZIOS!")
            
            def recalibrar_thread():
                time.sleep(3)
                config.detector.calibrar(config.camera)
                print("✅ Recalibração concluída!")
            
            threading.Thread(target=recalibrar_thread, daemon=True).start()
            return jsonify({'success': True, 'message': 'Recalibração iniciada'})
        else:
            return jsonify({'success': False, 'error': 'Detector não disponível'}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# INICIALIZAÇÃO

def inicializar_sistema():
    """Inicializa todo o sistema"""
    print("\n" + "="*60)
    print("🏥 MEDPILL - SISTEMA COMPLETO")
    print("="*60)
    
    print("\n📡 CONECTANDO HARDWARE...")
    print("-" * 60)
    
    esp32s_ok = conectar_esp32s()
    esp32cam_ok = conectar_esp32cam()
    
    if not esp32s_ok and not esp32cam_ok:
        print("\n❌ NENHUM DISPOSITIVO CONECTADO!")
        try:
            resp = input("\nContinuar mesmo assim? (s/n): ").strip().lower()
            if resp != 's':
                sys.exit(0)
        except:
            pass
    
    # INICIA THREADS
    if esp32cam_ok and config.camera:
        t_detector = threading.Thread(target=detector_loop, daemon=True)
        t_detector.start()
        print("✅ Thread do detector iniciada")
    
    t_monitor = threading.Thread(target=monitor_horarios, daemon=True)
    t_monitor.start()
    print("✅ Thread do monitor iniciada")
    
    print("\n" + "="*60)
    print("✅ SISTEMA INICIADO!")
    print("="*60)
    print("\n🌐 ACESSE:")
    print("   Interface: Abra index.html no navegador")
    print("   API: http://localhost:5000/api/status")
    
    if esp32cam_ok:
        print("   Vídeo: http://localhost:5000/video_feed")
    
    print("\n💡 Pressione CTRL+C para encerrar")
    print("="*60 + "\n")

# EXECUÇÃO

if __name__ == '__main__':
    try:
        inicializar_sistema()
        app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
    except KeyboardInterrupt:
        print("\n\n🛑 Encerrando...")
        
        config.system_running = False
        
        if config.esp32s_online:
            desligar_alarme_async()
            time.sleep(1)
        
        if config.camera:
            config.camera.release()
        
        print("✅ Sistema encerrado!\n")
        sys.exit(0)