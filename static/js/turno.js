'use strict';
window.Turno = (() => {
  const {escape, elapsed, itemList} = MF;
  const board = document.getElementById('fila-turno');
  const dialog = document.getElementById('pedido-turno-dialog');
  const byId = id => document.getElementById(id);
  const tableName = number => `Mesa ${String(number).padStart(2, '0')}`;
  const orderStages = {
    RECEBIDO: 'Aguardando início do preparo',
    EM_PREPARACAO: 'Em preparo',
    PRONTO: 'Pronto para retirar',
    A_CAMINHO: 'A caminho da mesa',
  };
  const age = date => date
    ? `<time class="turno-tempo" datetime="${escape(date)}" data-age="${escape(date)}">${elapsed(date)}</time>`
    : '<span class="turno-tempo">Horário não registrado</span>';

  function orderTask(order, label, detail = `Pedido #${order.id} · Comanda #${order.sessao}`) {
    return {id: `pedido-${order.id}`, table: order.mesa_numero, stage: orderStages[order.status],
      detail, since: order.status_desde, label, button: `data-turno-pedido="${order.id}"`};
  }

  const byWait = (a, b) => (Date.parse(a.status_desde) || Infinity) - (Date.parse(b.status_desde) || Infinity);

  function card(task, primary = false) {
    const table = tableName(task.table);
    return `<article id="${task.id}" class="turno-item${primary ? ' turno-destaque' : ''}">
      <div class="turno-item-top"><strong class="turno-mesa">${escape(table)}</strong>${age(task.since)}</div>
      <div class="turno-item-info"><p class="turno-etapa">${escape(task.stage)}</p><p class="turno-referencia">${escape(task.detail)}</p></div>
      <button type="button" class="btn ${primary ? 'btn-primary' : 'btn-outline-primary'}" ${task.button}
        aria-label="${escape(`${task.label} · ${table} · ${task.detail}`)}">${escape(task.label)}</button>
    </article>`;
  }

  function render(tasks, empty) {
    const focused = board.contains(document.activeElement) ? document.activeElement.closest('.turno-item')?.id : null;
    const [first, ...rest] = tasks;
    board.setAttribute('aria-busy', 'false');
    board.innerHTML = first ? `
      <section class="surface turno-prioridade"><h2>Próxima ação</h2>${card(first, true)}</section>
      <section class="surface turno-outras"><h2>Outras pendências</h2>${rest.length
        ? `<ul>${rest.map(task => `<li>${card(task)}</li>`).join('')}</ul>`
        : '<p class="turno-vazio">Nenhuma outra pendência.</p>'}</section>`
      : `<p class="surface turno-vazio" role="status">${escape(empty)}</p>`;
    MF.updateAges();
    if (focused) (byId(focused)?.querySelector('button') || byId('workspace-title')).focus({preventScroll: true});
  }

  function showOrder(order, actions, opener) {
    dialog.dataset.pedido = order.id;
    dialog.dataset.etapa = order.status;
    byId('pedido-turno-titulo').textContent = `${tableName(order.mesa_numero)} · Pedido #${order.id}`;
    byId('pedido-turno-conteudo').innerHTML = `<div class="turno-dialog-status"><strong>${orderStages[order.status]}</strong>${age(order.status_desde)}</div>
      <p class="turno-referencia">Comanda #${order.sessao}</p>${itemList(order)}${order.observacao
        ? `<p class="order-note"><strong>Observação do pedido:</strong> ${escape(order.observacao)}</p>` : ''}`;
    byId('pedido-turno-acoes').innerHTML = actions;
    MF.updateAges();
    MF.openDialog(dialog);
    byId('pedido-turno-titulo').focus();
    dialog.addEventListener('close', () => {
      if (dialog.open || opener.isConnected) return;
      (byId(`pedido-${order.id}`)?.querySelector('button') || byId('workspace-title')).focus();
    }, {once: true});
  }

  function syncOrder(orders) {
    if (!dialog.open) return;
    const order = orders.find(order => order.id === Number(dialog.dataset.pedido));
    if (order?.status === dialog.dataset.etapa) return;
    dialog.close();
    MF.feedback('O pedido mudou de etapa. Confira a fila atualizada.');
  }

  function endLoading() {
    if (board.getAttribute('aria-busy') !== 'true') return;
    board.setAttribute('aria-busy', 'false');
    board.innerHTML = '';
  }

  return {render, orderTask, byWait, showOrder, syncOrder, endLoading};
})();
