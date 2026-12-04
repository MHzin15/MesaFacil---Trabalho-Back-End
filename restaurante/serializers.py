from rest_framework import serializers
from django.templatetags.static import static
from .models import (
    Perfil, Mesa, SessaoMesa, Categoria, Produto, Adicional,
    Pedido, ItemPedido, ItemPedidoAdicional, HistoricoStatusPedido, Conta,
)


# ============================================================
# Perfil
# ============================================================
class PerfilSerializer(serializers.ModelSerializer):
    username = serializers.ReadOnlyField(source='user.username')
    nome_completo = serializers.CharField(source='user.get_full_name', read_only=True)

    class Meta:
        model = Perfil
        fields = ['id', 'username', 'nome_completo', 'role']


# ============================================================
# Cardápio
# ============================================================
class AdicionalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Adicional
        fields = ['id', 'nome', 'preco', 'produto']


FOTOS_EXEMPLO = {
    'Bruschetta de Tomate': 'bruschetta', 'Bolinho de Bacalhau (6 un.)': 'bacalhau',
    'Hambúrguer Clássico': 'classico', 'Hambúrguer Duplo': 'duplo', 'Hambúrguer Vegano': 'vegano',
    'Filé à Parmegiana': 'parmegiana', 'Salmão Grelhado': 'salmao', 'Batata Frita': 'batata',
    'Onion Rings (8 un.)': 'onion', 'Refrigerante Lata': 'refrigerante', 'Suco Natural': 'suco',
    'Água Mineral': 'agua', 'Chopp Artesanal': 'chopp', 'Petit Gâteau': 'gateau', 'Pudim de Leite': 'pudim',
}


class ProdutoSerializer(serializers.ModelSerializer):
    opcoes_versao = serializers.ReadOnlyField()
    adicionais = AdicionalSerializer(many=True, read_only=True)
    categoria_nome = serializers.ReadOnlyField(source='categoria.nome')

    def to_representation(self, instance):
        data = super().to_representation(instance)
        nome = FOTOS_EXEMPLO.get(instance.nome)
        if nome and (not instance.foto or instance.foto.name.startswith('produtos/demo-')):
            data['foto'] = static(f'fotos-exemplo/{nome}.jpg')
        return data

    class Meta:
        model = Produto
        fields = [
            'id', 'nome', 'descricao', 'preco', 'foto',
            'disponivel', 'categoria', 'categoria_nome', 'adicionais', 'grupos_opcoes', 'opcoes_versao',
        ]


class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ['id', 'nome', 'ordem']


class CategoriaComProdutosSerializer(serializers.ModelSerializer):
    """Serializer para exibir o cardápio completo agrupado por categoria."""
    produtos = ProdutoSerializer(many=True, read_only=True)

    class Meta:
        model = Categoria
        fields = ['id', 'nome', 'ordem', 'produtos']


# ============================================================
# Mesa
# ============================================================
class MesaSerializer(serializers.ModelSerializer):
    transferencias_pendentes = serializers.SerializerMethodField()

    def get_transferencias_pendentes(self, obj) -> list[dict]:
        from django.utils import timezone
        trocas = getattr(obj, '_trocas_pendentes', None)
        if trocas is None:
            trocas = obj.trocas_responsavel.filter(autorizada_em__isnull=True, expira_em__gt=timezone.now())
        return [{'id': t.pk, 'codigo': t.codigo} for t in trocas]
    comandas_abertas = serializers.SerializerMethodField()

    def get_comandas_abertas(self, obj) -> list[dict]:
        return [{'id': s.pk, 'conta_solicitada': s.conta_solicitada} for s in obj.sessoes_ativas]

    def validate(self, attrs):
        if self.instance and attrs.get('ativa') is False and self.instance.sessoes.filter(ativa=True).exists():
            raise serializers.ValidationError('Encerre a sessão antes de desativar a mesa.')
        return attrs

    status = serializers.ReadOnlyField(source='status_display')
    sessao_ativa_id = serializers.SerializerMethodField()
    qr_code = serializers.SerializerMethodField()

    def get_qr_code(self, obj) -> str:
        from django.urls import reverse
        return reverse('qr-download', args=[obj.pk])

    class Meta:
        model = Mesa
        fields = ['id', 'numero', 'token_uuid', 'ativa', 'qr_code', 'status', 'sessao_ativa_id', 'comandas_abertas', 'transferencias_pendentes']
        read_only_fields = ['token_uuid', 'qr_code']

    def get_sessao_ativa_id(self, obj) -> int | None:
        sessao = obj.sessao_ativa
        return sessao.id if sessao else None


