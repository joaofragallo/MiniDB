import os
import tempfile
import unittest

from banco import executa
from catalogo import Catalogo
from minidb import Arquivo, Cache
from ordenacao import OrdenadorExterno
from sql import ErroSemantico, ErroSintatico, analisa


class TesteOrdenacaoExterna(unittest.TestCase):
    def test_multiplas_runs_asc_desc_e_limpeza(self):
        registros = [
            (3, "b"), (1, "c"), (2, "a"), (1, "a"),
            (3, "a"), (2, "c"), (1, "b"),
        ]
        with tempfile.TemporaryDirectory() as pasta:
            ordenador = OrdenadorExterno(
                limite_registros=2, maximo_caminhos=2, diretorio=pasta)
            resultado = list(ordenador.ordena(registros, [(0, False), (1, True)]))
            self.assertEqual(resultado, [
                (1, "c"), (1, "b"), (1, "a"),
                (2, "c"), (2, "a"), (3, "b"), (3, "a"),
            ])
            self.assertEqual(os.listdir(pasta), [])

    def test_entrada_vazia_e_argumentos_invalidos(self):
        self.assertEqual(list(OrdenadorExterno(2).ordena([], [(0, False)])), [])
        for argumentos in ((0, 2), (2, 1), (2, 2, "/nao/usado")):
            with self.subTest(argumentos=argumentos), self.assertRaises(ValueError):
                if len(argumentos) == 2:
                    OrdenadorExterno(*argumentos)
                else:
                    list(OrdenadorExterno(argumentos[0], argumentos[1]).ordena(
                        [(1,)], [(0, "ASC")]))


class TesteSQLAvaliacao2(unittest.TestCase):
    def test_arvores_de_ordenacao_e_agregacao(self):
        self.assertEqual(
            analisa("SELECT id, nome FROM aluno ORDER BY nome DESC, id"),
            {"op": "SELECT", "tabela": "aluno", "where": None,
             "colunas": ["id", "nome"],
             "order_by": [("nome", "DESC"), ("id", "ASC")]})
        self.assertEqual(
            analisa("SELECT turma, COUNT(*), SUM(nota) FROM aluno "
                    "GROUP BY turma ORDER BY SUM(nota) DESC"),
            {"op": "SELECT", "tabela": "aluno", "where": None,
             "colunas": ["turma", ("COUNT", "*"), ("SUM", "nota")],
             "group_by": ["turma"],
             "order_by": [(('SUM', 'nota'), "DESC")]})

    def test_sintaxe_incompleta(self):
        for comando in (
                "SELECT COUNT() FROM aluno",
                "SELECT SUM(*) FROM aluno",
                "SELECT id FROM aluno ORDER id",
                "SELECT id FROM aluno GROUP id",
                "SELECT id FROM aluno ORDER BY id DOWN"):
            with self.subTest(comando=comando), self.assertRaises(ErroSintatico):
                analisa(comando)


class TesteAvaliacao2(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        caminho = os.path.join(self.pasta.name, "avaliacao2.db")
        self.cache = Cache(Arquivo(caminho), capacidade=1)
        self.catalogo = Catalogo(self.cache)
        self.executa("CREATE TABLE venda (id INT, categoria CHAR(10), valor INT)")
        for valores in (
                (4, "livro", 30), (2, "jogo", 80), (1, "livro", 50),
                (5, "jogo", 20), (3, "curso", 100), (6, "livro", 20)):
            self.executa("INSERT INTO venda VALUES ({}, '{}', {})".format(*valores))

    def executa(self, comando):
        return executa(comando, self.catalogo, self.cache)

    def test_order_by_externo(self):
        self.assertEqual(
            self.executa("SELECT id, categoria, valor FROM venda "
                         "ORDER BY valor DESC, id ASC"),
            "3|curso|100\n2|jogo|80\n1|livro|50\n4|livro|30\n"
            "5|jogo|20\n6|livro|20\n(6 linhas)")
        # A coluna usada para ordenar nao precisa fazer parte da projecao.
        self.assertEqual(
            self.executa("SELECT categoria FROM venda ORDER BY id DESC"),
            "livro\njogo\nlivro\ncurso\njogo\nlivro\n(6 linhas)")

    def test_count_sum_e_group_by(self):
        self.assertEqual(
            self.executa("SELECT COUNT(*), COUNT(categoria), SUM(valor) FROM venda"),
            "6|6|300\n(1 linha)")
        self.assertEqual(
            self.executa("SELECT categoria, COUNT(*), SUM(valor) FROM venda "
                         "GROUP BY categoria ORDER BY SUM(valor) DESC, COUNT(*) DESC"),
            "livro|3|100\njogo|2|100\ncurso|1|100\n(3 linhas)")
        self.assertEqual(
            self.executa("SELECT categoria FROM venda GROUP BY categoria "
                         "ORDER BY categoria DESC"),
            "livro\njogo\ncurso\n(3 linhas)")

    def test_agregacao_de_tabela_vazia(self):
        self.executa("CREATE TABLE vazia (grupo CHAR(5), valor INT)")
        self.assertEqual(
            self.executa("SELECT COUNT(*), SUM(valor) FROM vazia"),
            "0|0\n(1 linha)")
        self.assertEqual(
            self.executa("SELECT grupo, COUNT(*) FROM vazia GROUP BY grupo"),
            "(0 linhas)")

    def test_erros_semanticos(self):
        for comando in (
                "SELECT SUM(categoria) FROM venda",
                "SELECT inexistente FROM venda ORDER BY id",
                "SELECT id FROM venda ORDER BY inexistente",
                "SELECT id, COUNT(*) FROM venda",
                "SELECT id, COUNT(*) FROM venda GROUP BY categoria",
                "SELECT * FROM venda GROUP BY categoria",
                "SELECT categoria, COUNT(*) FROM venda GROUP BY categoria, categoria",
                "SELECT categoria, COUNT(*) FROM venda GROUP BY categoria "
                "ORDER BY SUM(valor)"):
            with self.subTest(comando=comando), self.assertRaises(ErroSemantico):
                self.executa(comando)


if __name__ == "__main__":
    unittest.main()
