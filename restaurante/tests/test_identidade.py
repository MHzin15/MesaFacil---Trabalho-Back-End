from io import BytesIO
from base64 import b64encode

from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from restaurante.models import IdentidadeRestaurante, Mesa, Perfil


class IdentidadeRestauranteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pessoas = {}
        for funcao in ('ADMIN', 'GARCOM', 'COZINHA'):
            pessoa = get_user_model().objects.create_user(username=funcao.lower())
            Perfil.objects.create(user=pessoa, role=funcao)
            cls.pessoas[funcao] = pessoa
        cls.cadastro = reverse('gestao:identidade')
        cls.dados = {'nome': 'Cantina da Praça', 'cor': '#20504A'}

    def setUp(self):
        self.client.force_login(self.pessoas['ADMIN'])

    def test_leitura_inicial_preserva_marca_existente_sem_escrita(self):
        self.assertEqual(self.client.get(self.cadastro).json(),
                         {'nome': 'MesaFácil', 'cor': '#ae452c', 'logo_url': ''})
        self.assertFalse(IdentidadeRestaurante.objects.exists())
        self.assertEqual(self.client.get(reverse('logo-restaurante')).status_code, 404)
        self.assertContains(self.client.get(reverse('gestao:inicio')), 'class="brand-mark"')

    def test_apenas_administrador_pode_configurar(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.cadastro, self.dados).status_code, 302)
        for role in ('GARCOM', 'COZINHA'):
            with self.subTest(role=role):
                self.client.force_login(self.pessoas[role])
                self.assertEqual(self.client.get(self.cadastro).status_code, 403)
                self.assertEqual(self.client.post(self.cadastro, self.dados).status_code, 403)
        protegido = Client(enforce_csrf_checks=True)
        protegido.force_login(self.pessoas['ADMIN'])
        self.assertEqual(protegido.post(self.cadastro, self.dados).status_code, 403)
        self.assertFalse(IdentidadeRestaurante.objects.exists())

    def test_logo_publico_com_reducao_e_remocao_explicita(self):
        imagem = BytesIO()
        Image.new('RGB', (800, 400), 'navy').save(imagem, 'JPEG')
        arquivo = SimpleUploadedFile('origem.jpg', imagem.getvalue(), content_type='image/jpeg')
        resultado = self.client.post(self.cadastro, {**self.dados, 'logo': arquivo})
        self.assertEqual(resultado.status_code, 200, resultado.content)
        self.assertEqual(resultado.json()['cor'], '#20504a')
        url = resultado.json()['logo_url']
        for destino in ('gestao:inicio', 'gestao:mesas', 'gestao:identidade-editar'):
            with self.subTest(destino=destino):
                gestao = self.client.get(reverse(destino))
                self.assertContains(gestao, 'class="house-brand" href="/admin/"')
                self.assertContains(gestao, 'aria-label="Cantina da Praça · Visão geral da Gestão"')
                self.assertContains(gestao, f'class="house-logo" src="{url}"')
        for destino in ('inicio', 'login'):
            with self.subTest(destino=destino):
                pagina_publica = Client().get(reverse(destino))
                self.assertContains(pagina_publica, 'class="house-brand" href="/"')
                self.assertContains(pagina_publica, f'class="house-logo" src="{url}"')
        equipe = Client()
        for role, destino in (('GARCOM', 'garcom'), ('COZINHA', 'cozinha')):
            with self.subTest(role=role):
                equipe.force_login(self.pessoas[role])
                painel = equipe.get(reverse(destino))
                self.assertContains(painel, f'class="house-brand" href="{reverse("painel")}"')
                self.assertContains(painel, f'class="house-logo" src="{url}"')
        resposta = Client().get(url)
        self.assertEqual(resposta['Content-Type'], 'image/png')
        with Image.open(BytesIO(resposta.content)) as publica:
            self.assertEqual(publica.size, (384, 192))
            self.assertEqual(publica.format, 'PNG')
        self.assertEqual(self.client.post(self.cadastro, self.dados).json()['logo_url'], url)
        self.assertEqual(self.client.post(self.cadastro, {**self.dados, 'remover_logo': 'on'}).json()['logo_url'], '')
        self.assertEqual(Client().get(url).status_code, 404)
        gestao = self.client.get(reverse('gestao:inicio'))
        self.assertNotContains(gestao, 'class="house-logo"')
        self.assertContains(gestao, 'class="house-monogram"')
        self.assertEqual(LogEntry.objects.filter(content_type__model='identidaderestaurante').count(), 3)

    def test_validacao_de_campos_antes_de_salvar(self):
        for alteracao, campo in [
            ({'nome': '  '}, 'nome'),
            ({'cor': 'tomate'}, 'cor'),
            ({'logo': SimpleUploadedFile('marca.png', b'formato incorreto')}, 'logo'),
            ({'logo': SimpleUploadedFile('grande.jpg', b'1' * (5 * 1024 * 1024 + 1))}, 'logo'),
        ]:
            with self.subTest(campo=campo):
                resposta = self.client.post(self.cadastro, {**self.dados, **alteracao})
                self.assertEqual(resposta.status_code, 400)
                self.assertIn(campo, resposta.json()['erros'])
        self.assertFalse(IdentidadeRestaurante.objects.exists())

    def test_formulario_e_cartoes_usam_identidade_e_mesmo_qr_individual(self):
        ativa = Mesa.objects.create(numero=8)
        Mesa.objects.create(numero=9, ativa=False)
        editor = reverse('gestao:identidade-editar')
        folha = reverse('gestao:cartoes-mesa')
        self.assertContains(self.client.get(editor), 'Salvar identidade')
        self.assertRedirects(self.client.post(editor, self.dados), editor)
        self.assertContains(self.client.get(reverse('cliente', args=[ativa.token_uuid])), self.dados['nome'])
        codigo = self.client.get(reverse('qr-download', args=[ativa.pk])).content
        resposta = self.client.get(folha)
        self.assertContains(resposta, self.dados['nome'])
        self.assertContains(resposta, 'data:image/png;base64,' + b64encode(codigo).decode('ascii'))
        self.assertNotContains(resposta, 'Mesa 09')
        self.client.force_login(self.pessoas['GARCOM'])
        self.assertEqual(self.client.get(editor).status_code, 403)
        self.assertEqual(self.client.get(folha).status_code, 403)
