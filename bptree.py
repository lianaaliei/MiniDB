"""
bptree.py — A real B+ Tree, implemented from scratch.

This is the same family of data structure that powers indexes in SQLite,
PostgreSQL, and MySQL's InnoDB. Properties maintained:
  - All leaves at the same depth (perfectly balanced, always)
  - Internal nodes hold only routing keys; all actual (key, value) pairs
    live in leaves
  - Leaves are linked left-to-right, so a range scan ("WHERE id BETWEEN
    x AND y") never has to revisit internal nodes — just walk the
    leaf chain
  - Insertion that overflows a node splits it and pushes a separator key
    up to the parent, recursively, growing the tree upward from the root
    when necessary

Deletion here uses tombstone marking (mark-and-skip) rather than full
node merging/rebalancing. This is a deliberate, common simplification
(several real embedded stores do the same and compact later) — full
B+ tree deletion with borrowing/merging is a separate, large piece of
complexity that doesn't change what this data structure teaches.
"""

import bisect


class BPlusLeaf:
    __slots__ = ("keys", "values", "next", "tombstones")

    def __init__(self):
        self.keys = []
        self.values = []   # parallel list: values[i] corresponds to keys[i]
        self.next = None   # link to next leaf (for range scans)
        self.tombstones = set()  # indices marked deleted

    def is_leaf(self):
        return True


class BPlusInternal:
    __slots__ = ("keys", "children")
