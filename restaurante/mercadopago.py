"""Checkout Pro. Valores e decisões de fechamento pertencem ao servidor."""
import hashlib
import hmac
import json
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from drf_spectacular.utils import extend_schema
from .api_schema import CheckoutInicioSerializer, CheckoutResumoSerializer
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import services
from .models import Checkout, Conta, Mesa, TransacaoGateway
from .security import validar_mesa
from .permissions import IsGarcomOuAdmin

ABERTOS = ('PENDENTE', 'CONFERIR')
ROTULOS = {'PENDENTE': 'Aguardando pagamento', 'CONFERIR': 'Pagamento em conferência',
           'APROVADO': 'Pagamento aprovado', 'EXPIRADO': 'Checkout encerrado sem pagamento'}


class Indisponivel(APIException):
    status_code = 503
    default_detail = 'Mercado Pago indisponível. Tente consultar novamente em instantes.'


def habilitado():
    return bool(settings.MP_ACCESS_TOKEN and settings.MP_WEBHOOK_SECRET and settings.MP_COLLECTOR_ID
                and settings.PUBLIC_BASE_URL.startswith('https://'))


def consultar(path, payload=None):
    req = Request('https://api.mercadopago.com' + path,
                  data=json.dumps(payload).encode() if payload is not None else None,
                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + settings.MP_ACCESS_TOKEN})
    try:
        with urlopen(req, timeout=6) as resp:
            return json.load(resp, parse_float=Decimal)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        raise Indisponivel() from None


def aberto(sessao):
    return sessao.checkouts.filter(estado__in=ABERTOS).order_by('estado', '-pk').first()


def bloquear(sessao):
    if aberto(sessao):
        services.erro('Há um pagamento online em andamento. Confira o resultado antes de alterar a conta.')


def resumo(sessao):
    tentativa = aberto(sessao)
    mensagem = ROTULOS[tentativa.estado] if tentativa else ''
    if tentativa and tentativa.estado == 'PENDENTE':
        recente = tentativa.transacoes.order_by('-atualizado_em').values_list('status', flat=True).first()
        if recente in ('rejected', 'cancelled'):
            mensagem = 'Pagamento recusado ou cancelado. Você pode retomar o checkout.'
    return {'habilitado': habilitado(), 'estado': tentativa.estado if tentativa else None, 'mensagem': mensagem}


class Revisao(serializers.Serializer):
    versao_conta = serializers.IntegerField(min_value=1)
    total_esperado = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    sessao_id = serializers.IntegerField(min_value=1)


def criar_preferencia(tentativa):
    base = settings.PUBLIC_BASE_URL
    retorno = base + reverse('retorno-checkout', args=[tentativa.referencia])
    payload = {'external_reference': str(tentativa.referencia),
               'items': [{'id': str(tentativa.sessao_id), 'title': f'Conta do restaurante #{tentativa.sessao_id}',
                          'currency_id': 'BRL', 'quantity': 1, 'unit_price': float(tentativa.valor)}],
               'payment_methods': {'excluded_payment_types': [{'id': x} for x in ('ticket', 'atm', 'prepaid_card', 'account_money')],
                                   'installments': 1},
               'back_urls': dict.fromkeys(('success', 'failure', 'pending'), retorno),
               'auto_return': 'approved', 'notification_url': base + reverse('webhook-mp') + '?source_news=webhooks',
               'expires': True, 'expiration_date_from': tentativa.criado_em.isoformat(timespec='milliseconds'),
               'expiration_date_to': tentativa.expira_em.isoformat(timespec='milliseconds')}
    pref = consultar('/checkout/preferences', payload)
    url = pref.get('init_point') if tentativa.producao else pref.get('sandbox_init_point')
    if (not pref.get('id') or str(pref.get('collector_id')) != tentativa.recebedor or not url or
            urlsplit(url).scheme != 'https' or urlsplit(url).hostname not in
            ('www.mercadopago.com.br', 'sandbox.mercadopago.com.br')):
        raise Indisponivel('Confira as credenciais e o recebedor configurado no Mercado Pago.')
    tentativa.preferencia, tentativa.url = pref['id'], url
    tentativa.save(update_fields=['preferencia', 'url'])


