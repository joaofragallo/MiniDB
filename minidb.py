import os
import struct
from collections import OrderedDict


TAMANHO_PAGINA = 4096
TAMANHO_CABECALHO = 16
TAMANHO_REGISTRO = 8
QUANTIDADE_SLOTS = (TAMANHO_PAGINA - TAMANHO_CABECALHO) // TAMANHO_REGISTRO

NUMERO_MAGICO = b"MINIDB\0\0"
VERSAO_FORMATO = 1
CABECALHO_ARQUIVO = struct.Struct("<8sHIII")
CABECALHO_PAGINA = struct.Struct("<HHIQ")


class Esquema:
    """Guarda as colunas e monta o formato binário do registro."""

    def __init__(self, colunas):
        self.colunas = tuple(colunas)
        tipos = {"uint32": "I", "int32": "i"}
        formatos = []
        for coluna in self.colunas:
            if len(coluna) == 2:
                if coluna[1] not in tipos:
                    raise ValueError("Tipo de coluna não suportado")
                formatos.append(tipos[coluna[1]])
            elif (len(coluna) != 3 or coluna[1] not in ("INT", "CHAR") or
                  type(coluna[2]) is not int or
                  not 0 < coluna[2] <= TAMANHO_PAGINA - TAMANHO_CABECALHO or
                  (coluna[1] == "INT" and coluna[2] != 4)):
                raise ValueError("Tipo ou tamanho de coluna inválido")
            else:
                formatos.append("i" if coluna[1] == "INT" else str(coluna[2]) + "s")
        self.formato = "<" + "".join(formatos)
        self.tamanho = struct.calcsize(self.formato)
        if not 0 < self.tamanho <= TAMANHO_PAGINA - TAMANHO_CABECALHO:
            raise ValueError("O registro precisa caber em uma página")

    def serializa(self, *valores):
        if len(valores) != len(self.colunas):
            raise TypeError("Quantidade de valores diferente das colunas")
        convertidos = []
        for coluna, valor in zip(self.colunas, valores):
            if coluna[1] == "CHAR":
                if not isinstance(valor, str) or "\0" in valor:
                    raise ValueError("CHAR precisa ser texto sem byte zero")
                valor = valor.encode("utf-8")
                if len(valor) > coluna[2]:
                    raise ValueError("Texto excede CHAR({})".format(coluna[2]))
            convertidos.append(valor)
        return struct.pack(self.formato, *convertidos)

    def desserializa(self, dados):
        valores = struct.unpack(self.formato, dados)
        return tuple(valor.rstrip(b"\0").decode("utf-8") if coluna[1] == "CHAR"
                     else valor for coluna, valor in zip(self.colunas, valores))


ESQUEMA_ALUNO = Esquema((("id", "uint32"), ("matricula", "uint32")))


def serializa(id_aluno, matricula):
    return ESQUEMA_ALUNO.serializa(id_aluno, matricula)


def desserializa(dados):
    return ESQUEMA_ALUNO.desserializa(dados)


def calcula_offset(numero_pagina, slot=None):
    if numero_pagina < 0:
        raise ValueError("Número da página inválido")
    if slot is None:
        return numero_pagina * TAMANHO_PAGINA
    if slot < 0 or slot >= QUANTIDADE_SLOTS:
        raise ValueError("Slot fora da página")
    return numero_pagina * TAMANHO_PAGINA + TAMANHO_CABECALHO + slot * TAMANHO_REGISTRO


def escreve_pagina(caminho, numero_pagina, dados):
    """Escreve exatamente uma página."""
    if len(dados) != TAMANHO_PAGINA:
        raise ValueError("A página precisa ter 4096 bytes")

    modo = "r+b" if os.path.exists(caminho) else "w+b"
    with open(caminho, modo) as arquivo:
        arquivo.seek(calcula_offset(numero_pagina))
        arquivo.write(dados)


def le_pagina(caminho, numero_pagina):
    """Lê exatamente uma página ou informa que ela está incompleta."""
    with open(caminho, "rb") as arquivo:
        arquivo.seek(calcula_offset(numero_pagina))
        dados = arquivo.read(TAMANHO_PAGINA)

    if len(dados) != TAMANHO_PAGINA:
        raise IOError("Página {} incompleta".format(numero_pagina))
    return dados


