"""
Sistema de Detecção com BoundingBox - VERSÃO FINAL
- Define 4 BoundingBoxes fixas na tela
- Calibra automaticamente o "vazio" de cada slot
- Compara diferença de imagem: mudança = OCUPADO
"""

import cv2
import numpy as np
import time

class DetectorBoundingBox:
    def __init__(self, num_slots=4):
        self.num_slots = num_slots
        
        # Referência do estado VAZIO (calibrado no início)
        self.baseline_frames = {}
        self.calibrado = False
        
        # Parâmetros de sensibilidade
        self.THRESHOLD_DIFERENCA = 2  # % de mudança para considerar OCUPADO
        self.FRAMES_CALIBRACAO = 30    # Frames para calibrar
        
        # Histórico para estabilidade (evita piscar)
        self.historico_estados = {i: [] for i in range(1, num_slots + 1)}
        self.TAMANHO_HISTORICO = 5  # Últimos 5 frames
        
        print("🎯 Detector BoundingBox inicializado")
    
    def definir_boundingboxes(self, frame):
        """
        Define as 4 BoundingBoxes fixas na tela
        Retorna: {slot_id: (x1, y1, x2, y2)}
        """
        h, w = frame.shape[:2]
        
        # Margens para não pegar bordas da imagem
        margem_h = 50
        margem_w = 50
        espacamento = 20
        
        # Divide em 4 quadrantes com espaçamento
        boxes = {
            1: (margem_w, margem_h, w//2 - espacamento, h//2 - espacamento),
            2: (w//2 + espacamento, margem_h, w - margem_w, h//2 - espacamento),
            3: (margem_w, h//2 + espacamento, w//2 - espacamento, h - margem_h),
            4: (w//2 + espacamento, h//2 + espacamento, w - margem_w, h - margem_h)
        }
        
        return boxes
    
    def calibrar(self, camera, timeout=20):
        """
        CALIBRA o detector capturando o estado VAZIO inicial
        """
        print("\n🔄 CALIBRANDO DETECTOR (capture o estado VAZIO)...")
        print(f"   Coletando {self.FRAMES_CALIBRACAO} frames...")
        
        acumuladores = {}
        start_time = time.time()
        frames_coletados = 0
        
        while frames_coletados < self.FRAMES_CALIBRACAO and (time.time() - start_time) < timeout:
            ret, frame = camera.read()
            
            if not ret or frame is None:
                time.sleep(0.05)
                continue
            
            boxes = self.definir_boundingboxes(frame)
            
            # Primeira iteração: inicializa acumuladores
            if not acumuladores:
                for slot_id in boxes.keys():
                    acumuladores[slot_id] = []
            
            # Acumula frames de cada região
            for slot_id, (x1, y1, x2, y2) in boxes.items():
                regiao = frame[y1:y2, x1:x2]
                
                if regiao.size > 0:
                    gray = cv2.cvtColor(regiao, cv2.COLOR_BGR2GRAY)
                    acumuladores[slot_id].append(gray.copy())
            
            frames_coletados += 1
            time.sleep(0.03)
        
        # Calcula baseline (mediana dos frames)
        print("   Calculando baseline (mediana)...")
        
        for slot_id, frames_list in acumuladores.items():
            if frames_list:
                stack = np.stack(frames_list, axis=0)
                baseline = np.median(stack, axis=0).astype(np.uint8)
                self.baseline_frames[slot_id] = baseline
        
        self.calibrado = True
        
        print("✅ CALIBRAÇÃO CONCLUÍDA!")
        print(f"   Baseline calculado para {len(self.baseline_frames)} slots")
        print("   Agora qualquer mudança será detectada como OCUPADO\n")
        
        return True
    
    def calcular_diferenca(self, frame_atual, baseline):
        """
        Calcula a diferença entre frame atual e baseline
        Retorna: porcentagem de diferença (0-100%)
        """
        diff = cv2.absdiff(frame_atual, baseline)
        _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
        
        kernel = np.ones((3, 3), np.uint8)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        
        pixels_diferentes = cv2.countNonZero(thresh)
        total_pixels = thresh.size
        porcentagem = (pixels_diferentes / total_pixels) * 100
        
        return porcentagem, thresh
    
    def detectar_slots(self, frame):
        """
        DETECTA o estado de cada slot comparando com baseline
        Retorna: {slot_id: True/False} onde True = OCUPADO
        """
        if not self.calibrado:
            return {i: False for i in range(1, self.num_slots + 1)}
        
        boxes = self.definir_boundingboxes(frame)
        resultados = {}
        
        for slot_id, (x1, y1, x2, y2) in boxes.items():
            regiao = frame[y1:y2, x1:x2]
            
            if regiao.size == 0:
                resultados[slot_id] = False
                continue
            
            gray = cv2.cvtColor(regiao, cv2.COLOR_BGR2GRAY)
            baseline = self.baseline_frames.get(slot_id)
            
            if baseline is None:
                resultados[slot_id] = False
                continue
            
            porcentagem, _ = self.calcular_diferenca(gray, baseline)
            ocupado = porcentagem > self.THRESHOLD_DIFERENCA
            
            # Adiciona ao histórico para estabilidade
            self.historico_estados[slot_id].append(ocupado)
            if len(self.historico_estados[slot_id]) > self.TAMANHO_HISTORICO:
                self.historico_estados[slot_id].pop(0)
            
            # Decisão final: maioria dos últimos frames
            votos_ocupado = sum(self.historico_estados[slot_id])
            estado_final = votos_ocupado > (self.TAMANHO_HISTORICO // 2)
            
            resultados[slot_id] = estado_final
        
        return resultados
    
    def desenhar_visualizacao(self, frame, estados, horarios_cadastrados=None):
        """
        Desenha BoundingBoxes e informações na tela
        """
        overlay = frame.copy()
        boxes = self.definir_boundingboxes(frame)
        h, w = frame.shape[:2]
        
        for slot_id, (x1, y1, x2, y2) in boxes.items():
            ocupado = estados.get(slot_id, False)
            cor = (0, 255, 0) if ocupado else (0, 0, 255)
            
            # Desenha retângulo da BoundingBox
            cv2.rectangle(overlay, (x1, y1), (x2, y2), cor, 4)
            
            # Status
            status = "OCUPADO" if ocupado else "VAZIO"
            texto = f"C{slot_id}: {status}"
            (tw, th), _ = cv2.getTextSize(texto, cv2.FONT_HERSHEY_SIMPLEX, 1.2, 3)
            cv2.rectangle(overlay, (x1 + 10, y1 + 10), (x1 + tw + 30, y1 + th + 30), (0, 0, 0), -1)
            cv2.putText(overlay, texto, (x1 + 15, y1 + th + 20),
                       cv2.FONT_HERSHEY_SIMPLEX, 1.2, cor, 3)
            
            # Porcentagem de diferença
            if self.calibrado and slot_id in self.baseline_frames:
                regiao = frame[y1:y2, x1:x2]
                if regiao.size > 0:
                    gray = cv2.cvtColor(regiao, cv2.COLOR_BGR2GRAY)
                    baseline = self.baseline_frames[slot_id]
                    porcentagem, _ = self.calcular_diferenca(gray, baseline)
                    
                    texto_diff = f"{porcentagem:.1f}%"
                    cv2.putText(overlay, texto_diff, (x1 + 15, y1 + th + 55),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        
        # Linhas divisórias
        cv2.line(overlay, (w//2, 0), (w//2, h), (255, 255, 255), 2)
        cv2.line(overlay, (0, h//2), (w, h//2), (255, 255, 255), 2)
        
        # Info de remédios cadastrados (COMPACTO - parte inferior)
        if horarios_cadastrados:
            y_offset = h - 110
            cv2.rectangle(overlay, (5, y_offset - 5), (w - 5, h - 5), (0, 0, 0), -1)
            
            for slot_id in sorted(horarios_cadastrados.keys()):
                info = horarios_cadastrados[slot_id]
                # Trunca nome do remédio se muito longo
                nome_remedio = info['remedio'][:15]
                texto = f"C{slot_id}: {nome_remedio} - {info['horario']}"
                cv2.putText(overlay, texto, (10, y_offset + 15),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                y_offset += 25
        
        return overlay


if __name__ == "__main__":
    print("\n" + "="*60)
    print("🧪 TESTE DO DETECTOR BOUNDINGBOX")
    print("="*60)
    
    ESP32CAM_IP = "http://192.168.1.182:81/stream"
    print(f"\n📹 Conectando em: {ESP32CAM_IP}")
    
    cap = cv2.VideoCapture(ESP32CAM_IP, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    
    if not cap.isOpened():
        print("❌ Não foi possível conectar na ESP32CAM!")
        exit()
    
    print("✅ Conectado!")
    
    detector = DetectorBoundingBox(num_slots=4)
    
    print("\n⏳ Aguardando câmera estabilizar...")
    time.sleep(2)
    
    print("\n" + "="*60)
    print("⚠️  IMPORTANTE: DEIXE TODOS OS SLOTS VAZIOS!")
    print("="*60)
    input("Pressione ENTER quando estiver pronto para calibrar...")
    
    if not detector.calibrar(cap):
        print("❌ Falha na calibração!")
        exit()
    
    print("\n" + "="*60)
    print("✅ CALIBRAÇÃO OK! Agora pode colocar objetos")
    print("="*60)
    print("\n💡 Controles:")
    print("   [Q] - Sair")
    print("   [R] - Recalibrar")
    print("   [S] - Salvar imagem")
    print("\n")
    
    frame_count = 0
    
    while True:
        ret, frame = cap.read()
        
        if not ret or frame is None:
            time.sleep(0.01)
            continue
        
        frame_count += 1
        estados = detector.detectar_slots(frame)
        frame_vis = detector.desenhar_visualizacao(frame, estados)
        
        y_offset = 70
        for slot_id in range(1, 5):
            status = "🟢 OCUPADO" if estados.get(slot_id, False) else "🔴 VAZIO"
            cv2.putText(frame_vis, f"Slot {slot_id}: {status}", (10, y_offset),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            y_offset += 35
        
        cv2.imshow('MedPill - Detector BoundingBox', frame_vis)
        
        key = cv2.waitKey(1) & 0xFF
        
        if key == ord('q') or key == ord('Q'):
            print("\n🛑 Encerrando...")
            break
        elif key == ord('r') or key == ord('R'):
            print("\n🔄 RECALIBRANDO...")
            print("⚠️  Deixe os slots VAZIOS novamente!")
            input("Pressione ENTER para recalibrar...")
            detector.calibrar(cap)
        elif key == ord('s') or key == ord('S'):
            filename = f"captura_{frame_count}.jpg"
            cv2.imwrite(filename, frame_vis)
            print(f"💾 Imagem salva: {filename}")
    
    cap.release()
    cv2.destroyAllWindows()
    
    print("\n✅ Teste finalizado!")
    print("="*60 + "\n")