@extend_schema(request=Revisao, responses={200:CheckoutInicioSerializer})
@api_view(['POST'])
@permission_classes([AllowAny])
@transaction.atomic
def iniciar(request, uuid):
    if not habilitado():
        raise Indisponivel('Pagamento online ainda não configurado.')
    form = Revisao(data=request.data)
    form.is_valid(raise_exception=True)
    dados = form.validated_data
    mesa = get_object_or_404(Mesa.objects.select_for_update(), token_uuid=uuid, ativa=True)
    sessao = validar_mesa(request, mesa, sessao_id=dados['sessao_id'])
    services.validar_finalizacao(sessao)
    total = sessao.total_consumo()
    tentativa = aberto(sessao)
    versoes = {sessao.versao_conta}
    if tentativa and tentativa.versao == sessao.versao_conta:
        versoes.add(tentativa.versao_conferida)
    if total != dados['total_esperado'] or dados['versao_conta'] not in versoes:
        services.erro('A conta mudou. Atualize e confira os itens novamente.')
    if tentativa and tentativa.estado == 'PENDENTE':
        reconciliar(tentativa)
        tentativa.refresh_from_db()
        if tentativa.estado == 'APROVADO':
            return Response({'confirmado': True})
        if tentativa.estado == 'EXPIRADO':
            tentativa = None
        elif tentativa.transacoes.filter(status__in=['pending', 'in_process', 'authorized', 'in_mediation']).exists():
            return Response({'erro':'Já existe um pagamento em processamento. Aguarde a confirmação.'}, status=409)
    if tentativa and (tentativa.estado == 'CONFERIR' or tentativa.expira_em <= timezone.now()):
        return Response({'erro': 'Pagamento em conferência. Aguarde a confirmação.'}, status=409)
    if not tentativa:
        if not sessao.conta_solicitada:
            sessao = services.pedir_conta(uuid, sessao.pk, geracao=mesa.responsavel_uuid)
        tentativa = Checkout.objects.create(sessao=sessao, valor=total, versao=sessao.versao_conta,
            versao_conferida=dados['versao_conta'], recebedor=settings.MP_COLLECTOR_ID, producao=settings.MP_PRODUCAO,
            expira_em=timezone.now() + timedelta(minutes=30))
        criar_preferencia(tentativa)
        from .avisos import conta
        conta(sessao, 'Aguardando confirmação do Mercado Pago', False)
    return Response({'url': tentativa.url})


def marcar_revisao(t, motivo):
    if t.estado != 'CONFERIR':
        from .avisos import emitir
        emitir('ADMIN', f'checkout:{t.pk}', f'Conta #{t.sessao_id} · Conferir transação online',
               f'/admin/relatorios/#checkout-{t.pk}')
    t.estado, t.motivo = 'CONFERIR', motivo
    t.save(update_fields=['estado', 'motivo'])


@transaction.atomic
def registrar(p):
    try:
        ref = UUID(str(p.get('external_reference')))
    except ValueError:
        return
    original = Checkout.objects.filter(referencia=ref).first()
    if not original:
        return
    sessao = services.sessao_bloqueada(original.sessao_id)
    t = Checkout.objects.select_for_update().get(pk=original.pk)
    pid, status = str(p['id']), p['status']
    TransacaoGateway.objects.update_or_create(pagamento_id=pid, defaults={'checkout': t, 'status': status})
    if status in ('charged_back', 'refunded') or p.get('transaction_amount_refunded', 0):
        marcar_revisao(t, 'Reembolso ou contestação informado pelo provedor.')
        return
    if status != 'approved':
        return
    if t.pagamento_aprovado == pid:
        return
    try:
        valor = Decimal(str(p.get('transaction_amount')))
    except InvalidOperation:
        valor = None
    metodo = p.get('payment_type_id')
    meio = 'PIX' if p.get('payment_method_id') == 'pix' else 'CARTAO' if metodo in ('credit_card', 'debit_card') else None
    if p.get('currency_id') != 'BRL' or valor != t.valor:
        marcar_revisao(t, f"Transação #{pid}: {p.get('currency_id')} {valor}. Valor da conta: BRL {t.valor}.")
        return
    if (not meio or
            str(p.get('collector_id')) != t.recebedor or p.get('live_mode') is not t.producao or
            not sessao.ativa or sessao.versao_conta != t.versao or sessao.total_consumo() != t.valor or
            t.estado != 'PENDENTE' or sessao.pedidos.exclude(status__in=['ENTREGUE','CANCELADO']).exists()):
        marcar_revisao(t, 'Confira o recebedor, a transação e a versão da conta antes de prosseguir.')
        return
    Conta.objects.update_or_create(sessao=sessao, defaults={'valor_total': valor, 'meio_pagamento': meio,
        'origem': 'MP' if t.producao else 'MP_TESTE', 'pago': True, 'pago_em': timezone.now()})
    t.estado, t.pagamento_aprovado = 'APROVADO', pid
    t.save(update_fields=['estado', 'pagamento_aprovado'])
    services.encerrar(sessao)


