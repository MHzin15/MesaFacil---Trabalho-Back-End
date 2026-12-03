'use strict';

(() => {
  const imprimir = document.getElementById('imprimir-cartoes');
  if (!imprimir) return;
  const mesas = [...document.querySelectorAll('[data-cartao]')];
  const vazio = document.getElementById('cartoes-vazios');
  function selecionar() {
    for (const mesa of mesas) document.getElementById(mesa.dataset.cartao).hidden = !mesa.checked;
    imprimir.disabled = !mesas.some(mesa => mesa.checked);
    vazio.hidden = !imprimir.disabled;
  }
  for (const mesa of mesas) mesa.addEventListener('change', selecionar);
  imprimir.addEventListener('click', () => window.print());
  selecionar();
})();
