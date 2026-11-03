import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from banco import executa
from catalogo import Catalogo, ESQUEMA_CATALOGO
from minidb import Arquivo, Cache, Esquema, Pagina, le_pagina
from sql import ErroLexico, ErroSemantico, ErroSintatico, analisa, tokeniza


class TesteSQL(unittest.TestCase):
    def test_tokens_e_arvores_dos_slides(self):
        self.assertEqual(tokeniza("nome CHAR(20),"), [
            ("NOME", "nome"), ("PALAVRA", "CHAR"), ("SIMBOLO", "("),
            ("NUMERO", 20), ("SIMBOLO", ")"), ("SIMBOLO", ","), ("FIM", None)])
        self.assertEqual(analisa("create table aluno (id INT, nome CHAR(20));"), {
            "op": "CREATE", "tabela": "aluno",
            "colunas": [("id", "INT", 4), ("nome", "CHAR", 20)]})
        self.assertEqual(analisa("INSERT INTO aluno VALUES (1, 20260001, 'Ana');"), {
            "op": "INSERT", "tabela": "aluno", "valores": [1, 20260001, "Ana"]})
        self.assertEqual(analisa("SELECT nome FROM aluno WHERE id = 42"), {
            "op": "SELECT", "tabela": "aluno", "colunas": ["nome"], "where": ("id", 42)})

    def test_erros_lexicos_e_sintaticos(self):
        for sql in ("SELECT @ FROM aluno", "INSERT INTO aluno VALUES ('Ana)",
                    "SELECT * FROM aluno WHERE nome = 'O'Brien'"):
            with self.subTest(sql=sql), self.assertRaises(ErroLexico):
                analisa(sql)
        for sql in ("SELECT * FROM WHERE id = 42", "SELECT nome FROM aluno WHERE id == 42",
                    "INSERT INTO aluno VALUES (Carla)", "CREATE TABLE aluno (id INT nome)",
                    "SELECT * FROM aluno; SELECT * FROM aluno", "", "'SELECT' * FROM aluno",
                    "SELECT * FROM aluno WHERE nome = 'x' OR '1'='1'"):
            with self.subTest(sql=sql), self.assertRaises(ErroSintatico):
                analisa(sql)
        # A ordem é responsabilidade do parser.
        self.assertEqual(tokeniza("TABLE CREATE ( (")[-1], ("FIM", None))


