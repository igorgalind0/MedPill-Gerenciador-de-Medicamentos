// ========== CONFIGURAÇÃO ==========
const API_URL = 'http://localhost:5000/api';
const VIDEO_URL = 'http://localhost:5000/video_feed';

// ========== ELEMENTOS DO DOM ==========
const elements = {
  form: document.getElementById('form-alarme'),
  toggleView: document.getElementById('toggleView'),
  cameraFrame: document.getElementById('cameraFrame'),
  compartimentosView: document.getElementById('compartimentosView'),
  statusElement: document.querySelector('.status'),

  // Cards de informação
  ultimoHorario: document.querySelector('.infos li:nth-child(1) span'),
  proximoHorario: document.querySelector('.infos li:nth-child(2) span'),
  cronometro: document.querySelector('.infos li:nth-child(3) span'),
  total: document.querySelector('.infos li:nth-child(4) span'),

  // Slots
  slots: document.querySelectorAll('.slot'),
};

// ========== ESTADO GLOBAL ==========
let horariosMap = {};
let proximoGlobal = null;
let viewMode = 'slots'; // 'slots' ou 'camera'
let statusConexao = false;

// ========== FUNÇÕES UTILITÁRIAS ==========

function horaParaMinutos(hora) {
  if (!hora || typeof hora !== 'string') return null;
  const [h, m] = hora.split(':').map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return h * 60 + m;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

// ========== COMUNICAÇÃO COM API ==========

async function verificarStatus() {
  try {
    const response = await fetch(`${API_URL}/status`);
    const data = await response.json();

    statusConexao = data.esp32s_conectado && data.camera_conectada;
    atualizarStatusUI(statusConexao);

    // Atualiza slots com dados do servidor
    if (data.horarios) {
      horariosMap = data.horarios;
      repopularSlots();
      atualizarCards();
    }

    return data;
  } catch (error) {
    console.error('Erro ao verificar status:', error);
    statusConexao = false;
    atualizarStatusUI(false);
    return null;
  }
}

async function cadastrarRemedio(dados) {
  try {
    const response = await fetch(`${API_URL}/cadastrar`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(dados),
    });

    const result = await response.json();
    return result;
  } catch (error) {
    console.error('Erro ao cadastrar remédio:', error);
    throw error;
  }
}

async function desligarAlarme() {
  try {
    const response = await fetch(`${API_URL}/desligar_alarme`, {
      method: 'POST',
    });
    return await response.json();
  } catch (error) {
    console.error('Erro ao desligar alarme:', error);
  }
}

// ========== INTERFACE DO USUÁRIO ==========

// function atualizarStatusUI(conectado) {
//   const statusEl = elements.statusElement;
//   const indicator = statusEl.querySelector('.element-status');

//   if (conectado) {
//     statusEl.innerHTML =
//       'Conectado <span class="element-status" style="background: #22c55e;"></span>';
//   } else {
//     statusEl.innerHTML =
//       'Desconectado <span class="element-status" style="background: #ef4444; box-shadow: #ef4444;"></span>';
//   }
// }

function atualizarCards() {
  const valores = Object.values(horariosMap);

  if (valores.length === 0) {
    elements.ultimoHorario.textContent = '--:--';
    elements.proximoHorario.textContent = '--:--';
    elements.cronometro.textContent = '--:--';
    elements.total.textContent = `0/${elements.slots.length}`;
    proximoGlobal = null;
    return;
  }

  const agora = new Date();
  const minutosAgora = agora.getHours() * 60 + agora.getMinutes();

  const validos = valores
    .map((v) => ({ ...v, minutos: horaParaMinutos(v.horario) }))
    .filter((v) => v.minutos !== null)
    .sort((a, b) => a.minutos - b.minutos);

  let ultimo = null;
  let proximo = null;

  for (let i = 0; i < validos.length; i++) {
    const item = validos[i];
    if (item.minutos <= minutosAgora) ultimo = item;
    else if (!proximo) proximo = item;
  }
  if (!proximo) proximo = validos[0];

  proximoGlobal = proximo;

  // Atualiza último horário
  elements.ultimoHorario.textContent = ultimo
    ? `${ultimo.horario} • C${ultimo.compartimento}`
    : '--:--';

  // Atualiza próximo horário
  elements.proximoHorario.textContent = proximo
    ? `${proximo.horario} • C${proximo.compartimento}`
    : '--:--';

  // Atualiza total
  const passados = validos.filter((v) => v.minutos <= minutosAgora).length;
  elements.total.textContent = `${passados}/${validos.length}`;
}

