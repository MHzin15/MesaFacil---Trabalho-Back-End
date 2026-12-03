from .models import Categoria
from .serializers import CategoriaComProdutosSerializer


def cardapio_publico():
    categorias = Categoria.objects.prefetch_related('produtos__adicionais')
    return CategoriaComProdutosSerializer(categorias, many=True).data
