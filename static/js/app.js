/* Funções compartilhadas. Dados vindos da API sempre são escapados antes do HTML. */
'use strict';
window.MF = (() => {
  const uuid = () => {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
    const h = [...bytes].map(n => n.toString(16).padStart(2, '0')).join('');
    return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
  };
  const money = value => new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'}).format(Number(value));
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const statusNames = {RECEBIDO:'Recebido', EM_PREPARACAO:'Em preparação', PRONTO:'Pronto', A_CAMINHO:'A caminho', ENTREGUE:'Entregue', CANCELADO:'Cancelado'};
  let noticeTimer;
  const unavailable = new Set();
  const connectionStatus = (scope, ok) => {
    if (ok) unavailable.delete(scope); else unavailable.add(scope);
    network(!navigator.onLine ? 'offline' : unavailable.size ? 'stale' : 'online');
  };
  let networkStatus = '';
  function network(state) {
    const node = document.querySelector('#network-state');
    if (!node || networkStatus === state) return;
    const previous = networkStatus;
    networkStatus = state;
    node.dataset.state = state;
    node.hidden = state === 'online' && !previous;
    node.textContent = state === 'offline' ? 'Sem conexão. Os dados exibidos podem estar antigos. Reconecte antes de enviar ou pagar.' : state === 'stale' ? 'Não foi possível atualizar. Os dados exibidos podem estar antigos. O serviço pode levar um momento para responder; tente novamente.' : 'Conexão restabelecida. Dados atualizados.';
  }
  function feedback(message, error = false) {
    const node = document.querySelector('#feedback');
    const dialog = document.querySelector('dialog[open]');
    let inline = dialog?.querySelector('[data-dialog-feedback]');
    if (dialog && !inline) {
      inline = document.createElement('p');
      inline.dataset.dialogFeedback = '';
      inline.className = 'dialog-feedback';
      dialog.prepend(inline);
    }
    if (inline) {
      inline.textContent = message;
      inline.classList.toggle('error', error);
      inline.setAttribute('role', error ? 'alert' : 'status');
      inline.hidden = false;
    }
    node.textContent = message;
    node.classList.toggle('error', error);
    node.hidden = Boolean(dialog);
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { node.hidden = true; }, error ? 12000 : 5000);
  }
  const message = data => {
    if (typeof data === 'string') return data;
    if (Array.isArray(data)) return data.map(message).join(' ');
    return Object.values(data || {}).map(message).join(' ');
  };
  async function api(url, options = {}) {
    const headers = {...options.headers, 'Accept': 'application/json'};
    if (options.body) headers['Content-Type'] = 'application/json';
    const method = options.method || 'GET';
    if (method !== 'GET') headers['X-CSRFToken'] = document.querySelector('meta[name="csrf-token"]').content;
    let response;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 12000);
    try { response = await fetch(url, {...options, signal: options.signal || controller.signal, headers, credentials: 'same-origin', cache: 'no-store'}); }
    catch { network(navigator.onLine ? 'stale' : 'offline'); throw new Error('Não foi possível confirmar a resposta do restaurante. Tente atualizar e confira os pedidos antes de reenviar.'); }
    finally { clearTimeout(timeout); }
    const data = await response.json().catch(() => ({}));
    if (response.status >= 500) network('stale');
    if (!response.ok) {
      if (response.status === 403 && !['cliente', 'consulta-cardapio'].includes(document.body.dataset.page)) {
        throw new Error('Acesso negado ou sessão expirada. Entre novamente na área da equipe.');
      }
      const error = new Error(message(data) || 'Não foi possível concluir a ação.');
      error.status = response.status;
      throw error;
    }
    return data;
  }
  function poll(callback, interval = 4000) {
    let active = true, running = false, timer;
    async function tick() {
      if (!active || running) return;
      running = true;
      try {
        if (!document.hidden && navigator.onLine) {
          try { await callback(); } catch (error) { feedback(error.message, true); }
        }
      } finally {
        running = false;
        if (active) timer = setTimeout(tick, interval);
      }
    }
    tick();
    window.addEventListener('pagehide', () => { active = false; clearTimeout(timer); });
    window.addEventListener('pageshow', event => { if (event.persisted) { active = true; tick(); } });
  }
  function itemList(pedido) {
    return pedido.itens.map(item => `<div class="order-item"><strong>${item.quantidade}× ${escape(item.produto_nome)}</strong>${(item.opcoes || []).map(o => `<div class="item-choice">${escape(o.grupo)}: ${escape(o.opcao)}</div>`).join('')}${item.itens_adicionais.length ? `<div class="extras">+ ${item.itens_adicionais.map(a => escape(a.nome)).join(', ')}</div>` : ''}${item.observacao ? `<div class="item-note"><strong>Observação:</strong> ${escape(item.observacao)}</div>` : ''}</div>`).join('');
  }
  function elapsed(date) {
    if (!date || !Number.isFinite(Date.parse(date))) return 'Horário não registrado';
    const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(date)) / 60000));
    return minutes < 1 ? 'agora' : minutes < 60 ? `há ${minutes} min` : `há ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  }
  function updateAges() {
    const limit = Number(document.getElementById('kitchen-attention')?.dataset.appliedThreshold || 0);
    const now = Date.now();
    document.querySelectorAll('[data-age]').forEach(n => {
      const delayed = limit > 0 && (now - Date.parse(n.dataset.age)) >= limit * 60000;
      const text = `${delayed ? 'Demorado · ' : ''}${n.dataset.ageLabel || ''}${elapsed(n.dataset.age)}`;
      if (n.textContent !== text) n.textContent = text;
      n.closest('.order-card')?.classList.toggle('order-attention', delayed);
      n.closest('.turno-item')?.classList.toggle('turno-demora', delayed);
    });
  }
  setInterval(updateAges, 30000);
  function orderCard(pedido, action = '') {
    const timed = 'status_desde' in pedido;
    const since = timed ? pedido.status_desde : pedido.created_at;
    const label = timed ? (statusNames[pedido.status] || 'Pedido') + ' ' : 'Pedido ';
    return `<article id="pedido-${pedido.id}" class="surface order-card"><div class="order-header"><div><strong class="ticket-table">Mesa ${String(pedido.mesa_numero).padStart(2,'0')}</strong><span class="ticket-identity">Comanda #${pedido.sessao} · Pedido #${pedido.id}</span></div><time class="order-age" datetime="${escape(since)}" data-age="${escape(since)}" data-age-label="${escape(label)}">${escape(label)}${elapsed(since)}</time></div>${itemList(pedido)}${pedido.observacao ? `<p class="order-note"><strong>Observação do pedido:</strong> ${escape(pedido.observacao)}</p>` : ''}${action}</article>`;
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-close]');
    if (button) document.getElementById(button.dataset.close).close();
  });
  document.addEventListener('close', event => {
    event.target.querySelectorAll?.('[data-dialog-feedback]').forEach(node => { node.hidden = true; });
    if (event.target.returnFocus?.isConnected) event.target.returnFocus.focus({preventScroll:true});
  }, true);
  const areaPicker = document.querySelector('[data-area-picker]');
  if (areaPicker) {
    document.addEventListener('pointerdown', event => {
      if (areaPicker.open && !areaPicker.contains(event.target)) areaPicker.open = false;
    });
    areaPicker.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !areaPicker.open) return;
      areaPicker.open = false;
      areaPicker.querySelector('summary').focus();
    });
  }
  const connection = () => { document.querySelector('#connection').hidden = navigator.onLine || Boolean(document.querySelector('#network-state')); if (!navigator.onLine) network('offline'); };
  window.addEventListener('online', connection);
  window.addEventListener('offline', connection);
  connection();
  const openDialog = dialog => { dialog.returnFocus = document.activeElement; dialog.showModal(); };
  return {uuid, money, escape, statusNames, api, feedback, poll, itemList, orderCard, elapsed, updateAges, openDialog, connectionStatus};
})();
