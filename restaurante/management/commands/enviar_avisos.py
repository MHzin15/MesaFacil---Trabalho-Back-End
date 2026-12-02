import json
import time
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, transaction
from django.utils import timezone
from restaurante.models import EnvioPush
from restaurante.avisos import visiveis


@transaction.atomic
def enviar_um():
    from pywebpush import webpush, WebPushException
    from requests.exceptions import RequestException
    job = EnvioPush.objects.select_for_update(skip_locked=True, of=('self',)).select_related(
        'aviso','inscricao__usuario__perfil').filter(proximo_em__lte=timezone.now()).order_by('pk').first()
    if not job:
        return False
    aviso, sub = job.aviso, job.inscricao
    session = Session.objects.filter(pk=sub.sessao_login, expire_date__gt=timezone.now()).first()
    dados = session.get_decoded() if session else {}
    if (dados.get(SESSION_KEY) != str(sub.usuario_id) or not sub.usuario.is_active or
            dados.get(HASH_SESSION_KEY) != sub.usuario.get_session_auth_hash()):
        sub.delete()
        return True
    if not aviso.pendente or (aviso.expira_em and aviso.expira_em <= timezone.now()) or not visiveis(sub.usuario).filter(pk=aviso.pk).exists():
        job.delete()
        return True
    try:
        webpush(subscription_info={'endpoint':sub.endpoint, 'keys':sub.chaves},
            data=json.dumps({'id':aviso.pk,'mensagem':aviso.mensagem,'caminho':aviso.caminho,'usuario':sub.usuario_id}),
            vapid_private_key=settings.VAPID_PRIVATE_KEY, vapid_claims={'sub':settings.VAPID_SUBJECT},
            ttl=120, timeout=5)
    except (WebPushException, RequestException, ValueError) as exc:
        if getattr(getattr(exc, 'response', None), 'status_code', None) in (404,410):
            sub.delete()
            return True
        job.tentativas += 1
        job.proximo_em = timezone.now() + timedelta(seconds=min(300, 2 ** min(job.tentativas,8)))
        job.save(update_fields=['tentativas','proximo_em'])
        return True
    job.delete()
    return True


class Command(BaseCommand):
    help = 'Entrega notificações Web Push da equipe.'
    def add_arguments(self, parser):
        parser.add_argument('--uma-vez', action='store_true')

    def handle(self, **options):
        if not all((settings.VAPID_PUBLIC_KEY, settings.VAPID_PRIVATE_KEY, settings.VAPID_SUBJECT)):
            raise CommandError('Configure as chaves VAPID e o contato do restaurante.')
        while True:
            close_old_connections()
            if not enviar_um():
                if options['uma_vez']:
                    return
                time.sleep(2)