class TesteM4(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.caminho = os.path.join(self.pasta.name, "m4.db")
        self.cache = Cache(Arquivo(self.caminho), capacidade=1)
        self.catalogo = Catalogo(self.cache)

    def executa(self, sql):
        return executa(sql, self.catalogo, self.cache)

    def cria_aluno(self):
        self.assertEqual(self.executa(
            "CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));"), "OK")

    def test_exemplo_e_bytes_do_slide(self):
        self.cria_aluno()
        self.assertEqual(self.executa("SELECT * FROM aluno"), "(0 linhas)")
        self.assertEqual(self.executa("INSERT INTO aluno VALUES (1, 20260001, 'Ana')"), "OK 1")
        self.assertEqual(self.executa("SELECT * FROM aluno"), "1|20260001|Ana\n(1 linha)")
        self.cache.descarrega()
        dados = le_pagina(self.caminho, 2)
        self.assertEqual(dados[:16], struct.pack("<HHIQ", 1, 28, 2, 0))
        self.assertEqual(dados[16:44], struct.pack("<ii20s", 1, 20260001, b"Ana"))
        self.assertEqual(ESQUEMA_CATALOGO.tamanho, 236)
        pagina = Pagina(le_pagina(self.caminho, 1), ESQUEMA_CATALOGO, 1)
        self.assertEqual(pagina.le_registro(0), (
            "aluno", 2, "id INT, matricula INT, nome CHAR(20)"))

    def test_semantica_recusa_sem_escrever(self):
        self.cria_aluno()
        self.cache.descarrega()
        antes = Path(self.caminho).read_bytes()
        for sql in ("INSERT INTO alunos VALUES (2, 20260002, 'Bruno')",
                    "INSERT INTO aluno VALUES (2, 20260002)",
                    "INSERT INTO aluno VALUES (1, 'Ana', 20260001)",
                    "INSERT INTO aluno VALUES (2, 20260002, 'Maria Eduarda Albuquerque')",
                    "INSERT INTO aluno VALUES (2147483648, 2, 'Ana')",
                    "INSERT INTO aluno VALUES (1, 2, 'a\0b')",
                    "SELECT idade FROM aluno", "SELECT * FROM aluno WHERE idade = 42",
                    "SELECT * FROM aluno WHERE id = 'Ana'",
                    "SELECT * FROM aluno WHERE id = 42",
                    "CREATE TABLE aluno (id INT)", "CREATE TABLE outra (id INT, id INT)",
                    "CREATE TABLE outra (nome CHAR(0))",
                    "CREATE TABLE outra (nome CHAR(999999999999999999999))",
                    "CREATE TABLE outra (nome CHAR(4080), id INT)",
                    "CREATE TABLE {} (id INT)".format("a" * 33),
                    "CREATE TABLE outra ({} INT)".format("a" * 201)):
            with self.subTest(sql=sql), self.assertRaises(ErroSemantico):
                self.executa(sql)
            self.cache.descarrega()
            self.assertEqual(Path(self.caminho).read_bytes(), antes)
        self.assertEqual(self.executa("SELECT * FROM aluno"), "(0 linhas)")
        self.assertTrue(all(n == 0 for n in self.cache.fixada.values()))

    def test_utf8_e_projecao(self):
        self.executa("CREATE TABLE nomes (id INT, nome CHAR(5))")
        self.executa("INSERT INTO nomes VALUES (1, 'João')")
        self.executa("INSERT INTO nomes VALUES (1, 'éé')")
        self.executa("INSERT INTO nomes VALUES (2147483647, '')")
        with self.assertRaises(ErroSemantico):
            self.executa("INSERT INTO nomes VALUES (2, 'ééé')")
        self.assertEqual(self.executa("SELECT nome, id FROM nomes"),
                         "João|1\néé|1\n|2147483647\n(3 linhas)")
        esquema = Esquema((("id", "INT", 4),))
        self.assertEqual(esquema.desserializa(esquema.serializa(-2147483648)), (-2147483648,))

    def test_tabelas_intercaladas_e_paginas_cheias(self):
        self.cria_aluno()
        self.executa("CREATE TABLE outra (codigo INT)")
        self.executa("INSERT INTO outra VALUES (99)")
        for i in range(147):  # Cabem 145 registros de 28 bytes em cada página.
            self.executa("INSERT INTO aluno VALUES ({}, 1, 'Ana')".format(i))
        self.cache.descarrega()
        self.cache = Cache(Arquivo(self.caminho), capacidade=1)
        self.catalogo = Catalogo(self.cache)
        self.assertEqual(self.executa("SELECT * FROM outra"), "99\n(1 linha)")
        self.assertEqual(self.executa("SELECT id FROM aluno"),
                         "\n".join(map(str, range(147))) + "\n(147 linhas)")
        self.assertEqual(struct.unpack_from("<Q", le_pagina(self.caminho, 2), 8)[0], 4)

    def test_catalogo_com_mais_de_uma_pagina(self):
        for i in range(19):  # Cabem 17 entradas de 236 bytes na página do catálogo.
            self.executa("CREATE TABLE t{} (id INT)".format(i))
            self.executa("INSERT INTO t{} VALUES ({})".format(i, i))
        self.cache.descarrega()
        self.cache = Cache(Arquivo(self.caminho), capacidade=1)
        self.catalogo = Catalogo(self.cache)
        for i in range(19):
            self.assertEqual(self.executa("SELECT * FROM t{}".format(i)), "{}\n(1 linha)".format(i))

    def test_outro_processo_e_continuidade_apos_erro(self):
        raiz = Path(__file__).resolve().parents[1]

        def roda(entrada):
            return subprocess.run([sys.executable, str(raiz / "minidb.py"), self.caminho],
                                  input=entrada, text=True, encoding="utf-8",
                                  capture_output=True, check=True)

        primeiro = roda("CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));\n"
                        "INSERT INTO aluno VALUES (1, 20260001, 'Ana');\n"
                        "INSERT INTO aluno VALUES (2, 20260002, Bruno);\n"
                        "INSERT INTO aluno VALUES (2, 20260002, 'Bruno');\n")
        self.assertIn("erro sintático:", primeiro.stdout)
        segundo = roda("SELECT * FROM aluno;\n")
        self.assertEqual(segundo.stdout, "1|20260001|Ana\n2|20260002|Bruno\n(2 linhas)\n")
        self.assertEqual(segundo.stderr, "")

    def test_recusa_arquivo_antigo_sem_modificar(self):
        caminho = os.path.join(self.pasta.name, "m1.db")
        arquivo = Arquivo(caminho)
        arquivo.insere((1, 20260001))
        antes = Path(caminho).read_bytes()
        with self.assertRaisesRegex(ValueError, "use um arquivo novo"):
            Catalogo(Cache(arquivo))
        self.assertEqual(Path(caminho).read_bytes(), antes)


if __name__ == "__main__":
    unittest.main()
