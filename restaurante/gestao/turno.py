"""Resumo das pendências com atalhos para as telas operacionais."""
from django.db.models import Case, CharField, F, OuterRef, Subquery, Value, When
from django.db.models.functions import Cast, Concat
from django.urls import reverse

from restaurante.models import AvisoEquipe, Checkout, Pedido, SessaoMesa


ETAPAS = {
    'PRONTO': (0, 'Pronto para retirar'),
    'RECEBIDO': (1, 'Aguardando início do preparo'),
    'EM_PREPARACAO': (4, 'Em preparo'),
    'A_CAMINHO': (5, 'A caminho da mesa'),
}


def pendencias_turno(limite=6):
    # Cada fonte traz no máximo um item a mais para sinalizar que há outras pendências.
    amostra = limite + 1
    pedidos = (Pedido.objects.filter(sessao__ativa=True, status__in=ETAPAS).com_etapa()
               .annotate(prioridade=Case(*[When(status=status, then=Value(ordem))
                                          for status, (ordem, _) in ETAPAS.items()]))
               .order_by('prioridade', F('status_desde').asc(nulls_last=True), 'pk')
               .values('pk', 'sessao_id', 'sessao__mesa__numero', 'status', 'status_desde', 'prioridade')[:amostra])
    contas = (SessaoMesa.objects.filter(ativa=True, conta_solicitada=True)
              .order_by(F('conta_solicitada_em').asc(nulls_last=True), 'pk')
              .values('pk', 'mesa__numero', 'conta_solicitada_em')[:amostra])
    aviso = (AvisoEquipe.objects.filter(grupo='ADMIN', chave=Concat(Value('checkout:'), Cast(OuterRef('pk'), CharField())))
             .order_by('-criado_em', '-pk').values('criado_em')[:1])
    conferencias = (Checkout.objects.filter(estado='CONFERIR').annotate(desde=Subquery(aviso))
                    .order_by(F('desde').asc(nulls_last=True), 'pk')
                    .values('pk', 'sessao_id', 'sessao__mesa__numero', 'desde')[:amostra])

    pendencias = [dict(prioridade=p['prioridade'], mesa=p['sessao__mesa__numero'], etapa=ETAPAS[p['status']][1],
                       desde=p['status_desde'], referencia=f"Pedido #{p['pk']} · Comanda #{p['sessao_id']}",
                       url=reverse('gestao:pedido', args=[p['pk']]), acao='Ver pedido') for p in pedidos]
    pendencias.extend(dict(prioridade=3, mesa=c['mesa__numero'], etapa='Fechamento solicitado',
                           desde=c['conta_solicitada_em'], referencia=f"Comanda #{c['pk']}",
                           url=f"{reverse('garcom-contas')}?comanda={c['pk']}#comanda-{c['pk']}", acao='Ver conta')
                      for c in contas)
    pendencias.extend(dict(prioridade=2, mesa=c['sessao__mesa__numero'], etapa='Pagamento em conferência',
                           desde=c['desde'], referencia=f"Comanda #{c['sessao_id']}",
                           url=f"{reverse('gestao:relatorios')}#checkout-{c['pk']}", acao='Conferir pagamento')
                      for c in conferencias)
    pendencias.sort(key=lambda item: (item['prioridade'], item['desde'] is None, item['desde']))
    return pendencias[:limite], len(pendencias) > limite