class MesaMapaSerializer(MesaSerializer):
    pode_excluir = serializers.SerializerMethodField()

    def get_pode_excluir(self, obj) -> bool:
        return getattr(obj, 'sem_historico', False) and obj.status_display == 'livre'

    class Meta(MesaSerializer.Meta):
        fields = [*MesaSerializer.Meta.fields, 'pode_excluir']


class MesaClienteSerializer(serializers.ModelSerializer):
    """Serializer para o cliente — não expõe dados sensíveis."""
    status = serializers.ReadOnlyField(source='status_display')

    class Meta:
        model = Mesa
        fields = ['id', 'numero', 'status']


# ============================================================
# Sessão da Mesa
# ============================================================
class SessaoMesaSerializer(serializers.ModelSerializer):
    mesa_numero = serializers.ReadOnlyField(source='mesa.numero')

    class Meta:
        model = SessaoMesa
        fields = [
            'id', 'mesa', 'mesa_numero', 'ativa',
            'conta_solicitada', 'aberta_em', 'fechada_em', 'aberta_por',
            'versao_conta', 'conta_solicitada_em',
        ]
        read_only_fields = ['aberta_em', 'fechada_em', 'aberta_por', 'versao_conta']


class SessaoMesaResumoSerializer(SessaoMesaSerializer):
    estado_checkout = serializers.CharField(read_only=True, allow_null=True)
    valor_total = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True)
    pedidos_pendentes = serializers.IntegerField(read_only=True)

    class Meta(SessaoMesaSerializer.Meta):
        fields = SessaoMesaSerializer.Meta.fields + ['valor_total', 'pedidos_pendentes', 'estado_checkout']


# ============================================================
# Pedido — Itens e Adicionais
# ============================================================
class ItemPedidoAdicionalSerializer(serializers.ModelSerializer):
    nome = serializers.ReadOnlyField(source='adicional.nome')

    class Meta:
        model = ItemPedidoAdicional
        fields = ['id', 'adicional', 'nome', 'preco']
        read_only_fields = ['preco']


class ItemPedidoSerializer(serializers.ModelSerializer):
    produto_nome = serializers.ReadOnlyField(source='produto.nome')
    itens_adicionais = ItemPedidoAdicionalSerializer(many=True, read_only=True)
    subtotal = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = ItemPedido
        fields = [
            'id', 'produto', 'produto_nome', 'quantidade',
            'preco_unitario', 'observacao', 'itens_adicionais', 'subtotal', 'opcoes',
        ]
        read_only_fields = ['preco_unitario']


class EscolhaProdutoSerializer(serializers.Serializer):
    grupo_id = serializers.UUIDField()
    opcao_id = serializers.UUIDField()


class ItemPedidoCriarSerializer(serializers.Serializer):
    """Serializer para criar item dentro de um pedido (nested)."""
    produto_id = serializers.IntegerField()
    opcoes = EscolhaProdutoSerializer(many=True, required=False, max_length=6)
    opcoes_versao = serializers.CharField(required=False, min_length=64, max_length=64)
    quantidade = serializers.IntegerField(min_value=1, max_value=99, default=1)
    observacao = serializers.CharField(
        required=False, default='', allow_blank=True, max_length=255,
    )
    adicionais_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
    )

    def validate_adicionais_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError('Não repita o mesmo adicional no item.')
        return value


class PedidoCriarSerializer(serializers.Serializer):
    """
    Serializer para criar um pedido completo com itens e adicionais.
    Recebe o token_uuid da mesa e uma lista de itens.
    """
    mesa_uuid = serializers.UUIDField()
    atendimento_id = serializers.UUIDField(required=False, help_text='Identidade privada e imutável da tentativa, obtida no contexto da mesa. Obrigatória para o primeiro pedido.')
    sessao_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    observacao = serializers.CharField(required=False, default='', allow_blank=True)
    itens = ItemPedidoCriarSerializer(many=True, min_length=1, max_length=100)
    chave_envio = serializers.UUIDField(required=False)
    total_esperado = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)


