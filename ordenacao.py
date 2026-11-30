"""Ordenacao externa por runs e mesclagem k-way."""

import heapq
import json
import os
import tempfile


class _ChaveOrdenacao:
    """Compara uma chave composta respeitando ASC e DESC por coluna."""

    def __init__(self, valores, descendentes):
        self.valores = valores
        self.descendentes = descendentes

    def __lt__(self, outra):
        for valor, outro, descendente in zip(
                self.valores, outra.valores, self.descendentes):
            if valor == outro:
                continue
            return valor > outro if descendente else valor < outro
        return False

    def __eq__(self, outra):
        return self.valores == outra.valores


class OrdenadorExterno:
    """Ordena registros sem manter toda a entrada em memoria.

    Cada lote de ``limite_registros`` vira uma run ordenada em um arquivo
    temporario. As runs sao mescladas em rodadas de no maximo
    ``maximo_caminhos`` arquivos ate formar a saida final.
    """

    def __init__(self, limite_registros=256, maximo_caminhos=16, diretorio=None):
        if type(limite_registros) is not int or limite_registros <= 0:
            raise ValueError("O limite de registros precisa ser positivo")
        if type(maximo_caminhos) is not int or maximo_caminhos < 2:
            raise ValueError("A mesclagem precisa de pelo menos dois caminhos")
        self.limite_registros = limite_registros
        self.maximo_caminhos = maximo_caminhos
        self.diretorio = diretorio

    @staticmethod
    def _chave(registro, especificacoes):
        valores = tuple(registro[indice] for indice, _ in especificacoes)
        descendentes = tuple(descendente for _, descendente in especificacoes)
        return _ChaveOrdenacao(valores, descendentes)

    @staticmethod
    def _grava_run(caminho, registros):
        with open(caminho, "w", encoding="utf-8", newline="\n") as arquivo:
            for registro in registros:
                arquivo.write(json.dumps(
                    registro, ensure_ascii=False, separators=(",", ":")))
                arquivo.write("\n")

    @staticmethod
    def _le_registro(arquivo):
        linha = arquivo.readline()
        if not linha:
            return None
        return tuple(json.loads(linha))

    def _cria_runs(self, registros, especificacoes, pasta):
        caminhos = []
        lote = []
        for registro in registros:
            lote.append(tuple(registro))
            if len(lote) == self.limite_registros:
                caminho = os.path.join(pasta, "run-{:06d}.jsonl".format(len(caminhos)))
                lote.sort(key=lambda item: self._chave(item, especificacoes))
                self._grava_run(caminho, lote)
                caminhos.append(caminho)
                lote = []
        if lote:
            caminho = os.path.join(pasta, "run-{:06d}.jsonl".format(len(caminhos)))
            lote.sort(key=lambda item: self._chave(item, especificacoes))
            self._grava_run(caminho, lote)
            caminhos.append(caminho)
        return caminhos

    def _mescla(self, caminhos, especificacoes):
        arquivos = [open(caminho, "r", encoding="utf-8") for caminho in caminhos]
        heap = []
        ordem = 0
        try:
            for indice, arquivo in enumerate(arquivos):
                registro = self._le_registro(arquivo)
                if registro is not None:
                    heapq.heappush(heap, (
                        self._chave(registro, especificacoes), ordem, indice, registro))
                    ordem += 1

            while heap:
                _, _, indice, registro = heapq.heappop(heap)
                yield registro
                proximo = self._le_registro(arquivos[indice])
                if proximo is not None:
                    heapq.heappush(heap, (
                        self._chave(proximo, especificacoes), ordem, indice, proximo))
                    ordem += 1
        finally:
            for arquivo in arquivos:
                arquivo.close()

    def ordena(self, registros, especificacoes):
        """Devolve um iterador ordenado.

        ``especificacoes`` contem pares ``(indice, descendente)``. O segundo
        valor e falso para ASC e verdadeiro para DESC.
        """
        especificacoes = tuple(especificacoes)
        if not especificacoes:
            raise ValueError("A ordenacao precisa de ao menos uma coluna")
        for indice, descendente in especificacoes:
            if type(indice) is not int or indice < 0 or type(descendente) is not bool:
                raise ValueError("Especificacao de ordenacao invalida")

        with tempfile.TemporaryDirectory(
                prefix="minidb-sort-", dir=self.diretorio) as pasta:
            caminhos = self._cria_runs(registros, especificacoes, pasta)
            if not caminhos:
                return

            rodada = 0
            while len(caminhos) > self.maximo_caminhos:
                novos = []
                for inicio in range(0, len(caminhos), self.maximo_caminhos):
                    grupo = caminhos[inicio:inicio + self.maximo_caminhos]
                    caminho = os.path.join(
                        pasta, "mescla-{}-{:06d}.jsonl".format(rodada, len(novos)))
                    self._grava_run(caminho, self._mescla(grupo, especificacoes))
                    novos.append(caminho)
                    for antigo in grupo:
                        os.remove(antigo)
                caminhos = novos
                rodada += 1

            yield from self._mescla(caminhos, especificacoes)
