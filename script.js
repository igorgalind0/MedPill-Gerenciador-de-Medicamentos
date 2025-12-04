document.addEventListener('DOMContentLoaded', () => {
  const toggleButton = document.getElementById('toggleView');
  const cameraFrame = document.getElementById('cameraFrame');
  const compartimentosView = document.getElementById('compartimentosView');

  toggleButton.addEventListener('click', () => {
    const showingCompartimentos = compartimentosView.style.display !== 'none';

    if (showingCompartimentos) {
      compartimentosView.style.display = 'none';
      cameraFrame.style.display = 'block';
      toggleButton.textContent = 'Ver compartimentos';
    } else {
      cameraFrame.style.display = 'none';
      compartimentosView.style.display = 'grid';
      toggleButton.textContent = 'Ver câmera';
    }
  });
});

// document.addEventListener('DOMContentLoaded', () => {
//   const form = document.getElementById('form-alarme');

//   form.addEventListener('submit', (e) => {
//     e.preventDefault();

//     const compartimento = document.getElementById('compartimento').value;
//     const remedio = document.getElementById('remedio').value.trim();
//     const horario = document.getElementById('horario').value.trim();

//     if (!compartimento || !remedio || !horario) {
//       alert('⚠️ Preencha todos os campos antes de salvar.');
//       return;
//     }

//     // Pega o slot correspondente
//     const slotSelecionado = document.getElementById(`slot${compartimento}`);
//     if (slotSelecionado) {
//       slotSelecionado.classList.add('preenchido');
//       slotSelecionado.innerHTML = `
//         <div class="slot-content">
//           <span class="remedio">${remedio}</span>
//           <span class="horario">${horario}</span>
//         </div>
//       `;
//     }

//     form.reset();
//     alert(
//       `✅ Remédio "${remedio}" adicionado no compartimento ${compartimento}.`
//     );
//   });
// });
