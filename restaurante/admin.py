from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.urls import reverse
from django.utils.html import format_html
from rest_framework.exceptions import APIException
from . import services
from .gestao.forms import ProdutoForm
from django.contrib import admin
from .models import (
    Perfil, Mesa, SessaoMesa, Categoria, Produto, Adicional,
    Pedido, ItemPedido, ItemPedidoAdicional, HistoricoStatusPedido, Conta,
)


# ============================================================
# Perfil
# ============================================================
class AcessoTecnico:
    """Manutenção de credenciais/perfis fica com o responsável técnico.

    Gestores usam o portal com confirmação de senha e proteção de autoacesso.
    """
    def has_module_permission(self, request):
        return request.user.is_superuser and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.is_superuser and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_change_permission(request, obj)


@admin.register(Perfil)
class PerfilAdmin(AcessoTecnico, admin.ModelAdmin):
    list_display = ('user', 'role')
    list_filter = ('role',)
    search_fields = ('user__username', 'user__first_name', 'user__last_name')

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(user__is_superuser=False)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'user' and not request.user.is_superuser:
            kwargs['queryset'] = get_user_model().objects.filter(is_superuser=False)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        # Trocar o usuário de um perfil deixaria permissões derivadas no usuário antigo.
        return ('user',) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


# ============================================================
# Mesa
# ============================================================
@admin.register(Mesa)
class MesaAdmin(admin.ModelAdmin):
    list_display = ('numero', 'token_uuid', 'ativa', 'status_display', 'abrir_cardapio', 'baixar_qr')
    list_filter = ('ativa',)
    readonly_fields = ('token_uuid', 'abrir_cardapio', 'baixar_qr')
    exclude = ('qr_code',)
    actions = ['abrir_mesas']

    def get_queryset(self, request):
        return super().get_queryset(request).com_sessao_ativa()

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        # O changeform POST do Django Admin já executa dentro de transaction.atomic.
        if obj and request.method == 'POST':
            return Mesa.objects.select_for_update().get(pk=obj.pk)
        return obj

    @admin.display(description='QR Code')
    def baixar_qr(self, obj):
        if obj.pk:
            return format_html('<a class="button" href="{}">Baixar QR Code</a>', reverse('qr-download', args=[obj.pk]))
        return 'Salve a mesa primeiro.'

    @admin.display(description='Cardápio da mesa')
    def abrir_cardapio(self, obj):
        if obj.pk:
            return format_html('<a href="{}" target="_blank" rel="noopener">Abrir cardápio</a>', reverse('cliente', args=[obj.token_uuid]))
        return 'Salve a mesa primeiro.'

    @admin.action(description='Abrir sessão das mesas selecionadas')
    def abrir_mesas(self, request, queryset):
        for mesa in queryset:
            try:
                services.abrir(mesa.pk, request.user)
                self.message_user(request, f'Sessão aberta: {mesa}.')
            except APIException as exc:
                self.message_user(request, str(exc.detail), level='ERROR')


# ============================================================
# Sessão da Mesa
# ============================================================
@admin.register(SessaoMesa)
class SessaoMesaAdmin(admin.ModelAdmin):
    list_display = ('mesa', 'ativa', 'conta_solicitada', 'aberta_em', 'fechada_em', 'aberta_por')
    list_filter = ('ativa', 'conta_solicitada')
    search_fields = ('mesa__numero',)
    readonly_fields = ('acesso_uuid', 'versao_conta', 'mesa', 'ativa', 'conta_solicitada', 'aberta_em', 'fechada_em', 'aberta_por')
    actions = ['fechar_sessoes']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description='Encerrar sessões sem cobrança e sem pendências')
    def fechar_sessoes(self, request, queryset):
        for sessao in queryset:
            try:
                services.fechar(sessao.pk, request.user)
                self.message_user(request, f'Sessão {sessao.pk} encerrada.')
            except APIException as exc:
                self.message_user(request, str(exc.detail), level='ERROR')


# ============================================================
# Cardápio
# ============================================================
@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'ordem')
    ordering = ('ordem', 'nome')


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    form = ProdutoForm
    list_display = ('nome', 'categoria', 'preco', 'disponivel')
    list_filter = ('categoria', 'disponivel')
    search_fields = ('nome', 'descricao')

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj and request.method == 'POST':
            obj = Produto.objects.select_for_update().get(pk=obj.pk)
        return obj


@admin.register(Adicional)
class AdicionalAdmin(admin.ModelAdmin):
    list_display = ('nome', 'produto', 'preco')
    list_filter = ('produto__categoria',)
    search_fields = ('nome',)


# ============================================================
# Pedido
# ============================================================
class ItemPedidoAdicionalInline(admin.TabularInline):
    model = ItemPedidoAdicional
    extra = 0
    readonly_fields = ('adicional', 'preco')


class ItemPedidoInline(admin.TabularInline):
    model = ItemPedido
    extra = 0
    readonly_fields = ('produto', 'quantidade', 'preco_unitario', 'observacao')
    can_delete = False
    show_change_link = True


class HistoricoStatusInline(admin.TabularInline):
    model = HistoricoStatusPedido
    extra = 0
    readonly_fields = ('motivo', 'status_anterior', 'status_novo', 'alterado_em', 'alterado_por')
    can_delete = False


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ('id', 'mesa_numero', 'status', 'created_at', 'valor_total')
    list_filter = ('status', 'created_at')
    search_fields = ('id', 'sessao__mesa__numero', 'observacao')
    inlines = [ItemPedidoInline, HistoricoStatusInline]
    readonly_fields = ('sessao', 'status', 'observacao', 'created_at', 'updated_at')

    def get_queryset(self, request):
        return super().get_queryset(request).para_exibicao()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Mesa')
    def mesa_numero(self, obj):
        return f"Mesa {obj.sessao.mesa.numero}"


# ============================================================
# Conta
# ============================================================
@admin.register(Conta)
class ContaAdmin(admin.ModelAdmin):
    list_display = ('sessao', 'valor_total', 'meio_pagamento', 'pago', 'pago_em')
    list_filter = ('pago', 'meio_pagamento', 'pago_em')
    date_hierarchy = 'pago_em'
    readonly_fields = ('sessao', 'valor_total', 'origem', 'meio_pagamento', 'pago', 'pago_em', 'criado_em')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PerfilInline(admin.StackedInline):
    model = Perfil
    extra = 1
    max_num = 1
    can_delete = False
    verbose_name_plural = 'Perfil de acesso na equipe'


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class EquipeUserAdmin(AcessoTecnico, UserAdmin):
    inlines = [PerfilInline]
    list_display = (*UserAdmin.list_display, 'perfil_equipe')
    list_filter = ('perfil__role', *UserAdmin.list_filter)

    @admin.display(description='Perfil da equipe', ordering='perfil__role')
    def perfil_equipe(self, obj):
        perfil = getattr(obj, 'perfil', None)
        return perfil.get_role_display() if perfil else 'Sem perfil'

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related('perfil')
        return qs if request.user.is_superuser else qs.filter(is_superuser=False)

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser:
            return super().get_fieldsets(request, obj)
        if obj is None:
            return self.add_fieldsets
        return ((None, {'fields': ('username', 'password', 'first_name', 'last_name', 'email', 'is_active')}),)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)
