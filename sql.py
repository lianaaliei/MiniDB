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


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos]

    def advance(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def expect(self, type_):
        tok = self.advance()
        if tok.type != type_:
            raise SyntaxError(f"Expected {type_} but got {tok.type} ({tok.value!r}) at token {self.pos}")
        return tok

    def check(self, type_):
        return self.peek().type == type_

    # ------------------------------------------------------------ statement
    def parse_statement(self):
        tok = self.peek()
        if tok.type == "CREATE": return self.parse_create()
        if tok.type == "INSERT": return self.parse_insert()
        if tok.type == "SELECT": return self.parse_select()
        if tok.type == "UPDATE": return self.parse_update()
        if tok.type == "DELETE": return self.parse_delete()
        raise SyntaxError(f"Unknown statement start: {tok.type}")

    def parse_create(self):
        self.expect("CREATE"); self.expect("TABLE")
        name = self.expect("IDENT").value
        self.expect("(")
        columns = []
        while True:
            col_name = self.expect("IDENT").value
            type_tok = self.advance()
            if type_tok.type not in ("INT","INTEGER","TEXT","REAL"):
                raise SyntaxError(f"Expected type, got {type_tok.type}")
            is_pk = False
            if self.check("PRIMARY"):
                self.advance(); self.expect("KEY")
                is_pk = True
            columns.append((col_name, type_tok.type, is_pk))
            if self.check(","):
                self.advance(); continue
            break
        self.expect(")")
        return CreateTable(name, columns)

    def parse_insert(self):
        self.expect("INSERT"); self.expect("INTO")
        table = self.expect("IDENT").value
        columns = None
        if self.check("("):
            self.advance()
            columns = []
            while True:
                columns.append(self.expect("IDENT").value)
                if self.check(","): self.advance(); continue
                break
            self.expect(")")
        self.expect("VALUES")
        self.expect("(")
        values = []
        while True:
            values.append(self.parse_literal())
            if self.check(","): self.advance(); continue
            break
        self.expect(")")
        return Insert(table, columns, values)

    def parse_literal(self):
        tok = self.advance()
        if tok.type == "NUMBER": return tok.value
        if tok.type == "STRING": return tok.value
        raise SyntaxError(f"Expected literal, got {tok.type}")

    def parse_select(self):
        self.expect("SELECT")
        columns = self.parse_select_columns()
        self.expect("FROM")
        table = self.expect("IDENT").value
        join = None
        if self.check("JOIN"):
            self.advance()
            jtable = self.expect("IDENT").value
            self.expect("ON")
            on_expr = self.parse_expr()
            join = (jtable, on_expr)
        where = None
        if self.check("WHERE"):
            self.advance()
            where = self.parse_expr()
        group_by = None
        if self.check("GROUP"):
            self.advance(); self.expect("BY")
            group_by = [self.parse_column_ref().name]
            while self.check(","):
                self.advance(); group_by.append(self.parse_column_ref().name)
        order_by = None
        if self.check("ORDER"):
            self.advance(); self.expect("BY")
            col_ref = self.parse_column_ref()
            direction = "ASC"
            if self.check("ASC"): self.advance()
            elif self.check("DESC"): self.advance(); direction = "DESC"
            order_by = (col_ref.name, direction)
        limit = None
        if self.check("LIMIT"):
            self.advance()
            limit = self.expect("NUMBER").value
        return Select(columns, table, join, where, group_by, order_by, limit)

    def parse_select_columns(self):
        cols = []
        while True:
            if self.check("*"):
                self.advance()
                cols.append(SelectCol(ColumnRef(None, "*")))
            elif self.peek().type in ("COUNT","SUM","AVG","MIN","MAX"):
                fname = self.advance().type
                self.expect("(")
                if self.check("*"):
                    self.advance()
                    arg = ColumnRef(None, "*")
                else:
                    arg = self.parse_column_ref()
                self.expect(")")
                alias = None
                if self.check("AS"):
                    self.advance(); alias = self.parse_alias()
                cols.append(SelectCol(FuncCall(fname, arg), alias))
            else:
                ref = self.parse_column_ref()
                alias = None
                if self.check("AS"):
                    self.advance(); alias = self.parse_alias()
                cols.append(SelectCol(ref, alias))
            if self.check(","):
                self.advance(); continue
            break
        return cols

    def parse_alias(self):
        tok = self.advance()
        if tok.type == "IDENT":
            return tok.value
        # allow keyword tokens to double as alias names (common in real SQL)
        if tok.value and isinstance(tok.value, str):
            return tok.value.lower()
        raise SyntaxError(f"Expected alias name, got {tok.type}")

    def parse_column_ref(self):
        name = self.expect("IDENT").value
        if self.check("."):
            self.advance()
            col = self.expect("IDENT").value
            return ColumnRef(name, col)
        return ColumnRef(None, name)

    def parse_update(self):
        self.expect("UPDATE")
        table = self.expect("IDENT").value
        self.expect("SET")
        assignments = []
        while True:
            col = self.expect("IDENT").value
            self.expect("=")
            val = self.parse_literal()
            assignments.append((col, val))
            if self.check(","): self.advance(); continue
            break
        where = None
        if self.check("WHERE"):
            self.advance()
            where = self.parse_expr()
        return Update(table, assignments, where)

    def parse_delete(self):
        self.expect("DELETE"); self.expect("FROM")
        table = self.expect("IDENT").value
        where = None
        if self.check("WHERE"):
            self.advance()
            where = self.parse_expr()
        return Delete(table, where)

    # --------------------------------------------------- expression parsing
    # precedence: OR < AND < NOT < comparison < primary
    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.check("OR"):
            self.advance()
            right = self.parse_and()
            left = BinOp("OR", left, right)
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.check("AND"):
            self.advance()
            right = self.parse_not()
            left = BinOp("AND", left, right)
        return left

    def parse_not(self):
        if self.check("NOT"):
            self.advance()
            return UnaryOp("NOT", self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_primary()
        if self.peek().type in ("=","!=","<>","<","<=",">",">="):
            op = self.advance().type
            right = self.parse_primary()
            return BinOp(op, left, right)
        return left

    def parse_primary(self):
        tok = self.peek()
        if tok.type == "(":
            self.advance()
            expr = self.parse_expr()
            self.expect(")")
            return expr
        if tok.type == "NUMBER":
            self.advance(); return Literal(tok.value)
        if tok.type == "STRING":
            self.advance(); return Literal(tok.value)
        if tok.type == "IDENT":
            return self.parse_column_ref()
        raise SyntaxError(f"Unexpected token in expression: {tok.type}")


def parse_sql(sql):
    tokens = tokenize(sql)
    parser = Parser(tokens)
    stmt = parser.parse_statement()
    if not parser.check("EOF"):
        raise SyntaxError(f"Trailing tokens after statement: {parser.peek()}")
    return stmt
