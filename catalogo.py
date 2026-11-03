"""Catálogo persistente e acesso às páginas de cada tabela."""

from minidb import Esquema, Pagina
from sql import ErroSemantico, analisa


PAGINA_CATALOGO = 1
ESQUEMA_CATALOGO = Esquema((("nome", "CHAR", 32), ("primeira", "INT", 4),
                            ("colunas", "CHAR", 200)))


def le_registros(cache, primeira, esquema):
    numero = primeira
    while numero:
        dados = cache.fixa(numero)
        try:
            pagina = Pagina(dados, esquema, numero)
            # Libera o frame antes de devolver registros ao chamador.
            registros = [pagina.le_registro(slot)
                         for slot in range(pagina.quantidade_registros)]
            proxima = pagina.reservado
        finally:
            cache.solta(numero)
        for registro in registros:
            yield registro
        numero = proxima


def insere(cache, primeira, esquema, valores):
    numero = primeira
    while True:
        dados = cache.fixa(numero)
        sujou = False
        try:
            pagina = Pagina(dados, esquema, numero)
            if pagina.quantidade_registros < pagina.quantidade_slots:
                slot = pagina.insere(valores)
                sujou = True
                return numero, slot
            proxima = pagina.reservado
            if not proxima:
                proxima = cache.pager.aloca(esquema)
                pagina.grava_proxima(proxima)
                sujou = True
        finally:
            cache.solta(numero, sujou)
        numero = proxima


class Catalogo:
    def __init__(self, cache):
        self.cache = cache
        self.tabelas = {}
        if cache.pager.quantidade_paginas == 1:
            cache.pager.aloca(ESQUEMA_CATALOGO)
        try:
            for nome, primeira, colunas in le_registros(
                    cache, PAGINA_CATALOGO, ESQUEMA_CATALOGO):
                esquema = Esquema(analisa("CREATE TABLE t ({})".format(colunas))["colunas"])
                self.tabelas[nome] = primeira, esquema
        except ValueError as erro:
            raise ValueError("Catálogo inválido; use um arquivo novo para o M4") from erro

    def busca(self, nome):
        if nome not in self.tabelas:
            raise ErroSemantico("tabela {} não existe".format(nome))
        return self.tabelas[nome]

    def cria(self, nome, colunas):
        if nome in self.tabelas:
            raise ErroSemantico("tabela {} já existe".format(nome))
        nomes = [coluna[0] for coluna in colunas]
        if len(set(nomes)) != len(nomes):
            raise ErroSemantico("colunas repetidas")
        descricao = ", ".join("{} INT".format(n) if t == "INT" else
                              "{} CHAR({})".format(n, tamanho)
                              for n, t, tamanho in colunas)
        try:
            esquema = Esquema(colunas)
            # Confere os limites do catálogo antes de alocar qualquer página.
            ESQUEMA_CATALOGO.serializa(nome, 0, descricao)
        except (ValueError, OverflowError) as erro:
            raise ErroSemantico(str(erro)) from erro
        primeira = self.cache.pager.aloca(esquema)
        insere(self.cache, PAGINA_CATALOGO, ESQUEMA_CATALOGO, (nome, primeira, descricao))
        self.tabelas[nome] = primeira, esquema
