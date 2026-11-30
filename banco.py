"""Execução direta da árvore SQL e entrada padrão do M4."""

import sys

from agregacao import agrega
from catalogo import Catalogo, insere, le_registros
from minidb import Arquivo, Cache, TAMANHO_PAGINA
from ordenacao import OrdenadorExterno
from sql import ErroLexico, ErroSemantico, ErroSintatico, analisa


PAGINAS_MEMORIA_ORDENACAO = 4


def confere_valor(coluna, valor):
    nome, tipo, tamanho = coluna
    if tipo == "INT":
        if type(valor) is not int or not -(2**31) <= valor < 2**31:
            raise ErroSemantico("coluna {} é INT de 32 bits, veio {!r}".format(nome, valor))
    elif (not isinstance(valor, str) or "\0" in valor or
          len(valor.encode("utf-8")) > tamanho):
        raise ErroSemantico("coluna {} é CHAR({}), veio {!r}".format(nome, tamanho, valor))


def _eh_agregacao(expressao):
    return isinstance(expressao, tuple)


def _confere_agregacao(expressao, nomes, esquema):
    funcao, coluna = expressao
    if coluna != "*" and coluna not in nomes:
        raise ErroSemantico("coluna {} não existe".format(coluna))
    if funcao == "SUM":
        if coluna == "*":
            raise ErroSemantico("SUM exige o nome de uma coluna")
        definicao = esquema.colunas[nomes.index(coluna)]
        if definicao[1] != "INT":
            raise ErroSemantico("SUM exige uma coluna INT")


def _limite_ordenacao(esquema):
    return max(1, PAGINAS_MEMORIA_ORDENACAO * TAMANHO_PAGINA // esquema.tamanho)


def _plano_agregacao(colunas, group_by, nomes):
    projecoes = []
    for expressao in colunas:
        if not _eh_agregacao(expressao):
            projecoes.append(("GRUPO", group_by.index(expressao)))
        elif expressao[0] == "COUNT":
            posicao = None if expressao[1] == "*" else nomes.index(expressao[1])
            projecoes.append(("COUNT", posicao))
        else:
            projecoes.append(("SUM", nomes.index(expressao[1])))
    return projecoes


def executa(sql, catalogo, cache):
    arvore = analisa(sql)
    if arvore["op"] == "CREATE":
        catalogo.cria(arvore["tabela"], arvore["colunas"])
        return "OK"

    primeira, esquema = catalogo.busca(arvore["tabela"])
    if arvore["op"] == "INSERT":
        valores = arvore["valores"]
        if len(valores) != len(esquema.colunas):
            raise ErroSemantico("esperava {} valores, vieram {}".format(
                len(esquema.colunas), len(valores)))
        for coluna, valor in zip(esquema.colunas, valores):
            confere_valor(coluna, valor)
        insere(cache, primeira, esquema, valores)
        return "OK 1"

    nomes = [coluna[0] for coluna in esquema.colunas]
    colunas = nomes if arvore["colunas"] == ["*"] else arvore["colunas"]
    group_by = arvore.get("group_by", [])
    order_by = arvore.get("order_by", [])
    tem_agregacao = any(_eh_agregacao(expressao) for expressao in colunas)

    for expressao in colunas:
        if _eh_agregacao(expressao):
            _confere_agregacao(expressao, nomes, esquema)
        elif expressao not in nomes:
            raise ErroSemantico("coluna {} não existe".format(expressao))
    for coluna in group_by:
        if coluna not in nomes:
            raise ErroSemantico("coluna {} não existe".format(coluna))
    if len(set(group_by)) != len(group_by):
        raise ErroSemantico("GROUP BY contém colunas repetidas")

    if group_by and arvore["colunas"] == ["*"]:
        raise ErroSemantico("SELECT * não pode ser usado com GROUP BY")
    if group_by:
        for expressao in colunas:
            if not _eh_agregacao(expressao) and expressao not in group_by:
                raise ErroSemantico(
                    "coluna {} precisa aparecer no GROUP BY".format(expressao))
    elif tem_agregacao:
        for expressao in colunas:
            if not _eh_agregacao(expressao):
                raise ErroSemantico(
                    "coluna {} exige GROUP BY".format(expressao))
    if arvore["where"] is not None:
        coluna, valor = arvore["where"]
        if coluna not in nomes:
            raise ErroSemantico("coluna {} não existe".format(coluna))
        confere_valor(esquema.colunas[nomes.index(coluna)], valor)
        raise ErroSemantico("execução de WHERE fica para o M5")

    limite = _limite_ordenacao(esquema)
    registros = le_registros(cache, primeira, esquema)

    if tem_agregacao or group_by:
        for expressao, _ in order_by:
            if expressao not in colunas:
                raise ErroSemantico(
                    "ORDER BY agregado precisa aparecer no SELECT")
        indices_grupo = [nomes.index(coluna) for coluna in group_by]
        projecoes = _plano_agregacao(colunas, group_by, nomes)
        registros_saida = agrega(
            registros, indices_grupo, projecoes, OrdenadorExterno(limite))
        if order_by:
            especificacoes = [
                (colunas.index(expressao), direcao == "DESC")
                for expressao, direcao in order_by]
            registros_saida = OrdenadorExterno(limite).ordena(
                registros_saida, especificacoes)
    else:
        for expressao, _ in order_by:
            if _eh_agregacao(expressao):
                raise ErroSemantico("ORDER BY não pode usar agregação nesta consulta")
            if expressao not in nomes:
                raise ErroSemantico("coluna {} não existe".format(expressao))
        if order_by:
            especificacoes = [
                (nomes.index(expressao), direcao == "DESC")
                for expressao, direcao in order_by]
            registros = OrdenadorExterno(limite).ordena(registros, especificacoes)
        posicoes = [nomes.index(coluna) for coluna in colunas]
        registros_saida = (tuple(registro[i] for i in posicoes)
                            for registro in registros)

    linhas = ["|".join(str(valor) for valor in registro)
              for registro in registros_saida]
    quantidade = len(linhas)
    linhas.append("({} {})".format(
        quantidade, "linha" if quantidade == 1 else "linhas"))
    return "\n".join(linhas)


def main():
    if len(sys.argv) != 2:
        print("Uso: python minidb.py arquivo.db", file=sys.stderr)
        return 1
    try:
        cache = Cache(Arquivo(sys.argv[1]))
        catalogo = Catalogo(cache)
    except (OSError, ValueError) as erro:
        print("erro ao abrir banco: {}".format(erro), file=sys.stderr)
        return 1

    try:
        for linha in sys.stdin:
            if not linha.strip():
                continue
            try:
                print(executa(linha, catalogo, cache))
            except ErroLexico as erro:
                print("erro léxico: {}".format(erro))
            except ErroSintatico as erro:
                print("erro sintático: {}".format(erro))
            except ErroSemantico as erro:
                print("erro semântico: {}".format(erro))
    finally:
        cache.descarrega()
    return 0


if __name__ == "__main__":
    sys.exit(main())
