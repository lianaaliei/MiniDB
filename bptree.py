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

    def __init__(self):
        self.keys = []       # separator keys, len(children) == len(keys)+1
        self.children = []

    def is_leaf(self):
        return False


class BPlusTree:
    """A B+ tree mapping key -> value (value is typically a row id or the
    row itself). `order` = max children per internal node."""

    def __init__(self, order=64):
        assert order >= 4
        self.order = order
        self.root = BPlusLeaf()
        self.size = 0

    # ---------------------------------------------------------------- search
    def _find_leaf(self, key):
        node = self.root
        while not node.is_leaf():
            i = bisect.bisect_right(node.keys, key)
            node = node.children[i]
        return node

    def get(self, key):
        leaf = self._find_leaf(key)
        i = bisect.bisect_left(leaf.keys, key)
        if i < len(leaf.keys) and leaf.keys[i] == key and i not in leaf.tombstones:
            return leaf.values[i]
        return None

    def range_scan(self, lo=None, hi=None):
        """Yield (key, value) for lo <= key <= hi (either bound optional),
        walking the leaf linked list — O(log n) to find start, O(k) to
        stream k results, no re-descent of internal nodes."""
        leaf = self.root
        while not leaf.is_leaf():
            i = 0 if lo is None else bisect.bisect_right(leaf.keys, lo)
            leaf = leaf.children[i]
        while leaf is not None:
            for i, k in enumerate(leaf.keys):
                if i in leaf.tombstones:
                    continue
                if lo is not None and k < lo:
                    continue
                if hi is not None and k > hi:
                    return
                yield k, leaf.values[i]
            leaf = leaf.next
