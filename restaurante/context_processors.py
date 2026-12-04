from django.utils.functional import SimpleLazyObject

from .models import IdentidadeRestaurante


def identidade_da_casa(request):
    return {'casa': SimpleLazyObject(IdentidadeRestaurante.atual)}
