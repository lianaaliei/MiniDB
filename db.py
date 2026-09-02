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


class Database:
    def __init__(self):
        self.tables = {}

    # ------------------------------------------------------------ execute
    def execute(self, sql):
        stmt = parse_sql(sql)
        if isinstance(stmt, CreateTable):
            return self._exec_create(stmt)
        if isinstance(stmt, Insert):
            return self._exec_insert(stmt)
        if isinstance(stmt, Select):
            return self._exec_select(stmt)
        if isinstance(stmt, Update):
            return self._exec_update(stmt)
        if isinstance(stmt, Delete):
            return self._exec_delete(stmt)
        raise ValueError(f"Cannot execute {type(stmt)}")

    def _exec_create(self, stmt):
        self.tables[stmt.name] = Table(stmt.name, stmt.columns)
        return f"Table '{stmt.name}' created."

    def _exec_insert(self, stmt):
        table = self.tables[stmt.table]
        cols = stmt.columns or table.col_names()
        if len(cols) != len(stmt.values):
            raise ValueError("column/value count mismatch")
        row = dict(zip(cols, stmt.values))
        for c in table.col_names():
            row.setdefault(c, None)
        pk_val = row[table.pk] if table.pk else table._auto_id
        if not table.pk:
            table._auto_id += 1
        table.tree.insert(pk_val, row)
        return 1

    # -------------------------------------------------------- select path
    def _exec_select(self, stmt):
        table = self.tables[stmt.table]
        rows = self._get_rows_using_index(table, stmt.where)

        if stmt.join:
            jname, on_expr = stmt.join
            jtable = self.tables[jname]
            joined = []
            for r in rows:
                for jr in jtable.tree.scan_all():
                    jrow = jr[1]
                    combined = _NamespacedRow(stmt.table, r, jname, jrow)
                    if _eval_expr(on_expr, combined):
                        joined.append(combined)
            rows = joined
        else:
            rows = [_NamespacedRow(stmt.table, r, None, None) for r in rows]

        if stmt.where:
            rows = [r for r in rows if _eval_expr(stmt.where, r)]

        if stmt.group_by:
            groups = {}
            for r in rows:
                key = tuple(r.get(g) for g in stmt.group_by)
                groups.setdefault(key, []).append(r)
            result = []
            for key, grp in groups.items():
                out = {}
                for gcol, val in zip(stmt.group_by, key):
                    out[gcol] = val
                for sc in stmt.columns:
                    if isinstance(sc.expr, FuncCall):
                        out[sc.alias or f"{sc.expr.name}({_colname(sc.expr.arg)})"] = _agg(sc.expr, grp)
                result.append(out)
            rows_out = result
        else:
            any_agg = any(isinstance(sc.expr, FuncCall) for sc in stmt.columns)
            if any_agg:
                out = {}
                for sc in stmt.columns:
                    if isinstance(sc.expr, FuncCall):
                        out[sc.alias or f"{sc.expr.name}({_colname(sc.expr.arg)})"] = _agg(sc.expr, rows)
                    else:
                        out[sc.alias or _colname(sc.expr)] = None
                rows_out = [out]
            else:
                rows_out = []
                for r in rows:
                    out = {}
                    for sc in stmt.columns:
                        if isinstance(sc.expr, ColumnRef) and sc.expr.name == "*":
                            out.update(r.flatten())
                        else:
                            out[sc.alias or _colname(sc.expr)] = _eval_expr(sc.expr, r)
                    rows_out.append(out)

        if stmt.order_by:
            col, direction = stmt.order_by
            rows_out.sort(key=lambda r: (r.get(col) is None, r.get(col)),
                           reverse=(direction == "DESC"))

        if stmt.limit is not None:
            rows_out = rows_out[:int(stmt.limit)]

        return rows_out

    def _get_rows_using_index(self, table, where):
        """If WHERE is a simple comparison directly on the primary key,
        use the B+ tree for an index scan (point lookup or range) instead
        of a full table scan."""
        if where is not None and table.pk:
            simple = _extract_pk_condition(where, table.pk)
            if simple is not None:
                kind, lo, hi = simple
                if kind == "eq":
                    v = table.tree.get(lo)
                    return [v] if v is not None else []
                if kind == "range":
                    return [v for k, v in table.tree.range_scan(lo, hi)]
        return [v for k, v in table.tree.scan_all()]

    def _exec_update(self, stmt):
        table = self.tables[stmt.table]
        count = 0
        for k, row in list(table.tree.scan_all()):
            ns = _NamespacedRow(stmt.table, row, None, None)
            if stmt.where is None or _eval_expr(stmt.where, ns):
                new_row = dict(row)
                for col, val in stmt.assignments:
                    new_row[col] = val
                table.tree.insert(k, new_row)
                count += 1
        return count

    def _exec_delete(self, stmt):
        table = self.tables[stmt.table]
        to_delete = []
        for k, row in table.tree.scan_all():
            ns = _NamespacedRow(stmt.table, row, None, None)
            if stmt.where is None or _eval_expr(stmt.where, ns):
                to_delete.append(k)
        for k in to_delete:
            table.tree.delete(k)
        return len(to_delete)

    # --------------------------------------------------------- persistence
    def save(self, path):
        with open(path, "wb") as f:
            f.write(MAGIC)
            f.write(struct.pack("<I", len(self.tables)))
            for tname, table in self.tables.items():
                _write_str(f, tname)
                f.write(struct.pack("<I", len(table.columns)))
                for cname, ctype, is_pk in table.columns:
                    _write_str(f, cname)
                    _write_str(f, ctype)
                    f.write(struct.pack("<B", 1 if is_pk else 0))
                rows = list(table.tree.scan_all())
                f.write(struct.pack("<I", len(rows)))
                for k, row in rows:
                    f.write(struct.pack("<I", len(table.columns)))
                    for cname, ctype, _ in table.columns:
                        _write_value(f, row.get(cname), ctype)

    @staticmethod
    def load(path):
        db = Database()
        with open(path, "rb") as f:
            magic = f.read(len(MAGIC))
            if magic != MAGIC:
                raise ValueError("Not a valid minidb file")
            (n_tables,) = struct.unpack("<I", f.read(4))
            for _ in range(n_tables):
                tname = _read_str(f)
                (n_cols,) = struct.unpack("<I", f.read(4))
                columns = []
                for _ in range(n_cols):
                    cname = _read_str(f)
                    ctype = _read_str(f)
                    (is_pk,) = struct.unpack("<B", f.read(1))
                    columns.append((cname, ctype, bool(is_pk)))
                table = Table(tname, columns)
                (n_rows,) = struct.unpack("<I", f.read(4))
                for _ in range(n_rows):
                    (n_vals,) = struct.unpack("<I", f.read(4))
                    row = {}
                    for cname, ctype, _pk in columns:
                        row[cname] = _read_value(f, ctype)
                    pk_val = row[table.pk] if table.pk else table._auto_id
                    if not table.pk:
                        table._auto_id += 1
                    table.tree.insert(pk_val, row)
                db.tables[tname] = table
        return db


