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

    def scan_all(self):
        yield from self.range_scan(None, None)

    # ------------------------------------------------------------- mutation
    def insert(self, key, value):
        leaf = self._find_leaf(key)
        i = bisect.bisect_left(leaf.keys, key)
        if i < len(leaf.keys) and leaf.keys[i] == key:
            # overwrite existing (un-tombstone if it was deleted)
            leaf.values[i] = value
            leaf.tombstones.discard(i)
            return
        leaf.keys.insert(i, key)
        leaf.values.insert(i, value)
        # shift tombstone indices that are >= i
        leaf.tombstones = {t+1 if t >= i else t for t in leaf.tombstones}
        self.size += 1

        if len(leaf.keys) > self.order - 1:
            self._split_leaf_chain(leaf)

    def delete(self, key):
        leaf = self._find_leaf(key)
        i = bisect.bisect_left(leaf.keys, key)
        if i < len(leaf.keys) and leaf.keys[i] == key and i not in leaf.tombstones:
            leaf.tombstones.add(i)
            self.size -= 1
            return True
        return False

    # -------------------------------------------------------- split logic
    def _split_leaf_chain(self, leaf):
        """Split an overflowing leaf, then propagate a split up through
        ancestors as needed. We re-walk from the root each time to find
        parents (simple, and fine at these tree sizes) rather than keeping
        explicit parent pointers."""
        mid = len(leaf.keys) // 2
        new_leaf = BPlusLeaf()
        new_leaf.keys = leaf.keys[mid:]
        new_leaf.values = leaf.values[mid:]
        new_leaf.tombstones = {t - mid for t in leaf.tombstones if t >= mid}
        leaf.tombstones = {t for t in leaf.tombstones if t < mid}
        leaf.keys = leaf.keys[:mid]
        leaf.values = leaf.values[:mid]
        new_leaf.next = leaf.next
        leaf.next = new_leaf
        separator = new_leaf.keys[0]

        if leaf is self.root:
            new_root = BPlusInternal()
            new_root.keys = [separator]
            new_root.children = [leaf, new_leaf]
            self.root = new_root
            return

        self._insert_into_parent(self.root, leaf, separator, new_leaf)

    def _insert_into_parent(self, node, left_child, separator, right_child):
        """Recursively descend to find `node`'s child == left_child, insert
        the new separator+right_child there, splitting internal nodes as
        needed, all the way up to a new root if necessary."""
        if node.is_leaf():
            return False  # shouldn't happen
        for idx, child in enumerate(node.children):
            if child is left_child:
                node.keys.insert(idx, separator)
                node.children.insert(idx+1, right_child)
                if len(node.children) > self.order:
                    self._split_internal(node)
                return True
            if not child.is_leaf():
                if self._insert_into_parent(child, left_child, separator, right_child):
                    if len(node.children) > self.order:
                        self._split_internal(node)
                    return True
        return False

    def _split_internal(self, node):
        mid = len(node.keys) // 2
        up_key = node.keys[mid]

        new_node = BPlusInternal()
        new_node.keys = node.keys[mid+1:]
        new_node.children = node.children[mid+1:]

        node.keys = node.keys[:mid]
        node.children = node.children[:mid+1]

        if node is self.root:
            new_root = BPlusInternal()
            new_root.keys = [up_key]
            new_root.children = [node, new_node]
            self.root = new_root
            return

        self._insert_into_parent(self.root, node, up_key, new_node)

    # -------------------------------------------------------- diagnostics
    def height(self):
        h = 1
        node = self.root
        while not node.is_leaf():
            h += 1
            node = node.children[0]
        return h

    def __len__(self):
        return self.size