function atualizarCronometro() {
  if (!elements.cronometro || !proximoGlobal) {
    if (elements.cronometro) elements.cronometro.textContent = '--:--';
    return;
  }

  const agora = new Date();
  const minutosAgora = agora.getHours() * 60 + agora.getMinutes();
  const segundosAgora = agora.getSeconds();

  let diff = proximoGlobal.minutos * 60 - (minutosAgora * 60 + segundosAgora);
  if (diff < 0) diff += 24 * 60 * 60;

  const h = Math.floor(diff / 3600);
  const m = Math.floor((diff % 3600) / 60);
  const s = diff % 60;

  elements.cronometro.textContent = `${String(h).padStart(2, '0')}:${String(
    m
  ).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function repopularSlots() {
  elements.slots.forEach((slot) => {
    const id = slot.id.replace('slot', '');
    slot.classList.remove('preenchido');
    slot.innerHTML = id;
  });

  Object.values(horariosMap).forEach((h) => {
    const slotEl = document.getElementById(`slot${h.compartimento}`);
    if (slotEl) {
      slotEl.classList.add('preenchido');
      slotEl.innerHTML = `
        <div class="slot-content">
          <div class="remedio">${escapeHtml(h.remedio)}</div>
          <div class="horario">${escapeHtml(h.horario)}</div>
        </div>
      `;
    }
  });
}

function alternarVisualizacao() {
  if (viewMode === 'slots') {
    // Mostra câmera
    elements.compartimentosView.style.display = 'none';
    elements.cameraFrame.style.display = 'block';
    elements.cameraFrame.src = VIDEO_URL;
    elements.toggleView.textContent = 'Ver compartimentos';
    viewMode = 'camera';
  } else {
    // Mostra slots
    elements.compartimentosView.style.display = 'grid';
    elements.cameraFrame.style.display = 'none';
    elements.cameraFrame.src = '';
    elements.toggleView.textContent = 'Ver câmera';
    viewMode = 'slots';
  }
}

// ========== EVENTOS ==========

elements.form.addEventListener('submit', async (ev) => {
  ev.preventDefault();

  const compartimento = document.getElementById('compartimento').value;
  const remedio = document.getElementById('remedio').value.trim();
  const horario = document.getElementById('horario').value.trim();

  // Validações
  if (!compartimento) {
    alert('Por favor, selecione um compartimento.');
    return;
  }
  if (!remedio) {
    alert('Por favor, informe o nome do remédio.');
    return;
  }
  if (!horario || horaParaMinutos(horario) === null) {
    alert('Por favor, informe um horário válido (HH:MM).');
    return;
  }

  try {
    const dados = {
      compartimento: parseInt(compartimento),
      remedio: remedio,
      horario: horario,
    };

    const result = await cadastrarRemedio(dados);

    if (result.success) {
      // Atualiza interface local
      horariosMap[compartimento] = dados;

      // Atualiza slot visual
      const slotEl = document.getElementById(`slot${compartimento}`);
      if (slotEl) {
        slotEl.classList.add('preenchido');
        slotEl.innerHTML = `
          <div class="slot-content">
            <div class="remedio">${escapeHtml(remedio)}</div>
            <div class="horario">${escapeHtml(horario)}</div>
          </div>
        `;
      }

      elements.form.reset();
      atualizarCards();

      alert('✓ Remédio cadastrado com sucesso!');
    } else {
      alert('✗ Erro ao cadastrar remédio: ' + result.error);
    }
  } catch (error) {
    alert('✗ Erro de conexão. Verifique se o servidor está rodando.');
  }
});

elements.toggleView.addEventListener('click', alternarVisualizacao);

// Adiciona evento de clique duplo nos slots para remover
elements.slots.forEach((slot) => {
  slot.addEventListener('dblclick', async () => {
    const slotId = slot.id.replace('slot', '');

    if (horariosMap[slotId]) {
      const confirma = confirm(
        `Deseja remover o remédio do compartimento ${slotId}?`
      );
      if (confirma) {
        try {
          const response = await fetch(`${API_URL}/remover`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ compartimento: parseInt(slotId) }),
          });

          const result = await response.json();
          if (result.success) {
            delete horariosMap[slotId];
            repopularSlots();
            atualizarCards();
            alert('✓ Remédio removido!');
          }
        } catch (error) {
          console.error('Erro ao remover:', error);
        }
      }
    }
  });
});

// Tecla de atalho para desligar alarme (Esc)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    desligarAlarme();
  }
});

// ========== INICIALIZAÇÃO ==========

function inicializar() {
  console.log('🚀 Iniciando MedPill Dashboard...');

  // Verifica status inicial
  verificarStatus();

  // Atualiza cards
  atualizarCards();

  // Inicia intervalos
  setInterval(verificarStatus, 5000); // Status a cada 5s
  setInterval(atualizarCards, 30000); // Cards a cada 30s
  setInterval(atualizarCronometro, 1000); // Cronômetro a cada 1s

  console.log('✓ Dashboard pronto!');
}

// Inicia quando o DOM estiver pronto
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', inicializar);
} else {
  inicializar();
}
