'use strict';
(() => {
  const el = id => document.getElementById(id);
  const dialog = el('central-avisos'), popup = el('aviso-popup');
  if (!dialog) return;
  let anterior = null, timer, audio, chave = '', usuario, assinatura;
  const abrir = el('abrir-avisos'), somBotao = el('avisos-som');
  const tabPendentes = el('avisos-tab-pendentes'), tabHistorico = el('avisos-tab-historico');
  const soundKey = 'mesafacil-som-equipe';
  let som = lerLocal(soundKey) === '1', carregado = false;
  function lerLocal(chave) {
    try { return localStorage.getItem(chave); } catch { return null; }
  }
  function salvarLocal(chave, valor) {
    try { localStorage.setItem(chave, valor); } catch {}
  }
  function rotuloSom() {
    somBotao.textContent = som ? 'Ativado' : 'Desativado';
    somBotao.setAttribute('aria-checked', String(som));
  }
  rotuloSom();
  function tocar() {
    if (!som || audio?.state !== 'running') return;
    const onda = audio.createOscillator(), volume = audio.createGain();
    onda.frequency.value = 680; volume.gain.setValueAtTime(0.08, audio.currentTime);
    volume.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.18);
    onda.connect(volume).connect(audio.destination);
    onda.start(); onda.stop(audio.currentTime + 0.19);
  }
  async function liberarAudio() {
    if (window.AudioContext) { audio ||= new AudioContext(); await audio.resume(); }
  }
  function liberarSomSalvo() {
    if (som) liberarAudio().catch(() => {});
  }
  document.addEventListener('pointerdown', liberarSomSalvo, {once:true});
  document.addEventListener('keydown', liberarSomSalvo, {once:true});
  somBotao.onclick = async () => {
    som = !som;
    salvarLocal(soundKey, som ? '1' : '0');
    rotuloSom();
    if (som) {
      try { await liberarAudio(); tocar(); } catch {}
    }
  };
  function trocarAba(historico) {
    tabPendentes.setAttribute('aria-pressed', String(!historico));
    tabHistorico.setAttribute('aria-pressed', String(historico));
    el('avisos-pendentes').hidden = historico;
    el('avisos-historico').hidden = !historico;
    el('avisos-ajuda').hidden = historico || !carregado;
    dialog.querySelector('.notice-scroll').scrollTop = 0;
  }
  tabPendentes.onclick = () => trocarAba(false);
  tabHistorico.onclick = () => trocarAba(true);
  abrir.onclick = () => { trocarAba(false); MF.openDialog(dialog); };
  popup.querySelector('button').onclick = () => { popup.hidden = true; abrir.focus(); };

  function preencherLink(link, aviso, pendente) {
    const caminho = new URL(aviso.caminho, location.origin);
    if (pendente && /^#pedido-\d+$/.test(caminho.hash)) link.textContent = 'Ver pedido';
    else if (pendente && /^#comanda-\d+$/.test(caminho.hash)) link.textContent = 'Ver conta';
    else if (pendente && /^#mesa-\d+$/.test(caminho.hash)) link.textContent = 'Ver mesa';
    else if (pendente && /^#checkout-\d+$/.test(caminho.hash)) link.textContent = 'Conferir pagamento';
    else if (caminho.pathname.startsWith('/cozinha/')) link.textContent = 'Ver cozinha';
    else if (caminho.pathname.startsWith('/garcom/entregas/')) link.textContent = 'Ver entregas';
    else if (caminho.pathname.startsWith('/garcom/contas/')) link.textContent = 'Ver contas';
    else if (caminho.pathname.startsWith('/admin/relatorios/')) link.textContent = 'Ver recebimentos';
    else link.textContent = 'Abrir painel';
    link.href = caminho.pathname + caminho.search + (pendente ? caminho.hash : '');
    link.setAttribute('aria-label', `${link.textContent} · ${aviso.mensagem}`);
  }

  const relogio = new Intl.DateTimeFormat('pt-BR', {dateStyle:'short', timeStyle:'short'});
  function listar(id, dados, vazio, pendentes) {
    const lista = el(id);
    const foco = lista.contains(document.activeElement) ? document.activeElement.dataset.aviso : null;
    const fragmento = document.createDocumentFragment();
    if (!dados.length) {
      const item = document.createElement('li');
      item.className = 'notice-state';
      item.textContent = vazio;
      fragmento.append(item);
    }
    for (const a of dados) {
      const item = document.createElement('li'), link = document.createElement('a');
      const texto = document.createElement('div'), mensagem = document.createElement('strong');
      mensagem.textContent = a.mensagem;
      texto.append(mensagem);
      const momento = new Date(a.criado_em);
      if (a.criado_em && Number.isFinite(momento.getTime())) {
        const horario = document.createElement('time');
        horario.dateTime = a.criado_em;
        horario.textContent = relogio.format(momento);
        texto.append(horario);
      }
      preencherLink(link, a, pendentes.has(a.id));
      link.className = 'nav-button notice-link';
      link.dataset.aviso = String(a.id);
      link.onclick = () => dialog.close();
      item.append(texto, link);
      fragmento.append(item);
    }
    lista.replaceChildren(fragmento);
    if (foco) {
      const atual = Array.from(lista.querySelectorAll('a')).find(link => link.dataset.aviso === foco);
      (atual || (lista === el('avisos-pendentes') ? tabPendentes : tabHistorico)).focus({preventScroll:true});
    }
  }
  let ultimo = '';
  async function atualizar() {
    const status = el('avisos-carregamento');
    let d;
    try {
      d = await MF.api('/api/equipe/avisos/');
    } catch {
      status.textContent = carregado ? 'Atualização indisponível. Exibindo os últimos avisos.' : 'Não foi possível carregar os avisos. Tentaremos novamente.';
      status.hidden = false;
      return;
    }
    carregado = true;
    status.hidden = true;
    el('avisos-ajuda').hidden = tabHistorico.getAttribute('aria-pressed') === 'true';
    usuario = d.usuario; chave = d.push;
    const novos = d.historico.filter(a => anterior !== null && a.id > anterior && a.autor_id_evento !== usuario);
    anterior = Math.max(anterior || 0, ...d.historico.map(a => a.id));
    const pendentes = new Set(d.pendentes.map(a => a.id));
    const assinaturaLista = JSON.stringify([d.pendentes,d.historico]);
    if (assinaturaLista !== ultimo) {
      ultimo = assinaturaLista;
      for (const id of ['avisos-numero', 'avisos-total']) {
        const contador = el(id);
        contador.textContent = pendentes.size;
        contador.hidden = pendentes.size === 0;
      }
      const total = pendentes.size === 1 ? '1 ação pendente' : `${pendentes.size} ações pendentes`;
      abrir.setAttribute('aria-label', 'Avisos, ' + total);
      listar('avisos-pendentes',d.pendentes,'Tudo em dia. Nenhuma ação pendente.',pendentes);
      listar('avisos-historico',d.historico,'Nenhum aviso recebido ainda.',pendentes);
    }
    const lastAlert = 'mf-aviso-exibido-' + usuario;
    if (novos.length && novos[0].id > Number(lerLocal(lastAlert) || 0)) {
      salvarLocal(lastAlert, String(novos[0].id));
      const a = novos[0], link = el('aviso-link');
      preencherLink(link, a, pendentes.has(a.id));
      const resumo = a.mensagem + (novos.length > 1 ? ` · +${novos.length - 1} em Avisos` : '');
      el('aviso-mensagem').textContent = resumo;
      el('aviso-anuncio').textContent = resumo;
      popup.hidden = false;
      clearTimeout(timer);
      timer = setTimeout(() => { if (!popup.contains(document.activeElement)) popup.hidden = true; }, 10000);
      tocar();
    }
    const compativel = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
    el('avisos-push').hidden = !(chave && compativel);
    if (chave && compativel && assinatura === undefined) {
      const reg = await navigator.serviceWorker.ready;
      assinatura = await reg.pushManager.getSubscription();
      if (assinatura && Notification.permission === 'granted') {
        await MF.api('/api/equipe/push/', {method:'POST', body:JSON.stringify(assinatura)});
        el('avisos-push').textContent = 'Desativar avisos neste aparelho';
      }
    }
  }
  el('avisos-push').onclick = async () => {
    try {
      if (!assinatura && await Notification.requestPermission() !== 'granted') {
        el('avisos-config').textContent = 'Permita notificações nas configurações do aparelho.'; return;
      }
      const reg = await navigator.serviceWorker.ready;
      if (assinatura) {
        await MF.api('/api/equipe/push/', {method:'DELETE',body:JSON.stringify({endpoint:assinatura.endpoint})});
        await assinatura.unsubscribe(); assinatura = null;
      } else {
        const bin = atob(chave.replace(/-/g,'+').replace(/_/g,'/'));
        assinatura = await reg.pushManager.subscribe({userVisibleOnly:true,
          applicationServerKey:Uint8Array.from(bin, c => c.charCodeAt(0))});
        await MF.api('/api/equipe/push/', {method:'POST',body:JSON.stringify(assinatura)});
      }
      el('avisos-push').textContent = assinatura ? 'Desativar avisos neste aparelho' : 'Ativar avisos no aparelho';
    } catch { el('avisos-config').textContent = 'Não foi possível configurar as notificações neste aparelho.'; }
  };
  MF.poll(atualizar);
})();