class PedidoSerializer(serializers.ModelSerializer):
    itens = ItemPedidoSerializer(many=True, read_only=True)
    mesa_numero = serializers.ReadOnlyField(source='sessao.mesa.numero')
    valor_total = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Pedido
        fields = [
            'id', 'sessao', 'mesa_numero', 'status',
            'observacao', 'created_at', 'updated_at',
            'itens', 'valor_total', 'chave_envio',
        ]
        read_only_fields = ['sessao', 'created_at', 'updated_at']


class PedidoStatusSerializer(serializers.Serializer):
    """Serializer para alterar o status de um pedido."""
    status = serializers.ChoiceField(choices=Pedido.STATUS_CHOICES)


class ProdutoDisponibilidadeSerializer(serializers.Serializer):
    disponivel = serializers.BooleanField()

    def validate_disponivel(self, value):
        if not isinstance(self.initial_data['disponivel'], bool):
            raise serializers.ValidationError('Informe um booleano JSON (true/false).')
        return value


class PedidoEquipeSerializer(PedidoSerializer):
    status_desde = serializers.DateTimeField(read_only=True, allow_null=True)
    operador_etapa = serializers.IntegerField(read_only=True, allow_null=True)
    nome_operador = serializers.CharField(read_only=True, allow_null=True)

    class Meta(PedidoSerializer.Meta):
        fields = PedidoSerializer.Meta.fields + ['status_desde', 'operador_etapa', 'nome_operador']


class PedidoCozinhaSerializer(PedidoEquipeSerializer):
    """Dados do cartão e ações de preparo para atualização por polling."""
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    proximo_status = serializers.SerializerMethodField()

    class Meta(PedidoEquipeSerializer.Meta):
        fields = PedidoEquipeSerializer.Meta.fields + ['status_display', 'proximo_status']

    def get_proximo_status(self, obj) -> str | None:
        return {'RECEBIDO': 'EM_PREPARACAO', 'EM_PREPARACAO': 'PRONTO'}.get(obj.status)


# ============================================================
# Histórico de Status
# ============================================================
class HistoricoStatusPedidoSerializer(serializers.ModelSerializer):
    alterado_por_nome = serializers.SerializerMethodField()

    class Meta:
        model = HistoricoStatusPedido
        fields = [
            'id', 'pedido', 'status_anterior', 'status_novo',
            'alterado_em', 'alterado_por', 'alterado_por_nome',
            'motivo',
        ]

    def get_alterado_por_nome(self, obj) -> str:
        if obj.alterado_por:
            return obj.alterado_por.get_full_name() or obj.alterado_por.username
        return 'Cliente'


# ============================================================
# Conta / Pagamento
# ============================================================
class ContaSerializer(serializers.ModelSerializer):
    mesa_numero = serializers.ReadOnlyField(source='sessao.mesa.numero')

    class Meta:
        model = Conta
        fields = [
            'id', 'sessao', 'mesa_numero', 'valor_total',
            'meio_pagamento', 'origem', 'pago', 'pago_em', 'criado_em',
        ]
        read_only_fields = ['sessao', 'valor_total', 'pago', 'pago_em', 'criado_em']


class PagamentoSerializer(serializers.Serializer):
    """Conferência de recebimento presencial pelo caixa."""
    meio_pagamento = serializers.ChoiceField(choices=Conta.MEIO_PAGAMENTO_CHOICES)
    total_esperado = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    versao_conta = serializers.IntegerField(min_value=1)


class FiltroDatasSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Pedido.STATUS_CHOICES, required=False)
    data_inicio = serializers.DateField(required=False)
    data_fim = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs.get('data_inicio') and attrs.get('data_fim') and attrs['data_inicio'] > attrs['data_fim']:
            raise serializers.ValidationError('A data inicial deve ser anterior ou igual à final.')
        return attrs
