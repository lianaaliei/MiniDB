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