# --------------------------------------------------------------- row types
class _NamespacedRow:
    """Wraps one or two underlying rows (for joins) so column references
    like `orders.user_id` or bare `user_id` both resolve correctly."""
    def __init__(self, t1name, row1, t2name, row2):
        self.t1name, self.row1 = t1name, row1
        self.t2name, self.row2 = t2name, row2

    def get(self, name, table=None):
        if table:
            if table == self.t1name: return self.row1.get(name)
            if table == self.t2name and self.row2 is not None: return self.row2.get(name)
            return None
        if name in self.row1: return self.row1[name]
        if self.row2 is not None and name in self.row2: return self.row2[name]
        return None

    def flatten(self):
        out = dict(self.row1)
        if self.row2 is not None:
            out.update(self.row2)
        return out


# ---------------------------------------------------------- expression eval
def _colname(expr):
    if isinstance(expr, ColumnRef):
        return expr.name
    return "expr"

def _eval_expr(node, row):
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, ColumnRef):
        return row.get(node.name, node.table)
    if isinstance(node, UnaryOp):
        val = _eval_expr(node.operand, row)
        if node.op == "NOT": return not val
        raise ValueError(node.op)
    if isinstance(node, BinOp):
        if node.op == "AND":
            return bool(_eval_expr(node.left, row)) and bool(_eval_expr(node.right, row))
        if node.op == "OR":
            return bool(_eval_expr(node.left, row)) or bool(_eval_expr(node.right, row))
        l = _eval_expr(node.left, row)
        r = _eval_expr(node.right, row)
        if node.op == "=": return l == r
        if node.op in ("!=", "<>"): return l != r
        if node.op == "<": return l is not None and r is not None and l < r
        if node.op == "<=": return l is not None and r is not None and l <= r
        if node.op == ">": return l is not None and r is not None and l > r
        if node.op == ">=": return l is not None and r is not None and l >= r
        raise ValueError(node.op)
    raise ValueError(f"cannot evaluate {node}")


