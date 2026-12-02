"""Fila persistida no mesmo commit das mudanças de atendimento."""
import base64
from cryptography.hazmat.primitives.asymmetric import ec
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth.signals import user_logged_out
from django.db.models import Q
from django.dispatch import receiver
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from .api_schema import CentralSerializer, InscricaoPushSerializer
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from .models import AvisoEquipe, InscricaoPush, EnvioPush
from .permissions import IsEquipe


def resolver(chave):
    AvisoEquipe.objects.filter(chave=chave, pendente=True).update(pendente=False)


def emitir(grupo, chave, mensagem, caminho, *, autor=None, destinatario=None, pendente=True, expira_em=None):
    resolver(chave)
    aviso = AvisoEquipe.objects.create(grupo=grupo, chave=chave, mensagem=mensagem, caminho=caminho,
        autor_id_evento=autor, destinatario_id=destinatario, pendente=pendente, expira_em=expira_em)
    if pendente:
        destinos = InscricaoPush.objects.filter(usuario__is_active=True, usuario__perfil__role__in=[grupo,'ADMIN'])
        if destinatario:
            destinos = destinos.filter(usuario_id=destinatario)
        if autor:
            destinos = destinos.exclude(usuario_id=autor)
        EnvioPush.objects.bulk_create([EnvioPush(aviso=aviso, inscricao_id=i)
            for i in destinos.values_list('pk', flat=True)])


def etapa(pedido, autor=None):
    grupo, texto = {
        'RECEBIDO': ('COZINHA', 'Novo pedido'), 'EM_PREPARACAO': ('COZINHA', 'Em preparo'),
        'PRONTO': ('GARCOM', 'Retirar na cozinha'), 'A_CAMINHO': ('GARCOM', 'Confirmar entrega'),
        'ENTREGUE': ('GARCOM', 'Entregue'), 'CANCELADO': ('GARCOM', 'Pedido cancelado'),
    }[pedido.status]
    rota = '/cozinha/' if grupo == 'COZINHA' else '/garcom/entregas/'
    emitir(grupo, f'pedido:{pedido.pk}', f'Mesa {pedido.sessao.mesa.numero} · {texto} · #{pedido.pk}',
        rota + f'#pedido-{pedido.pk}', autor=autor, destinatario=autor if pedido.status == 'A_CAMINHO' else None,
        pendente=pedido.status not in ('CANCELADO','ENTREGUE'))


def conta(sessao, texto, pendente, autor=None):
    emitir('GARCOM', f'conta:{sessao.pk}', f'Mesa {sessao.mesa.numero} · {texto}',
        f'/garcom/contas/#comanda-{sessao.pk}', pendente=pendente, autor=autor)


def visiveis(user):
    qs = AvisoEquipe.objects.all()
    if user.perfil.role != 'ADMIN':
        qs = qs.filter(grupo=user.perfil.role).filter(Q(destinatario_id=None) | Q(destinatario_id=user.pk))
    return qs


@extend_schema(responses={200:CentralSerializer})
@api_view(['GET'])
@permission_classes([IsEquipe])
def central(request):
    qs = visiveis(request.user)
    pendentes = qs.filter(pendente=True).filter(Q(expira_em=None) | Q(expira_em__gt=timezone.now()))
    campos = ('id','mensagem','caminho','autor_id_evento','criado_em')
    return Response({'pendentes':list(pendentes.order_by('pk').values(*campos)),
        'historico':list(qs.order_by('-pk').values(*campos)[:50]), 'usuario':request.user.pk,
        'push':settings.VAPID_PUBLIC_KEY if settings.VAPID_PRIVATE_KEY and settings.VAPID_SUBJECT else ''})


def endpoint_valido(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 2048:
        return False
    try:
        u = urlsplit(endpoint)
        host = u.hostname or ''
        return (u.scheme == 'https' and not u.username and not u.password and u.port in (None,443)
            and (host in ('fcm.googleapis.com','updates.push.services.mozilla.com') or
                 host.endswith('.push.apple.com') or host.endswith('.notify.windows.com')))
    except ValueError:
        return False


@extend_schema(request=InscricaoPushSerializer, responses={204:None})
@api_view(['POST', 'DELETE'])
@permission_classes([IsEquipe])
def inscricao(request):
    endpoint = request.data.get('endpoint')
    if not endpoint_valido(endpoint):
        return Response({'erro':'Serviço de notificações incompatível.'}, status=400)
    if request.method == 'DELETE':
        InscricaoPush.objects.filter(usuario=request.user, endpoint=endpoint).delete()
        return Response(status=204)
    keys = request.data.get('keys')
    try:
        for nome, tamanho in [('p256dh',65), ('auth',16)]:
            value = keys[nome]
            if not isinstance(value, str) or len(value) > 120 or len(base64.urlsafe_b64decode(value+'===')) != tamanho:
                raise ValueError
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), base64.urlsafe_b64decode(keys['p256dh']+'==='))
    except (TypeError, KeyError, ValueError):
        return Response({'erro':'Inscrição inválida.'}, status=400)
    InscricaoPush.objects.update_or_create(endpoint=endpoint, defaults={'usuario':request.user,
        'sessao_login':request.session.session_key,'chaves':{k:keys[k] for k in ('auth','p256dh')}})
    return Response(status=204)


@receiver(user_logged_out)
def remover_inscricao(request, **kwargs):
    if request and request.session.session_key:
        InscricaoPush.objects.filter(sessao_login=request.session.session_key).delete()
