'use strict';
(() => {
  const byId = id => document.getElementById(id), token = document.body.dataset.mesa;
  const base = `/api/mesa/${token}/`, page = `/mesa/${token}/`;
  let busy = false, transferExpires = 0;
  const filtros = byId('filtros-consulta');
  if (filtros) {
    const busca = byId('buscar-prato');
    const categorias = [...filtros.querySelectorAll('[data-categoria]')];
    const normalizar = texto => texto.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('pt-BR');
    const pratos = [...byId('pratos-consulta').querySelectorAll('[data-prato]')];
    let grupo = '';
    function filtrar() {
      const termo = normalizar(busca.value.trim());
      let encontrados = 0;
      for (const prato of pratos) {
        prato.hidden = Boolean((grupo && prato.dataset.grupo !== grupo) || !normalizar(prato.dataset.prato).includes(termo));
        if (!prato.hidden) encontrados++;
      }
      byId('consulta-vazia').hidden = encontrados > 0;
    }
    busca.addEventListener('input', filtrar);
    for (const botao of categorias) {
      botao.addEventListener('click', () => {
        grupo = botao.dataset.categoria;
        categorias.forEach(opcao => opcao.setAttribute('aria-pressed', String(opcao === botao)));
        filtrar();
      });
    }
    const detalhes = byId('detalhes-consulta');
    const conteudo = byId('conteudo-detalhes-consulta');
    byId('pratos-consulta').addEventListener('click', event => {
      const resumo = event.target.closest('summary');
      if (!resumo || !detalhes.showModal) return;
      event.preventDefault();
      const foto = resumo.querySelector('img');
      const info = resumo.querySelector('span').cloneNode(true);
      info.querySelector('strong').id = 'nome-prato-consulta';
      const opcoes = resumo.nextElementSibling;
      conteudo.replaceChildren(...(foto ? [foto.cloneNode()] : []), info, opcoes.cloneNode(true));
      MF.openDialog(detalhes);
    });
    filtros.hidden = false;
  }
  function error(message) { byId('bloqueio-erro').textContent = message; byId('bloqueio-erro').hidden = false; }
  byId('retomar-mesa').addEventListener('click', async () => {
    if (busy) return; busy = true; byId('retomar-mesa').disabled = true;
    try { await MF.api(base + 'novo-atendimento/', {method:'POST'}); location.replace(page); }
    catch (e) { error(e.message); busy = false; byId('retomar-mesa').disabled = false; }
  });
  byId('solicitar-troca').addEventListener('click', async () => {
    if (busy) return; busy = true; byId('solicitar-troca').disabled = true;
    try {
      const request = await MF.api(base + 'transferencia/', {method:'POST'});
      transferExpires = Date.parse(request.expira_em);
      byId('troca-codigo').textContent = request.codigo; byId('troca-codigo').hidden = false;
      byId('troca-feedback').textContent = 'Mostre este código à equipe. Aguarde aqui a autorização; válido por 5 minutos.';
      byId('troca-feedback').hidden = false;
    } catch (e) { error(e.message); }
    finally { busy = false; byId('solicitar-troca').disabled = false; }
  });
  MF.poll(async () => {
    const context = await MF.api(base);
    if (context.acesso_liberado) { location.replace(page); return; }
    byId('retomar-mesa').hidden = context.mesa_em_uso;
    byId('troca-area').hidden = !context.mesa_em_uso;
    const estado = context.mesa_em_uso ? 'O responsável da mesa envia os pedidos.'
      : context.atendimento_encerrado ? 'O atendimento anterior foi encerrado. Você pode continuar consultando o cardápio.'
        : 'A mesa está livre para um novo atendimento.';
    const descricao = byId('bloqueio-descricao');
    if (descricao.textContent.trim() !== estado) descricao.textContent = estado;
    if (transferExpires && Date.now() >= transferExpires) {
      byId('troca-codigo').hidden = true;
      byId('troca-feedback').textContent = 'O código expirou. Solicite a troca novamente e mostre o novo código à equipe.';
      transferExpires = 0;
    }
    MF.connectionStatus('atendimento', true);
  });
})();
