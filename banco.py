"""Execução direta da árvore SQL e entrada padrão do M4."""

import sys

from catalogo import Catalogo, insere, le_registros
from minidb import Arquivo, Cache
from sql import ErroLexico, ErroSemantico, ErroSintatico, analisa


def confere_valor(coluna, valor):
    nome, tipo, tamanho = coluna
    if tipo == "INT":
        if type(valor) is not int or not -(2**31) <= valor < 2**31:
            raise ErroSemantico("coluna {} é INT de 32 bits, veio {!r}".format(nome, valor))
    elif (not isinstance(valor, str) or "\0" in valor or
          len(valor.encode("utf-8")) > tamanho):
        raise ErroSemantico("coluna {} é CHAR({}), veio {!r}".format(nome, tamanho, valor))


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
    for coluna in colunas:
        if coluna not in nomes:
            raise ErroSemantico("coluna {} não existe".format(coluna))
    if arvore["where"] is not None:
        coluna, valor = arvore["where"]
        if coluna not in nomes:
            raise ErroSemantico("coluna {} não existe".format(coluna))
        confere_valor(esquema.colunas[nomes.index(coluna)], valor)
        raise ErroSemantico("execução de WHERE fica para o M5")

    posicoes = [nomes.index(coluna) for coluna in colunas]
    linhas = ["|".join(str(registro[i]) for i in posicoes)
              for registro in le_registros(cache, primeira, esquema)]
    quantidade = len(linhas)
    linhas.append("({} {})".format(quantidade, "linha" if quantidade == 1 else "linhas"))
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
