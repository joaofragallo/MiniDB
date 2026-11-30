"""Agregacao por ordenacao para COUNT, SUM e GROUP BY."""

from itertools import groupby


def _calcula_grupo(chave, registros, projecoes):
    quantidade = 0
    somas = [0] * len(projecoes)
    for registro in registros:
        quantidade += 1
        for indice, (operacao, posicao) in enumerate(projecoes):
            if operacao == "SUM":
                somas[indice] += registro[posicao]

    resultado = []
    for indice, (operacao, posicao) in enumerate(projecoes):
        if operacao == "GRUPO":
            resultado.append(chave[posicao])
        elif operacao == "COUNT":
            resultado.append(quantidade)
        else:
            resultado.append(somas[indice])
    return tuple(resultado)


def agrega(registros, indices_grupo, projecoes, ordenador):
    """Produz uma linha por grupo sem guardar um dicionario de grupos.

    As linhas sao ordenadas externamente pelas colunas do ``GROUP BY`` e
    consumidas grupo a grupo. Sem colunas de grupo, toda a entrada forma um
    unico grupo, inclusive quando esta vazia.
    """
    indices_grupo = tuple(indices_grupo)
    if not indices_grupo:
        yield _calcula_grupo((), registros, projecoes)
        return

    especificacoes = [(indice, False) for indice in indices_grupo]
    ordenados = ordenador.ordena(registros, especificacoes)

    def chave_grupo(registro):
        return tuple(registro[indice] for indice in indices_grupo)

    for chave, grupo in groupby(ordenados, chave_grupo):
        yield _calcula_grupo(chave, grupo, projecoes)
