'use strict';
(() => {
  const {api, escape, feedback, poll, money, statusNames} = MF;
  const byId = id => document.getElementById(id);
  const labels = {livre:'Livre', ocupada:'Ocupada', aguardando_conta:'Aguardando conta'};
  let busy = false, refreshing = false, selected = null, lastData = '';
  let selectionVersion = 0;
  const billUrl = id => `/api/sessoes/${id}/conta/`;
  let reviewedBill = null, currentBill = null;
  let tablesCache = [], tableFilter = '';
  let queue;
  let transferRequest = null;

  const smallScreen = window.matchMedia('(max-width: 600px)');
  const tableTools = byId('buscar-mesa').closest('.staff-sidebar-tools');
  function placeTableTools() {
    if (smallScreen.matches) byId('mapa-mesas').before(tableTools);
    else document.querySelector('.staff-sidebar').append(tableTools);
  }
  smallScreen.addEventListener('change', placeTableTools);
  placeTableTools();

  for (const opener of document.querySelectorAll('[data-mesa-dialog]')) {
    const dialog = byId(opener.dataset.mesaDialog);
    const form = dialog.querySelector('form');
    const submit = form.querySelector('[type=submit]');
    const select = form.querySelector('select');
    opener.addEventListener('click', () => {
      form.reset();
      if (select) {
        const eligible = tablesCache.filter(table => table.pode_excluir);
        select.replaceChildren(new Option(eligible.length ? 'Selecione a mesa' : 'Nenhuma mesa disponível para exclusão', ''));
        for (const table of eligible) select.add(new Option(`Mesa ${table.numero}`, table.id));
        submit.disabled = !eligible.length;
      }
      MF.openDialog(dialog);
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = opener.disabled = true;
      try {
        if (select) {
          await api(`/api/mesas/${select.value}/`, {method:'DELETE'});
        } else {
          await api('/api/mesas/', {method:'POST', body:JSON.stringify({numero:form.elements.numero.valueAsNumber})});
        }
        opener.disabled = false;
        dialog.close();
        feedback(select ? 'Mesa excluída.' : 'Mesa cadastrada.');
        await refresh();
      } catch (error) {
        feedback(error.message, true);
      } finally {
        submit.disabled = opener.disabled = false;
      }
    });
  }

  function renderTables() {
    const expanded = new Set([...document.querySelectorAll('[data-table-details][open]')].map(d => d.dataset.tableDetails));
    const search = StaffUI.normalize(byId('buscar-mesa').value.trim()).replace(/^mesa\s*/, '').replace(/^0+(?=\d)/, '');
    const visible = tablesCache.filter(t => (!tableFilter || t.status === tableFilter) && String(t.numero).includes(search));
    const free = tablesCache.filter(t => t.status === 'livre').length;
    byId('mesas-summary').textContent = `${visible.length} de ${tablesCache.length} mesas · ${free} livres`;
    byId('mapa-mesas').innerHTML = visible.map(t => `<article id="mesa-${t.numero}" class="surface table-card table-${t.status}"><div class="section-title"><h3>Mesa ${String(t.numero).padStart(2,'0')}</h3><span class="status-label">${labels[t.status]}</span></div><p class="table-hint">${t.comandas_abertas.length ? (t.comandas_abertas.length === 1 ? (t.comandas_abertas[0].conta_solicitada ? 'Conta solicitada · confira o fechamento' : 'Atendimento em andamento') : `${t.comandas_abertas.length} contas da versão anterior`) : (t.status === 'livre' ? 'Livre · aguardando o próximo grupo' : 'Responsável escolhendo os produtos')}</p>${(t.transferencias_pendentes || []).map(r => `<div class="transfer-request"><p>Troca de responsável · <strong>${escape(r.codigo)}</strong></p><button class="btn btn-outline-primary" data-transferir="${r.id}" data-transfer-codigo="${escape(r.codigo)}" data-transfer-mesa="${t.numero}">Autorizar este aparelho</button></div>`).join('')}${t.comandas_abertas.length > 1 ? '<p class="small">Contas da versão anterior: finalize-as até restar um atendimento antes de transferir.</p>' : ''}${t.comandas_abertas.length ? `<details data-table-details="${t.id}" ${expanded.has(String(t.id)) ? 'open' : ''}><summary>${t.comandas_abertas.length === 1 ? 'Ver conta da mesa' : `Ver contas anteriores (${t.comandas_abertas.length})`}</summary><div class="table-actions">${t.comandas_abertas.map(c => `<button class="btn btn-outline-primary" data-bill="${c.id}">#${c.id} · ${c.conta_solicitada ? 'Conta solicitada' : 'Conferir'}</button>`).join('')}</div></details>` : ''}<a class="text-link table-menu-link" href="/mesa/${escape(t.token_uuid)}/" target="_blank" rel="noopener">Consultar cardápio ↗</a></article>`).join('') || '<div class="surface workspace-empty"><h3>Nenhuma mesa encontrada</h3><p>Tente outro número ou situação.</p><button type="button" class="btn btn-outline-primary" data-clear-tables>Limpar filtros</button></div>';
  }

  function canDeliver(order) {
    return !order.operador_etapa || String(order.operador_etapa) === document.body.dataset.user || document.body.dataset.role === 'ADMIN';
  }

  function deliveryAction(order) {
    if (order.status === 'PRONTO') return {label: 'Levar à mesa', status: 'A_CAMINHO'};
    if (canDeliver(order)) return {label: 'Confirmar entrega', status: 'ENTREGUE'};
    return {label: 'Ver pedido'};
  }

  function billTask(bill) {
    const state = {CONFERIR: 'Pagamento em conferência', PENDENTE: 'Aguardando pagamento online'}[bill.estado_checkout]
      || (bill.pedidos_pendentes ? 'Há pedidos pendentes' : '');
    return {id: `comanda-${bill.id}`, table: bill.mesa_numero, stage: 'Fechamento solicitado',
      detail: `Comanda #${bill.id} · ${money(bill.valor_total)}${state ? ` · ${state}` : ''}`,
      since: bill.conta_solicitada_em, label: 'Conferir conta', button: `data-bill="${bill.id}"`};
  }

  function renderQueue() {
    if (!queue) return;
    const ready = queue.pedidos_prontos.filter(order => order.status === 'PRONTO');
    const carrying = queue.pedidos_prontos.filter(order => order.status === 'A_CAMINHO');
    const bills = queue.comandas_aguardando_conta;
    StaffUI.count('prontos-count', ready.length);
    StaffUI.count('caminho-count', carrying.length);
    StaffUI.count('contas-count', bills.length);
    const readyTasks = ready.map(order => Turno.orderTask(order, deliveryAction(order).label));
    const deliveryTasks = carrying.map(order => Turno.orderTask(order, deliveryAction(order).label,
      order.nome_operador ? `Pedido #${order.id} · Entrega com ${order.nome_operador}` : undefined));
    const billTasks = bills.map(billTask);
    const view = document.body.dataset.staffView;
    const tasks = [...readyTasks, ...billTasks, ...deliveryTasks];
    byId('turno-ver-mais').hidden = view !== 'mesas' || tasks.length <= 6;
    if (view === 'entregas') Turno.render([...readyTasks, ...deliveryTasks], 'Nenhuma retirada ou entrega pendente.');
    else if (view === 'contas') Turno.render(billTasks, 'Nenhum cliente pediu a conta.');
    else Turno.render(tasks.slice(0, 6), 'Nenhuma retirada, entrega ou conta pendente.');
  }

  document.addEventListener('staff:view', () => {
    if (!byId('conta-dialog').open) { ++selectionVersion; selected = null; }
    renderQueue();
  });

  function showBill(bill) {
    if (bill.sessao_id !== selected) return;
    currentBill = bill;
    if (!reviewedBill || reviewedBill.sessao_id !== bill.sessao_id) reviewedBill = {sessao_id:bill.sessao_id, versao_conta:bill.versao_conta, total_esperado:bill.valor_total};
    const changed = reviewedBill.versao_conta !== bill.versao_conta || reviewedBill.total_esperado !== bill.valor_total;
    byId('conta-alterada').hidden = !changed;
    byId('conferir-conta').hidden = !changed;
    byId('retomar-atendimento').hidden = !bill.conta_solicitada;
    byId('retomar-opcoes').hidden = !bill.conta_solicitada;
    byId('retomar-atendimento').disabled = busy;

    byId('conta-titulo').textContent = `Comanda #${bill.sessao_id} · Mesa ${bill.mesa.numero}`;
    byId('conta-itens').innerHTML = bill.pedidos.map(p => `<div class="bill-row"><div><strong>Pedido #${p.id}</strong><p class="small muted mb-0">${statusNames[p.status]}${p.status === 'CANCELADO' ? ' · sem cobrança' : ''}</p>${MF.itemList(p)}</div><strong>${money(p.status === 'CANCELADO' ? 0 : p.valor_total)}</strong></div>`).join('') || '<p class="empty-state">Esta sessão ainda não tem pedidos.</p>';
    byId('conta-valor').textContent = money(bill.valor_total);
    const pending = bill.pedidos.some(p => !['ENTREGUE','CANCELADO'].includes(p.status));
    byId('conta-pendencias').hidden = !pending;
    byId('conta-pendencias').textContent = 'Há pedidos pendentes. Entregue ou cancele os pedidos antes de finalizar a conta.';
    byId('pagamento-ajuda').textContent = pending ? 'O pagamento será liberado quando não houver pedidos pendentes.' : Number(bill.valor_total) === 0 ? 'Não há valor a cobrar. Você pode encerrar a sessão sem cobrança.' : 'Confira o valor e escolha o meio informado pelo cliente.';
    const online = bill.checkout?.estado;
    if (online) byId('pagamento-ajuda').textContent = bill.checkout.mensagem;
    byId('verificar-checkout').hidden = !online;
    byId('retomar-atendimento').disabled = busy || Boolean(online);
    byId('pagamento-form').hidden = online || Number(bill.valor_total) === 0;
    const method = byId('meio-pagamento');
    byId('pagar').disabled = changed || pending || busy || Number(bill.valor_total) === 0 || !navigator.onLine || !method.value;
    byId('pagar').textContent = method.value ? `Confirmar recebimento · #${bill.sessao_id} · ${money(bill.valor_total)} · ${method.selectedOptions[0].textContent}` : 'Escolha o meio de pagamento';
    byId('fechar-sem-cobranca').hidden = pending || Number(bill.valor_total) !== 0;
    byId('fechar-sem-cobranca').disabled = changed || busy || !navigator.onLine;
    byId('solicitar-conta').disabled = bill.conta_solicitada || busy;
    byId('solicitar-conta').hidden = bill.conta_solicitada;
    byId('solicitar-conta').textContent = bill.conta_solicitada ? 'Conta já solicitada' : 'Solicitar conta';
  }

  async function refresh() {
    if (refreshing || busy) return;
    refreshing = true;
    try {
      const [tables, panel] = await Promise.all([api('/api/garcom/mapa-mesas/'), api('/api/garcom/')]);
      const signature = JSON.stringify([tables, panel]);
      if (signature !== lastData) {
        lastData = signature;
        if (!tablesCache.length) {
          const removeTable = document.querySelector('[data-mesa-dialog="excluir-mesa"]');
          if (removeTable) removeTable.disabled = false;
        }
        tablesCache = tables;
        StaffUI.count('mesas-livres', tables.filter(t => t.status === 'livre').length);
        StaffUI.count('total-entregas', panel.pedidos_prontos.length);
        StaffUI.count('total-contas', panel.comandas_aguardando_conta.length);
        renderTables();
        queue = panel;
        renderQueue();
        Turno.syncOrder(panel.pedidos_prontos);
      }
      if (selected && byId('conta-dialog').open) {
        const id = selected, version = selectionVersion;
        const table = tables.find(t => t.comandas_abertas.some(c => c.id === selected));
        if (table) {
          const bill = await api(billUrl(id));
          if (selected === id && selectionVersion === version && byId('conta-dialog').open) showBill(bill);
        }
        else { selected = null; byId('conta-dialog').close(); feedback('Esta sessão já foi encerrada.'); }
      }
      StaffUI.synced();
    } catch (error) { Turno.endLoading(); StaffUI.error(error.message); throw error; }
    finally { refreshing = false; }
  }

  async function action(work, success) {
    if (busy || !navigator.onLine) return;
    busy = true;
    byId('conta-error').hidden = true;
    document.querySelectorAll('button[data-open], button[data-order], #retomar-atendimento, #pagar, #fechar-sem-cobranca, #solicitar-conta').forEach(b => b.disabled = true);
    try { await work(); feedback(success); }
    catch (error) { feedback(error.message, true); byId('conta-error').textContent = error.message; byId('conta-error').hidden = false; }
    finally {
      busy = false; lastData = '';
      document.querySelectorAll('button[data-open], button[data-order]').forEach(b => b.disabled = false);
      await refresh().catch(e => feedback(e.message, true));
    }
  }

  document.addEventListener('click', async event => {
    const transfer = event.target.closest('[data-transferir]');
    if (transfer) {
      if (busy) return;
      transferRequest = {id:Number(transfer.dataset.transferir), mesa:transfer.dataset.transferMesa, codigo:transfer.dataset.transferCodigo};
      byId('transferencia-mesa').textContent = `Mesa ${transferRequest.mesa}`;
      byId('transferencia-codigo').textContent = transferRequest.codigo;
      MF.openDialog(byId('transferencia-dialog'));
      return;
    }
    const filter = event.target.closest('[data-table-filter], [data-clear-tables]');
    if (filter) {
      tableFilter = filter.dataset.tableFilter || '';
      if (filter.hasAttribute('data-clear-tables')) byId('buscar-mesa').value = '';
      document.querySelectorAll('[data-table-filter]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.tableFilter === tableFilter)));
      renderTables(); return;
    }
    const button = event.target.closest('[data-open], [data-order], [data-bill], [data-turno-pedido], #refresh');
    if (!button || busy) return;
    if (button.id === 'refresh') { refresh().catch(e => feedback(e.message, true)); return; }
    if (button.dataset.open) return action(() => api(`/api/mesas/${button.dataset.open}/abrir-sessao/`, {method:'POST'}), 'Sessão aberta. O cliente já pode pedir.');
    if (button.dataset.turnoPedido) {
      const order = queue?.pedidos_prontos.find(order => order.id === Number(button.dataset.turnoPedido));
      if (!order) return;
      const next = deliveryAction(order);
      const controls = next.status
        ? `<button type="button" class="btn btn-primary" data-order="${order.id}" data-status="${next.status}">${next.label}</button>`
        : `<p class="muted mb-0">Entrega com ${escape(order.nome_operador || 'outro garçom')}.</p>`;
      Turno.showOrder(order, controls, button);
      return;
    }
    if (button.dataset.order) return action(async () => {
      await api(`/api/pedidos/${button.dataset.order}/status/`, {method:'PATCH', body:JSON.stringify({status:button.dataset.status})});
      byId('pedido-turno-dialog').close();
    }, button.dataset.status === 'A_CAMINHO' ? 'Pedido a caminho da mesa.' : 'Entrega confirmada.');
    await openBill(Number(button.dataset.bill), button);
  });

  async function openBill(id, opener) {
    selected = id;
    const version = ++selectionVersion;
    try {
      currentBill = reviewedBill = null;
      byId('meio-pagamento').value = '';
      document.querySelectorAll('#retomar-atendimento, #pagar, #fechar-sem-cobranca, #solicitar-conta').forEach(b => b.disabled = true);
      const bill = await api(billUrl(id));
      if (selected !== id || selectionVersion !== version) return;
      showBill(bill);
      byId('conta-error').hidden = true;
      const dialog = byId('conta-dialog');
      MF.openDialog(dialog);
      dialog.returnFocus = opener?.isConnected ? opener : byId('workspace-title');
    } catch (error) { feedback(error.message, true); }
  }
  byId('buscar-mesa').addEventListener('input', renderTables);
  byId('confirmar-transferencia').addEventListener('click', async () => {
    if (busy || !transferRequest) return;
    const reviewed = {...transferRequest};
    byId('confirmar-transferencia').disabled = true;
    try {
      await action(async () => {
        await api(`/api/garcom/trocas-responsavel/${reviewed.id}/autorizar/`, {method:'POST'});
        byId('transferencia-dialog').close();
      }, 'Responsável transferido. O aparelho anterior foi bloqueado e os pedidos foram mantidos.');
    } finally { byId('confirmar-transferencia').disabled = false; }
  });
  byId('transferencia-dialog').addEventListener('close', () => { transferRequest = null; });
  byId('meio-pagamento').addEventListener('change', () => { if (currentBill) showBill(currentBill); });
  byId('conta-dialog').addEventListener('close', () => {
    if (byId('conta-dialog').open) return;
    ++selectionVersion; selected = null; currentBill = reviewedBill = null;
  });
  function billAction(endpoint, success, close = false) {
    if (!currentBill || currentBill.sessao_id !== selected || !byId('conta-dialog').open) return;
    const id = currentBill.sessao_id;
    return action(async () => {
      await api(`/api/sessoes/${id}/${endpoint}/`, {method:'POST'});
      if (close) { byId('conta-dialog').close(); selected = null; }
    }, success);
  }
  byId('conferir-conta').addEventListener('click', () => {
    if (!currentBill) return;
    reviewedBill = {sessao_id:currentBill.sessao_id, versao_conta:currentBill.versao_conta, total_esperado:currentBill.valor_total};
    showBill(currentBill);
  });
  byId('retomar-atendimento').addEventListener('click', () => billAction('retomar', 'Atendimento retomado. Confira a conta novamente antes de cobrar.'));
  byId('solicitar-conta').addEventListener('click', () => billAction('solicitar-conta', 'Conta solicitada.'));
  byId('fechar-sem-cobranca').addEventListener('click', () => billAction('fechar', 'Atendimento encerrado. A mesa fica livre quando não há outra conta antiga aberta.', true));
  byId('verificar-checkout').addEventListener('click', () => {
    const id = selected;
    action(() => api(`/api/sessoes/${id}/conferir-checkout/`, {method:'POST'}), 'Consulta concluída.');
  });
  byId('pagamento-form').addEventListener('submit', event => {
    event.preventDefault();
    if (!byId('pagamento-form').reportValidity() || !reviewedBill || !currentBill || currentBill.sessao_id !== selected || reviewedBill.sessao_id !== selected || reviewedBill.versao_conta !== currentBill.versao_conta || reviewedBill.total_esperado !== currentBill.valor_total) return;
    const confirmation = {...reviewedBill, meio_pagamento:byId('meio-pagamento').value};
    action(async () => {
      await api(`/api/sessoes/${confirmation.sessao_id}/pagamento/`, {method:'POST', body:JSON.stringify(confirmation)});
      byId('conta-dialog').close(); selected = null;
    }, 'Recebimento registrado. Esta comanda foi encerrada.');
  });
  window.addEventListener('online', () => refresh().catch(e => feedback(e.message, true)));
  poll(refresh);
  const directBill = new URLSearchParams(location.search).get('comanda');
  if (document.body.dataset.staffView === 'contas' && /^\d+$/.test(directBill || '')) openBill(Number(directBill));
})();