def reconciliar(t):
    """Somente uma preferência vencida e sem transações em trânsito libera outro canal."""
    params = {'external_reference': str(t.referencia), 'limit': 50, 'offset': 0}
    pagamentos = set(t.transacoes.values_list('pagamento_id', flat=True))
    while True:
        resultado = consultar('/v1/payments/search?' + urlencode(params))
        for p in resultado['results']:
            if str(p.get('external_reference')) != str(t.referencia):
                raise Indisponivel()
            pagamentos.add(str(p['id']))
        params['offset'] += len(resultado['results'])
        if params['offset'] >= resultado['paging']['total']:
            break
        if not resultado['results']:
            raise Indisponivel()
    estados = []
    for pid in sorted(pagamentos):
        pagamento = consultar('/v1/payments/' + pid)
        if str(pagamento.get('id')) != pid or str(pagamento.get('external_reference')) != str(t.referencia):
            raise Indisponivel()
        registrar(pagamento)
        estados.append(pagamento['status'])
    t.refresh_from_db()
    if t.estado != 'PENDENTE' or timezone.now() < t.expira_em + timedelta(minutes=1):
        return
    pref = consultar('/checkout/preferences/' + t.preferencia)
    from django.utils.dateparse import parse_datetime
    fim = parse_datetime(pref['expiration_date_to']) if pref.get('expiration_date_to') else None
    if (pref.get('expires') and fim and timezone.is_aware(fim) and fim <= timezone.now()
            and all(s in ('rejected', 'cancelled') for s in estados)):
        if Checkout.objects.filter(pk=t.pk, estado='PENDENTE').update(estado='EXPIRADO'):
            from .avisos import conta
            conta(t.sessao, 'Checkout vencido · conferir conta', True)


@extend_schema(request=None, responses={200:CheckoutResumoSerializer})
@api_view(['POST'])
@permission_classes([IsGarcomOuAdmin])
@transaction.atomic
def conferir(request, sessao_id):
    sessao = services.sessao_bloqueada(sessao_id)
    t = aberto(sessao)
    if t:
        reconciliar(t)
    return Response(resumo(sessao))


@csrf_exempt
@require_POST
def webhook(request):
    pid = request.GET.get('data.id', '')
    rid = request.headers.get('x-request-id', '')
    parts = dict(item.strip().split('=', 1) for item in request.headers.get('x-signature', '').split(',') if '=' in item)
    ts = parts.get('ts', '')
    if not (habilitado() and re.fullmatch(r'[0-9]{1,24}', pid) and rid and ts.isdigit()):
        return HttpResponse(status=403)
    msg = f'id:{pid};request-id:{rid};ts:{ts};'
    assinatura = hmac.new(settings.MP_WEBHOOK_SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(assinatura, parts.get('v1', '')):
        return HttpResponse(status=403)
    try:
        pagamento = consultar('/v1/payments/' + pid)
        if str(pagamento.get('id')) != pid:
            return HttpResponse(status=503)
        registrar(pagamento)
    except Indisponivel:
        return HttpResponse(status=503)
    return HttpResponse(status=200)


@never_cache
def retorno(request, ref):
    t = get_object_or_404(Checkout.objects.select_related('sessao__mesa'), referencia=ref)
    # O retorno é somente leitura e nunca decide o resultado pelo query string.
    from .security import chave_comanda
    if str(chave_comanda(request, t.sessao.mesa)) != str(t.sessao.acesso_uuid):
        return HttpResponse('Para consultar a conta, volte ao aparelho responsável.', status=403)
    return render(request, 'restaurante/retorno.html', {'checkout': t, 'rotulo': ROTULOS[t.estado]})
