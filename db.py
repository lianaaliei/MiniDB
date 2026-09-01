"""
db.py — Storage engine + query executor. This is where the B+ tree and the
SQL parser become an actual queryable database, including binary
persistence to disk (close the process, reopen the file, data is still
there).

Design:
  - Each table has a primary-key B+ tree mapping pk_value -> row (a dict).
  - CREATE/INSERT/SELECT/UPDATE/DELETE all execute against these trees.
  - A WHERE clause that is a single equality or range comparison on the
    primary key uses the B+ tree's O(log n) lookup / range_scan directly
    (an "index scan"); anything else falls back to a full table scan with
    the same expression evaluator. Both paths are exercised and benchmarked
    in the demo, so the speed difference is not asserted, it's measured.
  - Persistence is a simple whole-database binary dump: each table's schema
    plus every live row, written with manual struct packing / length-
    prefixed strings — no pickle, no json, no sqlite3. Reading it back
    rebuilds each B+ tree from scratch by replaying inserts in file order.
"""

import struct
from bptree import BPlusTree
from sql import (parse_sql, Select, CreateTable, Insert, Update, Delete,
                  BinOp, UnaryOp, ColumnRef, Literal, FuncCall)

MAGIC = b"MINIDB01"


class Table:
    def __init__(self, name, columns):
        self.name = name
        self.columns = columns  # list of (name, type, is_pk)
        pk_candidates = [c for c in columns if c[2]]
        self.pk = pk_candidates[0][0] if pk_candidates else None
        self.tree = BPlusTree(order=32)
        self._auto_id = 0

    def col_names(self):
        return [c[0] for c in self.columns]

    def col_type(self, name):
        for c, t, _ in self.columns:
            if c == name:
                return t
        return None
