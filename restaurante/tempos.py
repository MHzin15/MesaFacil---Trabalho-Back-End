from itertools import groupby
from statistics import median
from .models import HistoricoStatusPedido

ETAPAS = [
    ('Fila da cozinha', 'RECEBIDO', 'EM_PREPARACAO'),
    ('Preparo', 'EM_PREPARACAO', 'PRONTO'),
    ('Espera pela retirada', 'PRONTO', 'A_CAMINHO'),
    ('Entrega à mesa', 'A_CAMINHO', 'ENTREGUE'),
    ('Recebimento até entrega', 'RECEBIDO', 'ENTREGUE'),
]


def duracoes(horarios):
    valores = []
    for nome, inicio, fim in ETAPAS:
        a, b = horarios.get(inicio), horarios.get(fim)
        valores.append((nome, (b - a).total_seconds() if a and b and b >= a else None))
    return valores


def formatar(segundos):
    if segundos is None:
        return 'Sem registro'
    minutos, resto = divmod(int(segundos), 60)
    return f'{minutos} min {resto:02d} s'


def tempos_pedido(historico):
    return [(nome, formatar(s)) for nome, s in duracoes({h.status_novo: h.alterado_em for h in historico})]


def resumo_tempos(periodo):
    eventos = HistoricoStatusPedido.objects.filter(pedido__created_at__range=periodo).exclude(
        pedido__status='CANCELADO').order_by('pedido_id', 'pk').values_list('pedido_id', 'status_novo', 'alterado_em')
    amostras = {nome: [] for nome, _, _ in ETAPAS}
    for _, grupo in groupby(eventos.iterator(), key=lambda e: e[0]):
        for nome, segundos in duracoes({estado: hora for _, estado, hora in grupo}):
            if segundos is not None:
                amostras[nome].append(segundos)
    return [(nome, formatar(median(v) if v else None), len(v)) for nome, v in amostras.items()]
