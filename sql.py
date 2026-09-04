"""
sql.py — A hand-written SQL tokenizer and recursive-descent parser.

Supports:
  CREATE TABLE name (col TYPE [PRIMARY KEY], ...)
  INSERT INTO name (col, ...) VALUES (val, ...)
  SELECT cols FROM name [JOIN name2 ON a = b] [WHERE expr]
         [GROUP BY cols] [ORDER BY col [ASC|DESC]] [LIMIT n]
  UPDATE name SET col = val [, ...] [WHERE expr]
  DELETE FROM name [WHERE expr]

WHERE expressions support: =, !=, <, <=, >, >=, AND, OR, NOT, parentheses,
column references, integer/float/string literals.
"""

import re

KEYWORDS = {
    "CREATE","TABLE","INSERT","INTO","VALUES","SELECT","FROM","WHERE",
    "UPDATE","SET","DELETE","JOIN","ON","AND","OR","NOT","ORDER","BY",
    "GROUP","ASC","DESC","LIMIT","PRIMARY","KEY","INT","INTEGER","TEXT",
    "REAL","AS","COUNT","SUM","AVG","MIN","MAX","DISTINCT",
}

TOKEN_RE = re.compile(r"""
    \s*(?:
        (?P<STRING>'[^']*')
      | (?P<NUMBER>\d+\.\d+|\d+)
      | (?P<OP><=|>=|!=|<>|=|<|>|,|\(|\)|\*|\.)
      | (?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)
    )
""", re.VERBOSE)


class Token:
    __slots__ = ("type","value")
    def __init__(self, type_, value):
        self.type = type_
        self.value = value
    def __repr__(self):
        return f"Token({self.type},{self.value!r})"


def tokenize(sql):
    tokens = []
    pos = 0
    while pos < len(sql):
        if sql[pos].isspace():
            pos += 1
            continue
        m = TOKEN_RE.match(sql, pos)
        if not m or m.end() == pos:
            raise SyntaxError(f"Unexpected character at position {pos}: {sql[pos:pos+20]!r}")
        pos = m.end()
        if m.lastgroup == "STRING":
            tokens.append(Token("STRING", m.group("STRING")[1:-1]))
        elif m.lastgroup == "NUMBER":
            text = m.group("NUMBER")
            val = float(text) if "." in text else int(text)
            tokens.append(Token("NUMBER", val))
        elif m.lastgroup == "OP":
            tokens.append(Token(m.group("OP"), m.group("OP")))
        elif m.lastgroup == "IDENT":
            word = m.group("IDENT")
            up = word.upper()
            if up in KEYWORDS:
                tokens.append(Token(up, up))
            else:
                tokens.append(Token("IDENT", word))
    tokens.append(Token("EOF", None))
    return tokens


# ---------------------------------------------------------------- AST nodes
class CreateTable:
    def __init__(self, name, columns):
        self.name = name
        self.columns = columns  # list of (name, type, is_pk)

class Insert:
    def __init__(self, table, columns, values):
        self.table = table
        self.columns = columns
        self.values = values

class SelectCol:
    def __init__(self, expr, alias=None):
        self.expr = expr
        self.alias = alias

class Select:
    def __init__(self, columns, table, join=None, where=None,
                 group_by=None, order_by=None, limit=None):
        self.columns = columns
        self.table = table
        self.join = join
        self.where = where
        self.group_by = group_by
        self.order_by = order_by
        self.limit = limit

class Update:
    def __init__(self, table, assignments, where):
        self.table = table
        self.assignments = assignments
        self.where = where

class Delete:
    def __init__(self, table, where):
        self.table = table
        self.where = where

# expression nodes
class BinOp:
    def __init__(self, op, left, right):
        self.op, self.left, self.right = op, left, right
class UnaryOp:
    def __init__(self, op, operand):
        self.op, self.operand = op, operand
class ColumnRef:
    def __init__(self, table, name):
        self.table, self.name = table, name
class Literal:
    def __init__(self, value):
        self.value = value
class FuncCall:
    def __init__(self, name, arg):
        self.name, self.arg = name, arg