class Pagina:
    def __init__(self, dados=None, esquema=ESQUEMA_ALUNO, numero_pagina=None):
        self.esquema = esquema
        self.quantidade_slots = (TAMANHO_PAGINA - TAMANHO_CABECALHO) // esquema.tamanho

        if dados is None:
            numero_pagina = 0 if numero_pagina is None else numero_pagina
            dados = bytearray(TAMANHO_PAGINA)
            CABECALHO_PAGINA.pack_into(
                dados, 0, 0, esquema.tamanho, numero_pagina, 0
            )

        if len(dados) != TAMANHO_PAGINA:
            raise ValueError("Dados inválidos para formar uma página")

        quantidade, tamanho, numero, reservado = CABECALHO_PAGINA.unpack_from(dados)
        if quantidade > self.quantidade_slots or tamanho != esquema.tamanho:
            raise ValueError("Cabeçalho de página inválido")
        if numero_pagina is not None and numero != numero_pagina:
            raise ValueError("Número da página não confere")

        # O bytearray do cache deve ser usado sem criar uma cópia.
        if isinstance(dados, bytearray):
            self.dados = dados
        else:
            self.dados = bytearray(dados)
        self.quantidade_registros = quantidade
        self.numero_pagina = numero
        self.reservado = reservado

    def grava_registro(self, slot, *valores):
        if slot < 0 or slot >= self.quantidade_slots:
            raise ValueError("Slot fora da página")
        if slot > self.quantidade_registros:
            raise ValueError("Os slots devem ser preenchidos em ordem")

        inicio = TAMANHO_CABECALHO + slot * self.esquema.tamanho
        self.dados[inicio:inicio + self.esquema.tamanho] = self.esquema.serializa(
            *valores
        )
        self.quantidade_registros = max(self.quantidade_registros, slot + 1)
        CABECALHO_PAGINA.pack_into(
            self.dados,
            0,
            self.quantidade_registros,
            self.esquema.tamanho,
            self.numero_pagina,
            self.reservado,
        )

    def insere(self, registro):
        if self.quantidade_registros == self.quantidade_slots:
            raise ValueError("Página cheia")
        slot = self.quantidade_registros
        self.grava_registro(slot, *registro)
        return slot

    def le_registro(self, slot):
        if slot < 0 or slot >= self.quantidade_registros:
            raise ValueError("Slot não ocupado")
        inicio = TAMANHO_CABECALHO + slot * self.esquema.tamanho
        return self.esquema.desserializa(
            self.dados[inicio:inicio + self.esquema.tamanho]
        )

    def grava_proxima(self, numero):
        """Usa os oito bytes reservados para encadear páginas da tabela."""
        self.reservado = numero
        struct.pack_into("<Q", self.dados, 8, numero)

    def como_bytes(self):
        return bytes(self.dados)


class Arquivo:
    """Cuida da página 0 e das páginas de dados."""

    def __init__(self, caminho):
        self.caminho = caminho
        self.leituras = 0

        if not os.path.exists(caminho) or os.path.getsize(caminho) == 0:
            self.quantidade_paginas = 1
            self.primeira_pagina_livre = 0
            self._salva_metadados()
        else:
            tamanho = os.path.getsize(caminho)
            if tamanho % TAMANHO_PAGINA != 0:
                raise ValueError("Arquivo com página incompleta")
            dados = le_pagina(caminho, 0)
            magico, versao, tamanho_pagina, total, primeira_livre = (
                CABECALHO_ARQUIVO.unpack_from(dados)
            )
            if magico != NUMERO_MAGICO or versao != VERSAO_FORMATO:
                raise ValueError("Formato de arquivo inválido")
            if tamanho_pagina != TAMANHO_PAGINA or total != tamanho // TAMANHO_PAGINA:
                raise ValueError("Metadados do arquivo inválidos")
            self.quantidade_paginas = total
            self.primeira_pagina_livre = primeira_livre

    def _salva_metadados(self):
        dados = bytearray(TAMANHO_PAGINA)
        CABECALHO_ARQUIVO.pack_into(
            dados,
            0,
            NUMERO_MAGICO,
            VERSAO_FORMATO,
            TAMANHO_PAGINA,
            self.quantidade_paginas,
            self.primeira_pagina_livre,
        )
        escreve_pagina(self.caminho, 0, dados)

    def _valida_pagina(self, numero_pagina):
        if numero_pagina < 1 or numero_pagina >= self.quantidade_paginas:
            raise ValueError("Página de dados não alocada")

    def aloca(self, esquema=ESQUEMA_ALUNO):
        numero = self.quantidade_paginas
        pagina = Pagina(esquema=esquema, numero_pagina=numero)
        escreve_pagina(self.caminho, numero, pagina.como_bytes())
        self.quantidade_paginas += 1
        if self.primeira_pagina_livre == 0:
            self.primeira_pagina_livre = numero
        self._salva_metadados()
        return numero

    def le_pagina(self, numero_pagina):
        self._valida_pagina(numero_pagina)
        self.leituras += 1
        return le_pagina(self.caminho, numero_pagina)

    def escreve_pagina(self, numero_pagina, dados):
        self._valida_pagina(numero_pagina)
        # O arquivo pode conter páginas de tabelas com esquemas diferentes.
        if len(dados) != TAMANHO_PAGINA:
            raise ValueError("A página precisa ter 4096 bytes")
        quantidade, tamanho, numero, _ = CABECALHO_PAGINA.unpack_from(dados)
        if (not 0 < tamanho <= TAMANHO_PAGINA - TAMANHO_CABECALHO or
                quantidade > (TAMANHO_PAGINA - TAMANHO_CABECALHO) // tamanho or
                numero != numero_pagina):
            raise ValueError("Cabeçalho de página inválido")
        escreve_pagina(self.caminho, numero_pagina, dados)

        if quantidade < (TAMANHO_PAGINA - TAMANHO_CABECALHO) // tamanho:
            if self.primeira_pagina_livre == 0:
                self.primeira_pagina_livre = numero_pagina
        elif self.primeira_pagina_livre == numero_pagina:
            self.primeira_pagina_livre = self._procura_pagina_livre()
        self._salva_metadados()

    def _procura_pagina_livre(self):
        for numero in range(1, self.quantidade_paginas):
            quantidade, tamanho, _, _ = CABECALHO_PAGINA.unpack_from(self.le_pagina(numero))
            if quantidade < (TAMANHO_PAGINA - TAMANHO_CABECALHO) // tamanho:
                return numero
        return 0

    def insere(self, registro):
        if self.primeira_pagina_livre == 0:
            self.aloca()

        numero = self.primeira_pagina_livre
        pagina = Pagina(self.le_pagina(numero), numero_pagina=numero)
        slot = pagina.insere(registro)
        self.escreve_pagina(numero, pagina.como_bytes())
        return numero, slot

    def varre(self):
        for numero in range(1, self.quantidade_paginas):
            pagina = Pagina(self.le_pagina(numero), numero_pagina=numero)
            for slot in range(pagina.quantidade_registros):
                yield (numero, slot), pagina.le_registro(slot)

    def sync(self):
        with open(self.caminho, "r+b") as arquivo:
            arquivo.flush()
            os.fsync(arquivo.fileno())


