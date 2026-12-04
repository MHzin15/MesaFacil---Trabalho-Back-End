"""Cadastro privativo da identidade e distribuição da imagem pública da casa."""
from hashlib import sha256
from io import BytesIO

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods, require_safe
from PIL import Image, ImageOps

from restaurante.models import IdentidadeRestaurante
from restaurante.pages import equipe
from restaurante.validators import validar_tamanho_foto
from .forms import EstiloForm
from .views import page, registrar


class IdentidadeForm(EstiloForm, forms.ModelForm):
    logo = forms.FileField(
        required=False, label='Logotipo', validators=[validar_tamanho_foto],
        widget=forms.FileInput(attrs={'accept': 'image/png,image/jpeg,image/webp'}),
        help_text='PNG, JPEG ou WebP de até 5 MB e 4 megapixels.',
    )
    remover_logo = forms.BooleanField(required=False, label='Remover logotipo')

    class Meta:
        model = IdentidadeRestaurante
        fields = ('nome', 'cor', 'logo', 'remover_logo')
        widgets = {'cor': forms.TextInput(attrs={'type': 'color'})}

    def clean_logo(self):
        arquivo = self.cleaned_data['logo']
        if not arquivo:
            return None
        try:
            with Image.open(arquivo, formats=('PNG', 'JPEG', 'WEBP')) as imagem:
                if imagem.width * imagem.height > 4_000_000:
                    raise forms.ValidationError('Escolha uma imagem de até 4 megapixels.')
                # Só os pixels serão publicados, sem anexos, metadados ou conteúdo ativo.
                imagem = ImageOps.exif_transpose(imagem).convert('RGBA')
                imagem.thumbnail((384, 384), Image.Resampling.LANCZOS)
                imagem.info.clear()
                png = BytesIO()
                imagem.save(png, format='PNG')
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise forms.ValidationError('Escolha uma imagem PNG, JPEG ou WebP válida.') from None
        return png.getvalue()

    def clean(self):
        data = super().clean()
        if data.get('logo') and data.get('remover_logo'):
            self.add_error('logo', 'Escolha entre substituir ou remover o logo.')
        return data


def dados_publicos(casa):
    return {'nome': casa.nome, 'cor': casa.cor, 'logo_url': casa.logo_url}


def salvar_identidade(usuario, dados):
    alteracoes = {'nome': dados['nome'], 'cor': dados['cor'].lower()}
    if dados['logo']:
        alteracoes.update(logo_png=dados['logo'], logo_versao=sha256(dados['logo']).hexdigest())
    elif dados['remover_logo']:
        alteracoes.update(logo_png=None, logo_versao='')
    with transaction.atomic():
        casa, criada = IdentidadeRestaurante.objects.update_or_create(pk=1, defaults=alteracoes)
        registrar(usuario, casa, 'Identidade do restaurante atualizada.', created=criada)
    return casa


@equipe('ADMIN')
@require_http_methods(['GET', 'POST'])
def identidade(request):
    if request.method == 'GET':
        return JsonResponse(dados_publicos(IdentidadeRestaurante.atual()))
    form = IdentidadeForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({'erros': form.errors.get_json_data()}, status=400)
    casa = salvar_identidade(request.user, form.cleaned_data)
    return JsonResponse(dados_publicos(casa))


@equipe('ADMIN')
@require_http_methods(['GET', 'POST'])
def editar(request):
    casa = IdentidadeRestaurante.atual()
    if request.method == 'POST':
        form = IdentidadeForm(request.POST, request.FILES)
        if form.is_valid():
            salvar_identidade(request.user, form.cleaned_data)
            messages.success(request, 'Identidade aplicada ao cardápio e aos cartões de mesa.')
            return redirect('gestao:identidade-editar')
    else:
        form = IdentidadeForm(instance=casa)
    return page(request, 'identidade', 'identidade', 'Identidade da casa',
                'Aparece no cabeçalho da Gestão, no cardápio e nos cartões das mesas.',
                form=form, casa=casa)


@require_safe
def logo(request):
    casa = get_object_or_404(IdentidadeRestaurante.objects.only('logo_png', 'logo_versao'), pk=1)
    if not casa.logo_png:
        raise Http404('Restaurante sem logo.')
    resposta = HttpResponse(bytes(casa.logo_png), content_type='image/png')
    resposta['X-Content-Type-Options'] = 'nosniff'
    resposta['Content-Security-Policy'] = "default-src 'none'; sandbox"
    resposta['ETag'] = f'"{casa.logo_versao}"'
    return resposta
