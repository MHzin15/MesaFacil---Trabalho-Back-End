import hashlib
import hmac
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from restaurante import services
from restaurante.models import (Mesa, SessaoMesa, Perfil, Produto, Categoria, Checkout, Conta,
                                AvisoEquipe, HistoricoStatusPedido, TransacaoGateway)
from restaurante.tempos import tempos_pedido
from .support import entrar_cliente, conferencia


@override_settings(MP_ACCESS_TOKEN='teste', MP_COLLECTOR_ID='42', MP_WEBHOOK_SECRET='segredo',
                   MP_PRODUCAO=False, PUBLIC_BASE_URL='https://restaurante.example')
class AtendimentoCheckoutTests(TestCase):
    def setUp(self):
        self.mesa = Mesa.objects.create(numero=8)
        self.sessao = SessaoMesa.objects.create(mesa=self.mesa)
        self.cliente = APIClient()
        entrar_cliente(self.cliente, self.mesa)
        self.cozinha = self.funcionario('chef', 'COZINHA')
        self.garcom = self.funcionario('garcom', 'GARCOM')
        self.colega = self.funcionario('colega', 'GARCOM')
        self.equipe = APIClient()
        produto = Produto.objects.create(categoria=Categoria.objects.create(nome='Pratos'), nome='Lanche', preco='10.00')
        r = self.cliente.post('/api/pedidos/criar/', {'mesa_uuid':str(self.mesa.token_uuid),
            'sessao_id':self.sessao.pk,'itens':[{'produto_id':produto.pk,'quantidade':1}]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.pedido = r.data['id']
        self.url = f'/api/mesa/{self.mesa.token_uuid}/checkout/'
        self.pref = {'id':'pref-1', 'collector_id':42, 'sandbox_init_point':'https://sandbox.mercadopago.com.br/checkout/v1/redirect?pref_id=p1'}

    def funcionario(self, nome, role):
        user = User.objects.create_user(nome)
        Perfil.objects.create(user=user, role=role)
        return user

    def etapa(self, status, autor):
        self.equipe.force_authenticate(autor)
        return self.equipe.patch(f'/api/pedidos/{self.pedido}/status/', {'status':status}, format='json')

    def entregar(self):
        for status, u in [('EM_PREPARACAO',self.cozinha),('PRONTO',self.cozinha),
                          ('A_CAMINHO',self.garcom),('ENTREGUE',self.garcom)]:
            self.assertEqual(self.etapa(status,u).status_code,200)

    def iniciar(self):
        return self.cliente.post(self.url, {'sessao_id':self.sessao.pk, **conferencia(self.sessao)}, format='json')

    def pagamento(self, status='approved', valor='10.00'):
        return {'id':123, 'external_reference':str(Checkout.objects.get().referencia),
                'transaction_amount':valor,'collector_id':42,'live_mode':False,'currency_id':'BRL',
                'payment_method_id':'pix','status':status}

    def webhook(self, assinatura=True):
        pid = '123'
        digest = hmac.new(b'segredo',b'id:123;request-id:rid;ts:123;',hashlib.sha256).hexdigest()
        return self.cliente.post('/api/pagamentos/mercadopago/webhook/?data.id='+pid,
            {}, format='json', HTTP_X_REQUEST_ID='rid', HTTP_X_SIGNATURE='ts=123,v1='+(digest if assinatura else 'x'))

    @patch('restaurante.mercadopago.consultar')
    def test_fluxo_aprovacao_duplicada_e_bloqueio_caixa(self, gateway):
        gateway.return_value = self.pref
        self.assertEqual(self.iniciar().status_code,400)
        self.entregar()
        dados = {'sessao_id':self.sessao.pk, **conferencia(self.sessao)}
        primeiro = self.cliente.post(self.url,dados,format='json')
        self.assertEqual(primeiro.status_code,200,primeiro.data)
        gateway.return_value = {'results':[], 'paging':{'total':0}}
        self.assertEqual(self.cliente.post(self.url,dados,format='json').data,primeiro.data)
        self.assertEqual(Checkout.objects.count(),1)
        self.equipe.force_authenticate(self.garcom)
        resposta = self.equipe.post(f'/api/sessoes/{self.sessao.pk}/pagamento/',
            {'meio_pagamento':'CARTAO',**conferencia(self.sessao)},format='json')
        self.assertEqual(resposta.status_code,400)
        self.assertEqual(self.webhook(False).status_code,403)
        gateway.return_value = self.pagamento('pending')
        self.assertEqual(self.webhook().status_code,200)
        self.assertFalse(Conta.objects.filter(pago=True).exists())
        gateway.return_value = self.pagamento()
        self.assertEqual(self.webhook().status_code,200)
        self.assertEqual(self.webhook().status_code,200)
        self.sessao.refresh_from_db()
        self.assertFalse(self.sessao.ativa)
        self.assertEqual(Conta.objects.get().origem,'MP_TESTE')
        self.assertEqual(TransacaoGateway.objects.count(),1)

    @patch('restaurante.mercadopago.consultar')
    def test_divergencia_e_rejeicao(self, gateway):
        self.entregar()
        gateway.return_value = self.pref
        self.iniciar()
        gateway.return_value = self.pagamento('rejected')
        self.webhook()
        self.assertTrue(SessaoMesa.objects.get().ativa)
        gateway.return_value = self.pagamento(valor='9.99')
        self.webhook()
        self.assertEqual(Checkout.objects.get().estado,'CONFERIR')
        self.assertTrue(AvisoEquipe.objects.filter(grupo='ADMIN', pendente=True).exists())
        self.assertFalse(Conta.objects.filter(pago=True).exists())

    @patch('restaurante.mercadopago.consultar')
    def test_expirar_exige_conferir_provedor(self, gateway):
        self.entregar()
        gateway.return_value = self.pref
        self.iniciar()
        fim = timezone.now()-timedelta(minutes=3)
        Checkout.objects.update(expira_em=fim)
        url = f'/api/sessoes/{self.sessao.pk}/conferir-checkout/'
        self.equipe.force_authenticate(self.garcom)
        gateway.side_effect = [{'results':[self.pagamento('pending')],'paging':{'total':1}},
            self.pagamento('pending'), {'expires':True,'expiration_date_to':fim.isoformat()}]
        self.assertEqual(self.equipe.post(url).data['estado'],'PENDENTE')
        # A busca pode omitir um Pix conhecido. Consulte seu ID antes de liberar a mesa.
        gateway.side_effect = [{'results':[],'paging':{'total':0}},
            self.pagamento('rejected'), {'expires':True,'expiration_date_to':fim.isoformat()}]
        self.assertIsNone(self.equipe.post(url).data['estado'])

    def test_fila_compartilhada_e_tempo_por_etapa(self):
        self.etapa('EM_PREPARACAO', self.cozinha)
        self.etapa('PRONTO', self.cozinha)
        self.equipe.force_authenticate(self.colega)
        self.assertEqual(len(self.equipe.get('/api/equipe/avisos/').data['pendentes']),1)
        self.assertIsNotNone(self.equipe.get('/api/garcom/').data['pedidos_prontos'][0]['status_desde'])
        self.assertEqual(self.etapa('A_CAMINHO',self.garcom).status_code,200)
        self.assertEqual(self.etapa('A_CAMINHO',self.colega).status_code,400)
        self.assertEqual(self.etapa('ENTREGUE',self.colega).status_code,403)
        self.assertFalse(self.equipe.get('/api/equipe/avisos/').data['pendentes'])
        self.assertEqual(self.etapa('ENTREGUE',self.garcom).status_code,200)
        eventos = list(HistoricoStatusPedido.objects.order_by('pk'))
        eventos[3].alterado_em = eventos[2].alterado_em + timedelta(minutes=6)
        self.assertEqual(dict(tempos_pedido(eventos))['Espera pela retirada'],'6 min 00 s')

    def test_checkout_privado_e_valor_recalculado(self):
        self.entregar()
        dados = {'sessao_id':self.sessao.pk, **conferencia(self.sessao)}
        self.assertEqual(APIClient().post(self.url, dados, format='json').status_code, 403)
        dados['total_esperado'] = '0.01'
        self.assertEqual(self.cliente.post(self.url, dados, format='json').status_code, 400)
        self.assertFalse(Checkout.objects.exists())

    @patch('pywebpush.webpush')
    def test_push_respeita_perfil_e_logout(self, webpush):
        from restaurante.avisos import emitir
        from restaurante.management.commands.enviar_avisos import enviar_um
        from restaurante.models import EnvioPush, InscricaoPush

        self.equipe.force_login(self.garcom)
        inscricao = InscricaoPush.objects.create(usuario=self.garcom, sessao_login=self.equipe.session.session_key,
            endpoint='https://fcm.googleapis.com/fcm/send/teste', chaves={})
        emitir('GARCOM', 'teste:1', 'Retirar pedido', '/garcom/entregas/')
        emitir('COZINHA', 'teste:2', 'Iniciar preparo', '/cozinha/')
        self.assertEqual(EnvioPush.objects.filter(inscricao=inscricao).count(), 1)
        self.assertTrue(enviar_um())
        webpush.assert_called_once()
        emitir('GARCOM', 'teste:3', 'Conferir conta', '/garcom/contas/')
        self.equipe.logout()
        self.assertFalse(EnvioPush.objects.exists())
        self.assertFalse(InscricaoPush.objects.exists())
