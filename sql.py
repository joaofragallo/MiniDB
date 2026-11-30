"""Tokenizador e parser por descida recursiva do SQL do M4."""


PALAVRAS = {"CREATE", "TABLE", "INT", "CHAR", "INSERT", "INTO", "VALUES",
            "SELECT", "FROM", "WHERE", "ORDER", "BY", "ASC", "DESC",
            "COUNT", "SUM", "GROUP"}


class ErroLexico(ValueError):
    pass


class ErroSintatico(ValueError):
    pass


class ErroSemantico(ValueError):
    pass


def tokeniza(sql):
    tokens, i = [], 0
    while i < len(sql):
        c = sql[i]
        if c.isspace():
            i += 1
        elif c.isalpha():
            j = i + 1
            while j < len(sql) and (sql[j].isalnum() or sql[j] == "_"):
                j += 1
            palavra = sql[i:j]
            tokens.append(("PALAVRA", palavra.upper()) if palavra.upper() in PALAVRAS
                          else ("NOME", palavra))
            i = j
        elif c in "0123456789":
            j = i + 1
            while j < len(sql) and sql[j] in "0123456789":
                j += 1
            tokens.append(("NUMERO", int(sql[i:j])))
            i = j
        elif c == "'":
            j = sql.find("'", i + 1)
            if j < 0:
                raise ErroLexico("aspas sem fechamento na posição {}".format(i))
            tokens.append(("TEXTO", sql[i + 1:j]))
            i = j + 1
        elif c in "(),;*=":
            tokens.append(("SIMBOLO", c))
            i += 1
        else:
            raise ErroLexico("caractere inesperado {!r} na posição {}".format(c, i))
    return tokens + [("FIM", None)]


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.i = 0

    def olha(self):
        return self.tokens[self.i]

    def aceita(self, tipo, valor):
        if self.olha() == (tipo, valor):
            self.i += 1
            return True
        return False

    def espera(self, tipo, valor=None):
        t, v = self.olha()
        if t != tipo or (valor is not None and v != valor):
            raise ErroSintatico("esperava {}, veio {!r}".format(valor or tipo, v))
        self.i += 1
        return v

    def valor(self):
        tipo, valor = self.olha()
        if tipo not in ("NUMERO", "TEXTO"):
            raise ErroSintatico("esperava valor, veio {!r}".format(valor))
        self.i += 1
        return valor

    def coluna(self):
        nome = self.espera("NOME")
        if self.aceita("PALAVRA", "INT"):
            return nome, "INT", 4
        self.espera("PALAVRA", "CHAR")
        self.espera("SIMBOLO", "(")
        tamanho = self.espera("NUMERO")
        self.espera("SIMBOLO", ")")
        return nome, "CHAR", tamanho

    def create(self):
        self.espera("PALAVRA", "CREATE")
        self.espera("PALAVRA", "TABLE")
        tabela = self.espera("NOME")
        self.espera("SIMBOLO", "(")
        colunas = [self.coluna()]
        while self.aceita("SIMBOLO", ","):
            colunas.append(self.coluna())
        self.espera("SIMBOLO", ")")
        return {"op": "CREATE", "tabela": tabela, "colunas": colunas}

    def insert(self):
        self.espera("PALAVRA", "INSERT")
        self.espera("PALAVRA", "INTO")
        tabela = self.espera("NOME")
        self.espera("PALAVRA", "VALUES")
        self.espera("SIMBOLO", "(")
        valores = [self.valor()]
        while self.aceita("SIMBOLO", ","):
            valores.append(self.valor())
        self.espera("SIMBOLO", ")")
        return {"op": "INSERT", "tabela": tabela, "valores": valores}

    def expressao_select(self):
        tipo, valor = self.olha()
        if tipo == "NOME":
            self.i += 1
            return valor
        if tipo == "PALAVRA" and valor in ("COUNT", "SUM"):
            self.i += 1
            self.espera("SIMBOLO", "(")
            if valor == "COUNT" and self.aceita("SIMBOLO", "*"):
                coluna = "*"
            else:
                coluna = self.espera("NOME")
            self.espera("SIMBOLO", ")")
            return valor, coluna
        raise ErroSintatico("esperava coluna ou agregação, veio {!r}".format(valor))

    def select(self):
        self.espera("PALAVRA", "SELECT")
        if self.aceita("SIMBOLO", "*"):
            colunas = ["*"]
        else:
            colunas = [self.expressao_select()]
            while self.aceita("SIMBOLO", ","):
                colunas.append(self.expressao_select())
        self.espera("PALAVRA", "FROM")
        tabela = self.espera("NOME")
        where = None
        if self.aceita("PALAVRA", "WHERE"):
            coluna = self.espera("NOME")
            self.espera("SIMBOLO", "=")
            where = coluna, self.valor()
        group_by = None
        if self.aceita("PALAVRA", "GROUP"):
            self.espera("PALAVRA", "BY")
            group_by = [self.espera("NOME")]
            while self.aceita("SIMBOLO", ","):
                group_by.append(self.espera("NOME"))
        order_by = None
        if self.aceita("PALAVRA", "ORDER"):
            self.espera("PALAVRA", "BY")
            order_by = []
            while True:
                expressao = self.expressao_select()
                direcao = "ASC"
                if self.aceita("PALAVRA", "ASC"):
                    pass
                elif self.aceita("PALAVRA", "DESC"):
                    direcao = "DESC"
                order_by.append((expressao, direcao))
                if not self.aceita("SIMBOLO", ","):
                    break
        arvore = {"op": "SELECT", "colunas": colunas,
                  "tabela": tabela, "where": where}
        if group_by is not None:
            arvore["group_by"] = group_by
        if order_by is not None:
            arvore["order_by"] = order_by
        return arvore

    def comando(self):
        token = self.olha()
        if token == ("PALAVRA", "CREATE"):
            arvore = self.create()
        elif token == ("PALAVRA", "INSERT"):
            arvore = self.insert()
        elif token == ("PALAVRA", "SELECT"):
            arvore = self.select()
        else:
            raise ErroSintatico("comando desconhecido {!r}".format(token[1]))
        self.aceita("SIMBOLO", ";")
        self.espera("FIM")
        return arvore


def analisa(sql):
    return Parser(tokeniza(sql)).comando()