class Cache:
    """Guarda páginas em memória e expulsa a menos usada que esteja solta."""

    def __init__(self, pager, capacidade=16):
        if not isinstance(capacidade, int) or capacidade <= 0:
            raise ValueError("A capacidade precisa ser um inteiro positivo")
        self.pager = pager
        self.capacidade = capacidade
        self.frames = {}
        self.suja = set()
        self.fixada = {}
        self.uso = OrderedDict()
        self.acertos = 0
        self.faltas = 0

    def fixa(self, numero):
        self.pager._valida_pagina(numero)
        if numero in self.frames:
            self.acertos += 1
            self.uso.move_to_end(numero)
        else:
            self.faltas += 1
            if len(self.frames) == self.capacidade:
                self._expulsa()
            self.frames[numero] = bytearray(self.pager.le_pagina(numero))
            self.fixada[numero] = 0
            self.uso[numero] = None
        self.fixada[numero] += 1
        return self.frames[numero]

    def solta(self, numero, sujou=False):
        if self.fixada.get(numero, 0) == 0:
            raise ValueError("Página não está fixada")
        if sujou:
            self.suja.add(numero)
        self.fixada[numero] -= 1

    def _expulsa(self):
        for numero in list(self.uso):
            if self.fixada[numero] != 0:
                continue
            if numero in self.suja:
                self.pager.escreve_pagina(numero, self.frames[numero])
                self.suja.remove(numero)
            del self.frames[numero]
            del self.fixada[numero]
            del self.uso[numero]
            return
        raise RuntimeError("Todas as páginas estão fixadas")

    def descarrega(self):
        for numero in list(self.suja):
            self.pager.escreve_pagina(numero, self.frames[numero])
            self.suja.remove(numero)
        self.pager.sync()

    def insere(self, registro):
        # O espaço livre é conferido no cache, pois o disco pode estar atrasado.
        numero = 1
        while True:
            # Se todas as páginas estiverem cheias, cria mais uma.
            if numero == self.pager.quantidade_paginas:
                self.pager.aloca()

            dados = self.fixa(numero)
            sujou = False
            try:
                pagina = Pagina(dados, numero_pagina=numero)
                if pagina.quantidade_registros < QUANTIDADE_SLOTS:
                    slot = pagina.insere(registro)
                    sujou = True
                    return numero, slot
            finally:
                self.solta(numero, sujou)
            numero += 1

    def varre(self):
        for numero in range(1, self.pager.quantidade_paginas):
            dados = self.fixa(numero)
            try:
                pagina = Pagina(dados, numero_pagina=numero)
                for slot in range(pagina.quantidade_registros):
                    yield (numero, slot), pagina.le_registro(slot)
            finally:
                self.solta(numero)


if __name__ == "__main__":
    import sys
    from banco import main

    sys.exit(main())