def _agg(func, rows):
    name = func.name
    if name == "COUNT":
        if isinstance(func.arg, ColumnRef) and func.arg.name == "*":
            return len(rows)
        return sum(1 for r in rows if _eval_expr(func.arg, r) is not None)
    vals = [_eval_expr(func.arg, r) for r in rows]
    vals = [v for v in vals if v is not None]
    if not vals: return None
    if name == "SUM": return sum(vals)
    if name == "AVG": return sum(vals) / len(vals)
    if name == "MIN": return min(vals)
    if name == "MAX": return max(vals)
    raise ValueError(name)


def _extract_pk_condition(where, pk_name):
    """Recognize `pk = X`, `pk > X` (etc, combinable via AND into a range),
    or a lone comparison, and return ('eq', v, v) / ('range', lo, hi) / None."""
    def is_pk_ref(node):
        return isinstance(node, ColumnRef) and node.name == pk_name

    def single(node):
        if isinstance(node, BinOp) and node.op in ("=","<","<=",">",">="):
            if is_pk_ref(node.left) and isinstance(node.right, Literal):
                return node.op, node.right.value
            if is_pk_ref(node.right) and isinstance(node.left, Literal):
                flip = {"<":">", "<=":">=", ">":"<", ">=":"<="}
                op = flip.get(node.op, node.op)
                return op, node.left.value
        return None

    direct = single(where)
    if direct:
        op, val = direct
        if op == "=": return ("eq", val, val)
        if op in (">", ">="): return ("range", val, None)
        if op in ("<", "<="): return ("range", None, val)

    if isinstance(where, BinOp) and where.op == "AND":
        l = single(where.left)
        r = single(where.right)
        if l and r:
            lo = hi = None
            for op, val in (l, r):
                if op in (">", ">="): lo = val
                if op in ("<", "<="): hi = val
            if lo is not None or hi is not None:
                return ("range", lo, hi)
    return None


# ------------------------------------------------------------- byte i/o
def _write_str(f, s):
    b = s.encode("utf-8")
    f.write(struct.pack("<H", len(b)))
    f.write(b)

def _read_str(f):
    (n,) = struct.unpack("<H", f.read(2))
    return f.read(n).decode("utf-8")

def _write_value(f, val, ctype):
    if val is None:
        f.write(struct.pack("<B", 0))
        return
    f.write(struct.pack("<B", 1))
    if ctype in ("INT", "INTEGER"):
        f.write(struct.pack("<q", int(val)))
    elif ctype == "REAL":
        f.write(struct.pack("<d", float(val)))
    else:  # TEXT
        _write_str(f, str(val))

def _read_value(f, ctype):
    (present,) = struct.unpack("<B", f.read(1))
    if not present:
        return None
    if ctype in ("INT", "INTEGER"):
        return struct.unpack("<q", f.read(8))[0]
    if ctype == "REAL":
        return struct.unpack("<d", f.read(8))[0]
    return _read_str(f)
