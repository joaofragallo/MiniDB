# Avaliação 2 — ordenação e agregação

Para uma explicação passo a passo, perguntas de defesa e exercícios de
modificação, consulte o [guia de ensino](ensino/README.md).

## Escopo

O tópico 6 acrescenta ao MiniDB:

- `ORDER BY` com ordenação externa;
- `COUNT(*)` e `COUNT(coluna)`;
- `SUM(coluna)` para colunas `INT`;
- `GROUP BY` com uma ou mais colunas;
- combinação de agrupamento, agregações e ordenação.

O programa mantém o protocolo da disciplina: recebe um comando SQL por linha
na entrada padrão e imprime campos separados por `|`, seguidos pela quantidade
de linhas.

## Gramática acrescentada

```text
select     := SELECT lista FROM nome [ WHERE nome = valor ]
              [ GROUP BY nome { , nome } ]
              [ ORDER BY ordem { , ordem } ]
lista      := * | expressão { , expressão }
expressão  := nome | COUNT ( * ) | COUNT ( nome ) | SUM ( nome )
ordem      := expressão [ ASC | DESC ]
```

`ASC` é o padrão. A ordem das cláusulas segue SQL: `WHERE`, `GROUP BY` e
`ORDER BY`. O parser apenas monta a árvore; existência e tipos das colunas são
verificados depois, usando o catálogo.

Exemplos de árvores:

```python
analisa("SELECT id FROM aluno ORDER BY id DESC")
# {"op": "SELECT", "tabela": "aluno", "where": None,
#  "colunas": ["id"], "order_by": [("id", "DESC")]}

analisa("SELECT turma, COUNT(*), SUM(nota) FROM aluno GROUP BY turma")
# {"op": "SELECT", "tabela": "aluno", "where": None,
#  "colunas": ["turma", ("COUNT", "*"), ("SUM", "nota")],
#  "group_by": ["turma"]}
```

## Ordenação externa

`OrdenadorExterno` recebe um iterador de registros e uma lista de pares
`(posição, descendente)`. O algoritmo tem duas fases:

1. Geração de runs. Até o limite configurado de registros é lido, o lote é
   ordenado em memória e gravado em um arquivo temporário. O processo se repete
   até o fim da entrada.
2. Mesclagem k-way. O primeiro registro de cada run entra em um heap. Ao retirar
   o menor, somente o próximo registro daquela run é lido. A quantidade de runs
   abertas é limitada; entradas maiores passam por várias rodadas de mesclagem.

Uma chave composta compara cada campo na ordem indicada e respeita `ASC` ou
`DESC` individualmente. Os arquivos usam JSON Lines porque os únicos valores
existentes são inteiros e textos. Eles ficam em um `TemporaryDirectory`, fora
do arquivo do banco, e são apagados automaticamente.

No caminho normal do SQL, cada lote corresponde a no máximo quatro páginas de
registros. Esse limite não é uma promessa de desempenho: ele deixa explícito
que a tabela inteira não precisa caber na memória.

## Agregação

Sem `GROUP BY`, toda a entrada forma um único grupo. Por isso `COUNT(*)` de uma
tabela vazia produz `0` e ainda devolve uma linha. Como o MiniDB não possui
`NULL`, `COUNT(coluna)` tem o mesmo valor de `COUNT(*)`. `SUM` de uma entrada
vazia produz `0`.

Com `GROUP BY`, os registros são primeiro ordenados externamente pelas chaves
do grupo. Registros do mesmo grupo ficam consecutivos. `agregacao.py` percorre
essa sequência, guarda apenas a chave, os contadores e as somas do grupo atual
e produz uma linha antes de avançar. Uma segunda ordenação externa é aplicada
quando a consulta agregada também possui `ORDER BY`.

## Análise semântica

Antes de ler os registros, `banco.py` verifica:

- se todas as colunas existem no esquema lido do catálogo;
- se `SUM` recebe uma coluna `INT`;
- se não há colunas repetidas no `GROUP BY`;
- se toda coluna simples selecionada junto de agregações pertence ao grupo;
- se uma expressão usada no `ORDER BY` agregado também está no `SELECT`.

Erros são levantados antes da execução e seguem a categoria `ErroSemantico` já
usada pelo M4.

## O que mudou no MiniDB para ter isso?

O caminho original terminava a varredura projetando colunas diretamente na
saída. Agora o parser descreve agregações e ordem na árvore, a análise semântica
transforma essas expressões em posições do esquema, e a execução insere
operadores entre a varredura e a projeção:

```text
páginas da tabela
        |
        v
   le_registros
        |
        +--> ordenação externa --> projeção                  (ORDER BY)
        |
        +--> ordenação por grupo --> COUNT/SUM por grupo
                                      |
                                      +--> ordenação externa  (ORDER BY agregado)
```

O formato das páginas, do catálogo e dos registros não mudou. Os dados
temporários da ordenação não são páginas permanentes do banco e não alteram o
arquivo `.db`.

## Demonstração sugerida

```sql
CREATE TABLE venda (id INT, categoria CHAR(10), valor INT);
INSERT INTO venda VALUES (4, 'livro', 30);
INSERT INTO venda VALUES (2, 'jogo', 80);
INSERT INTO venda VALUES (1, 'livro', 50);
INSERT INTO venda VALUES (5, 'jogo', 20);
INSERT INTO venda VALUES (3, 'curso', 100);
INSERT INTO venda VALUES (6, 'livro', 20);

SELECT id, categoria, valor FROM venda ORDER BY valor DESC, id ASC;
SELECT COUNT(*), SUM(valor) FROM venda;
SELECT categoria, COUNT(*), SUM(valor)
FROM venda
GROUP BY categoria
ORDER BY SUM(valor) DESC, COUNT(*) DESC;
```

Na apresentação, vale reduzir `limite_registros` no teste para dois. Isso força
várias runs com poucos dados e permite explicar a mesclagem sem precisar criar
uma tabela enorme.

## Testes

```bash
python3 -m unittest tests.test_avaliacao2 -v
python3 -m unittest discover -s tests -v
```

`tests/test_avaliacao2.py` cobre parser, semântica, integração e o algoritmo de
ordenação isolado. O teste de ordenação usa lotes e fan-in iguais a dois,
obrigando a geração de quatro runs e uma rodada intermediária de mesclagem.
