from decimal import Decimal
import re
from django.core.validators import MinValueValidator, RegexValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.conf import settings
from .validators import validar_tamanho_foto
from .opcoes import validar_grupos_opcoes, versao_opcoes
import uuid


class IdentidadeRestaurante(models.Model):
    """Identidade visual da única casa atendida por esta instalação."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    nome = models.CharField(max_length=80, default='MesaFácil', verbose_name='Nome do restaurante')
    cor = models.CharField(max_length=7, default='#ae452c', verbose_name='Cor da casa', validators=[
        RegexValidator(r'\A#[0-9a-fA-F]{6}\Z', 'Informe uma cor no formato #RRGGBB.'),
    ])
    logo_png = models.BinaryField(null=True, editable=False)
    logo_versao = models.CharField(max_length=64, blank=True, editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(pk=1), name='identidade_restaurante_unica')]

    @classmethod
    def atual(cls):
        return cls.objects.defer('logo_png').filter(pk=1).first() or cls()

    @property
    def logo_url(self):
        from django.urls import reverse
        if self.logo_versao:
            return f"{reverse('logo-restaurante')}?v={self.logo_versao}"
        return ''

    @property
    def marca_personalizada(self):
        return bool(self.logo_versao) or self.nome != 'MesaFácil'

    @property
    def cor_segura(self):
        return self.cor if re.fullmatch(r'#[0-9a-fA-F]{6}', self.cor) else '#ae452c'

    @property
    def cor_texto(self):
        cor = self.cor_segura
        canais = [int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canais]
        luminosidade = sum(c * peso for c, peso in zip(linear, (0.2126, 0.7152, 0.0722)))
        return '#000000' if luminosidade > 0.179 else '#ffffff'

    def __str__(self):
        return self.nome


class LoginRateBucket(models.Model):
    """Contadores compartilhados entre workers; sem usuário/IP em texto puro."""

    key = models.CharField(max_length=64, primary_key=True)
    attempts = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)


# ============================================================
# Perfil de usuário (Cozinha, Garçom, Administrador)
# ============================================================
class Perfil(models.Model):
    ROLE_CHOICES = [
        ('ADMIN', 'Administrador'),
        ('COZINHA', 'Cozinha'),
        ('GARCOM', 'Garçom'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='perfil',
    )
    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        verbose_name='Perfil',
    )

    class Meta:
        verbose_name = 'Perfil'
        verbose_name_plural = 'Perfis'

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} — {self.get_role_display()}"


# ============================================================
# Mesa
# ============================================================
class MesaQuerySet(models.QuerySet):
    def com_sessao_ativa(self):
        from django.utils import timezone
        return self.prefetch_related(models.Prefetch(
            'sessoes', queryset=SessaoMesa.objects.filter(ativa=True),
            to_attr='_sessoes_ativas',
        ), models.Prefetch('trocas_responsavel', queryset=TrocaResponsavel.objects.filter(
            autorizada_em__isnull=True, expira_em__gt=timezone.now()).order_by('pk'), to_attr='_trocas_pendentes'))


class SessaoMesaQuerySet(models.QuerySet):
    def com_resumo(self):
        money = models.DecimalField(max_digits=22, decimal_places=2)
        base = ItemPedido.objects.filter(pedido__sessao_id=models.OuterRef('pk')).exclude(
            pedido__status='CANCELADO').order_by().values('pedido__sessao_id').annotate(
            total=models.Sum(models.F('preco_unitario') * models.F('quantidade'), output_field=money)).values('total')
        extras = ItemPedidoAdicional.objects.filter(item_pedido__pedido__sessao_id=models.OuterRef('pk')).exclude(
            item_pedido__pedido__status='CANCELADO').order_by().values('item_pedido__pedido__sessao_id').annotate(
            total=models.Sum(models.F('preco') * models.F('item_pedido__quantidade'), output_field=money)).values('total')
        from django.db.models.functions import Coalesce
        checkout_aberto = Checkout.objects.filter(sessao_id=models.OuterRef('pk'), estado__in=['CONFERIR', 'PENDENTE']).order_by('estado', '-pk')
        return self.annotate(estado_checkout=models.Subquery(checkout_aberto.values('estado')[:1]),
                             valor_total=Coalesce(models.Subquery(base), Decimal('0.00'), output_field=money)
                             + Coalesce(models.Subquery(extras), Decimal('0.00'), output_field=money),
                             pedidos_pendentes=models.Count('pedidos', filter=~models.Q(
                                 pedidos__status__in=['ENTREGUE', 'CANCELADO'])))


class Mesa(models.Model):
    responsavel_uuid = models.UUIDField(null=True, blank=True, editable=False)
    reserva_ate = models.DateTimeField(null=True, blank=True, editable=False)
    objects = MesaQuerySet.as_manager()
    numero = models.IntegerField(unique=True, verbose_name='Número da Mesa', validators=[MinValueValidator(1)])
    # UUID aleatório para garantir a segurança do QR Code (RNF05)
    token_uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    ativa = models.BooleanField(default=True, verbose_name='Mesa Ativa')
    # Imagem do QR Code gerado
    qr_code = models.ImageField(
        upload_to='qrcodes/',
        blank=True,
        null=True,
        verbose_name='QR Code',
    )

    class Meta:
        verbose_name = 'Mesa'
        verbose_name_plural = 'Mesas'
        ordering = ['numero']
        constraints = [models.CheckConstraint(condition=models.Q(numero__gte=1), name='mesa_numero_positivo')]

    def clean(self):
        super().clean()
        if self.pk and not self.ativa and self.sessoes.filter(ativa=True).exists():
            raise ValidationError({'ativa': 'Encerre a sessão antes de desativar a mesa.'})

    def __str__(self):
        return f"Mesa {self.numero}"

    @property
    def sessoes_ativas(self):
        if hasattr(self, '_sessoes_ativas'):
            return self._sessoes_ativas
        return list(self.sessoes.filter(ativa=True))

    @property
    def sessao_ativa(self):
        """Retorna a sessão ativa da mesa, se houver."""
        if hasattr(self, '_sessoes_ativas'):
            return next(iter(self._sessoes_ativas), None)
        return self.sessoes.filter(ativa=True).first()

    @property
    def status_display(self) -> str:
        """Retorna o status visual da mesa."""
        sessoes = self.sessoes_ativas
        if not sessoes:
            from django.utils import timezone
            return 'ocupada' if self.responsavel_uuid and self.reserva_ate and self.reserva_ate > timezone.now() else 'livre'
        if any(sessao.conta_solicitada for sessao in sessoes):
            return 'aguardando_conta'
        return 'ocupada'


# ============================================================
# Sessão da Mesa (RF03, RN04, RN05)
# ============================================================
class SessaoMesa(models.Model):
    objects = SessaoMesaQuerySet.as_manager()
    acesso_uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    versao_conta = models.PositiveIntegerField(default=1, editable=False)
    mesa = models.ForeignKey(
        Mesa,
        on_delete=models.PROTECT,
        related_name='sessoes',
        verbose_name='Mesa',
    )
    aberta_em = models.DateTimeField(auto_now_add=True, verbose_name='Aberta em')
    fechada_em = models.DateTimeField(blank=True, null=True, verbose_name='Fechada em')
    ativa = models.BooleanField(default=True, verbose_name='Sessão Ativa')
    conta_solicitada = models.BooleanField(
        default=False,
        verbose_name='Conta Solicitada',
    )
    conta_solicitada_em = models.DateTimeField(null=True, blank=True, editable=False)
    aberta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sessoes_abertas',
        verbose_name='Aberta por',
    )

    class Meta:
        verbose_name = 'Sessão da Mesa'
        verbose_name_plural = 'Sessões das Mesas'
        ordering = ['-aberta_em']


    def __str__(self):
        status = 'Ativa' if self.ativa else 'Encerrada'
        return f"Sessão Mesa {self.mesa.numero} — {status}"

    def total_consumo(self):
        """Duas agregações evitam N+1 e multiplicação de preços em joins."""
        money = models.DecimalField(max_digits=22, decimal_places=2)
        itens = ItemPedido.objects.filter(pedido__sessao=self).exclude(pedido__status='CANCELADO')
        adicionais = ItemPedidoAdicional.objects.filter(
            item_pedido__pedido__sessao=self,
        ).exclude(item_pedido__pedido__status='CANCELADO')
        base = itens.aggregate(total=models.Sum(
            models.F('preco_unitario') * models.F('quantidade'), output_field=money,
        ))['total'] or Decimal('0.00')
        extras = adicionais.aggregate(total=models.Sum(
            models.F('preco') * models.F('item_pedido__quantidade'), output_field=money,
        ))['total'] or Decimal('0.00')
        return base + extras


# ============================================================
# Cardápio: Categoria, Produto, Adicional
# ============================================================
class ConviteComanda(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sessao = models.ForeignKey(SessaoMesa, on_delete=models.CASCADE, related_name='convites')
    expira_em = models.DateTimeField()


class TrocaResponsavel(models.Model):
    mesa = models.ForeignKey(Mesa, on_delete=models.CASCADE, related_name='trocas_responsavel')
    acesso_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    anterior_uuid = models.UUIDField(null=True, blank=True, editable=False)
    codigo = models.CharField(max_length=8, editable=False)
    expira_em = models.DateTimeField()
    autorizada_em = models.DateTimeField(null=True, blank=True)


class Categoria(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    ordem = models.IntegerField(default=0, verbose_name='Ordem de Exibição')

    class Meta:
        verbose_name = 'Categoria'
        verbose_name_plural = 'Categorias'
        ordering = ['ordem', 'nome']

    def __str__(self):
        return self.nome


class Produto(models.Model):
    grupos_opcoes = models.JSONField(default=list, blank=True, validators=[validar_grupos_opcoes],
                                    verbose_name='Escolhas do produto')
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name='produtos',
    )
    nome = models.CharField(max_length=150)
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    preco = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Preço (R$)', validators=[MinValueValidator(Decimal('0.00'))],
    )
    foto = models.ImageField(
        upload_to='produtos/',
        validators=[validar_tamanho_foto],
        blank=True,
        null=True,
        verbose_name='Foto',
    )
    disponivel = models.BooleanField(
        default=True,
        verbose_name='Disponível no Cardápio',
    )  # RF07, RF15

    class Meta:
        verbose_name = 'Produto'
        verbose_name_plural = 'Produtos'
        ordering = ['categoria__ordem', 'nome']
        constraints = [models.CheckConstraint(condition=models.Q(preco__gte=0), name='produto_preco_valido')]

    def __str__(self):
        return f"{self.nome} — R$ {self.preco}"

    @property
    def opcoes_versao(self) -> str:
        return versao_opcoes(self.grupos_opcoes)


class Adicional(models.Model):
    produto = models.ForeignKey(
        Produto,
        on_delete=models.CASCADE,
        related_name='adicionais',
    )
    nome = models.CharField(max_length=100)
    preco = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Preço (R$)', validators=[MinValueValidator(Decimal('0.00'))],
    )

    class Meta:
        verbose_name = 'Adicional'
        verbose_name_plural = 'Adicionais'
        constraints = [models.CheckConstraint(condition=models.Q(preco__gte=0), name='adicional_preco_valido')]

    def __str__(self):
        return f"{self.nome} (+R$ {self.preco})"


# ============================================================
# Pedido e Itens (RN01–RN08)
# ============================================================
class PedidoQuerySet(models.QuerySet):
    def com_etapa(self):
        evento = HistoricoStatusPedido.objects.filter(
            pedido_id=models.OuterRef('pk'), status_novo=models.OuterRef('status'),
        ).order_by('-alterado_em', '-pk')
        return self.annotate(status_desde=models.Subquery(evento.values('alterado_em')[:1]),
                             operador_etapa=models.Subquery(evento.values('alterado_por_id')[:1]),
                             nome_operador=models.Subquery(evento.values('alterado_por__username')[:1]))

    def para_exibicao(self):
        return self.select_related('sessao__mesa').prefetch_related(models.Prefetch(
            'itens', queryset=ItemPedido.objects.select_related('produto').prefetch_related(
                models.Prefetch('itens_adicionais', queryset=ItemPedidoAdicional.objects.select_related('adicional')),
            ),
        ))


class Pedido(models.Model):
    objects = PedidoQuerySet.as_manager()
    STATUS_CHOICES = [
        ('RECEBIDO', 'Recebido'),
        ('EM_PREPARACAO', 'Em Preparação'),
        ('PRONTO', 'Pronto'),
        ('A_CAMINHO', 'A Caminho'),
        ('ENTREGUE', 'Entregue'),
        ('CANCELADO', 'Cancelado'),
    ]

    # Sequência válida de transições (RN01)
    TRANSICOES_VALIDAS = {
        'RECEBIDO': ['EM_PREPARACAO', 'CANCELADO'],
        'EM_PREPARACAO': ['PRONTO'],
        'PRONTO': ['A_CAMINHO'],
        'A_CAMINHO': ['ENTREGUE'],
        'ENTREGUE': [],
        'CANCELADO': [],
    }

    chave_envio = models.UUIDField(null=True, blank=True, editable=False)
    envio_hash = models.CharField(max_length=64, default='', editable=False)

    sessao = models.ForeignKey(
        SessaoMesa,
        on_delete=models.PROTECT,
        related_name='pedidos',
        verbose_name='Sessão',
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='RECEBIDO',
    )
    observacao = models.TextField(
        blank=True,
        default='',
        verbose_name='Observação Geral',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Criado em')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Atualizado em')

    class Meta:
        verbose_name = 'Pedido'
        verbose_name_plural = 'Pedidos'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['sessao', 'chave_envio'], name='pedido_envio_unico')]

    def __str__(self):
        return (
            f"Pedido #{self.id} — Mesa {self.sessao.mesa.numero} "
            f"({self.get_status_display()})"
        )

    @property
    def valor_total(self):
        """Soma de todos os itens do pedido."""
        return sum((item.subtotal for item in self.itens.all()), Decimal('0.00'))

    def pode_transitar_para(self, novo_status):
        """Verifica se a transição de status é permitida (RN01)."""
        return novo_status in self.TRANSICOES_VALIDAS.get(self.status, [])

    def pode_cancelar(self):
        """Pedido só pode ser cancelado antes de entrar em preparação (RN02)."""
        return self.status == 'RECEBIDO'


class ItemPedido(models.Model):
    opcoes = models.JSONField(default=list, blank=True, editable=False)
    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.CASCADE,
        related_name='itens',
    )
    produto = models.ForeignKey(
        Produto,
        on_delete=models.PROTECT,
        related_name='itens_pedido',
    )
    quantidade = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    # Preço gravado no momento do pedido (RNF08)
    preco_unitario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Preço Unitário (gravado)', validators=[MinValueValidator(Decimal('0.00'))],
    )
    observacao = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='Observação do Item',
    )

    class Meta:
        verbose_name = 'Item do Pedido'
        verbose_name_plural = 'Itens do Pedido'
        constraints = [
            models.CheckConstraint(condition=models.Q(quantidade__gte=1), name='item_quantidade_positiva'),
            models.CheckConstraint(condition=models.Q(preco_unitario__gte=0), name='item_preco_valido'),
        ]

    def __str__(self):
        return f"{self.quantidade}x {self.produto.nome} (Pedido #{self.pedido_id})"

    @property
    def total_adicionais(self):
        """Soma dos preços dos adicionais gravados neste item."""
        return sum(
            ia.preco for ia in self.itens_adicionais.all()
        )

    @property
    def subtotal(self):
        """(preço do produto + adicionais) × quantidade (RN06)."""
        return (self.preco_unitario + self.total_adicionais) * self.quantidade


class ItemPedidoAdicional(models.Model):
    """
    Tabela intermediária para gravar o preço do adicional no momento
    do pedido, garantindo integridade de valores (RNF08).
    """
    item_pedido = models.ForeignKey(
        ItemPedido,
        on_delete=models.CASCADE,
        related_name='itens_adicionais',
    )
    adicional = models.ForeignKey(
        Adicional,
        on_delete=models.PROTECT,
        related_name='itens_pedido',
    )
    preco = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Preço do Adicional (gravado)', validators=[MinValueValidator(Decimal('0.00'))],
    )

    class Meta:
        verbose_name = 'Adicional do Item'
        verbose_name_plural = 'Adicionais dos Itens'
        constraints = [models.CheckConstraint(condition=models.Q(preco__gte=0), name='item_adicional_preco_valido')]

    def __str__(self):
        return f"{self.adicional.nome} — R$ {self.preco}"


# ============================================================
# Histórico de Status (RN03)
# ============================================================
class HistoricoStatusPedido(models.Model):
    motivo = models.CharField(max_length=500, blank=True, default='')
    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.CASCADE,
        related_name='historico_status',
    )
    status_anterior = models.CharField(max_length=20, blank=True, default='')
    status_novo = models.CharField(max_length=20)
    alterado_em = models.DateTimeField(auto_now_add=True)
    alterado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='Alterado por',
    )

    class Meta:
        verbose_name = 'Histórico de Status'
        verbose_name_plural = 'Históricos de Status'
        ordering = ['alterado_em']

    def __str__(self):
        return (
            f"Pedido #{self.pedido_id}: "
            f"{self.status_anterior or '—'} → {self.status_novo} "
            f"em {self.alterado_em:%d/%m/%Y %H:%M}"
        )


# ============================================================
# Conta e recebimentos (RF19–RF22, RN09–RN10)
# ============================================================
class Conta(models.Model):
    ORIGENS = [('SIMULADO', 'Simulação'), ('EXTERNO', 'Recebido pela equipe'),
               ('MP_TESTE', 'Mercado Pago · teste'), ('MP', 'Mercado Pago')]
    origem = models.CharField(max_length=12, choices=ORIGENS, default='SIMULADO')
    MEIO_PAGAMENTO_CHOICES = [
        ('PIX', 'Pix'),
        ('CARTAO', 'Cartão'),
        ('DINHEIRO', 'Dinheiro no Caixa'),
    ]

    sessao = models.OneToOneField(
        SessaoMesa,
        on_delete=models.PROTECT,
        related_name='conta',
        verbose_name='Sessão',
    )
    valor_total = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='Valor Total (R$)', validators=[MinValueValidator(Decimal('0.00'))],
    )
    meio_pagamento = models.CharField(
        max_length=10,
        choices=MEIO_PAGAMENTO_CHOICES,
        blank=True,
        default='',
        verbose_name='Meio de Pagamento',
    )
    pago = models.BooleanField(default=False, verbose_name='Pago')
    pago_em = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Pago em',
    )
    criado_em = models.DateTimeField(auto_now_add=True, verbose_name='Criado em')

    class Meta:
        verbose_name = 'Conta'
        verbose_name_plural = 'Contas'
        ordering = ['-criado_em']
        constraints = [models.CheckConstraint(condition=models.Q(valor_total__gte=0), name='conta_total_valido')]

    def __str__(self):
        status = 'Pago' if self.pago else 'Em aberto'
        return f"Conta Mesa {self.sessao.mesa.numero} — R$ {self.valor_total} ({status})"

    def calcular_total(self):
        """Calcula o valor total somando todos os pedidos da sessão."""
        total = self.sessao.total_consumo()
        self.valor_total = total
        return total


class Checkout(models.Model):
    referencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sessao = models.ForeignKey(SessaoMesa, related_name='checkouts', on_delete=models.PROTECT)
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    versao = models.PositiveIntegerField()
    versao_conferida = models.PositiveIntegerField()
    recebedor = models.CharField(max_length=64)
    producao = models.BooleanField()
    estado = models.CharField(max_length=20, default='PENDENTE')
    preferencia = models.CharField(max_length=160, blank=True)
    url = models.URLField(max_length=1000, blank=True)
    expira_em = models.DateTimeField()
    criado_em = models.DateTimeField(auto_now_add=True)
    pagamento_aprovado = models.CharField(max_length=64, blank=True)
    motivo = models.CharField(max_length=180, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['sessao'],
            condition=models.Q(estado='PENDENTE'), name='checkout_em_aberto_unico')]


class TransacaoGateway(models.Model):
    checkout = models.ForeignKey(Checkout, related_name='transacoes', on_delete=models.PROTECT)
    pagamento_id = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=40)
    atualizado_em = models.DateTimeField(auto_now=True)


class InscricaoPush(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    sessao_login = models.CharField(max_length=40)
    endpoint = models.URLField(max_length=2048, unique=True)
    chaves = models.JSONField()


class AvisoEquipe(models.Model):
    grupo = models.CharField(max_length=12, db_index=True)
    chave = models.CharField(max_length=100, db_index=True)
    mensagem = models.CharField(max_length=200)
    caminho = models.CharField(max_length=180)
    pendente = models.BooleanField(default=True)
    autor_id_evento = models.PositiveBigIntegerField(null=True)
    destinatario_id = models.PositiveBigIntegerField(null=True)
    expira_em = models.DateTimeField(null=True)
    criado_em = models.DateTimeField(auto_now_add=True)


class EnvioPush(models.Model):
    aviso = models.ForeignKey(AvisoEquipe, on_delete=models.CASCADE)
    inscricao = models.ForeignKey(InscricaoPush, on_delete=models.CASCADE)
    tentativas = models.PositiveIntegerField(default=0)
    proximo_em = models.DateTimeField(default=timezone.now, db_index=True)
