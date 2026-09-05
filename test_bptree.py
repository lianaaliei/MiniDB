"""Exhaustive B+ tree correctness tests, run before anything is built on top
of it. Cross-checks every operation against Python's own dict/sorted list
as ground truth."""
import random
from bptree import BPlusTree


def test_insert_and_get(n=5000, order=8, seed=1):
    random.seed(seed)
    keys = list(range(n))
    random.shuffle(keys)
    tree = BPlusTree(order=order)
    ref = {}
    for k in keys:
        v = f"val-{k}"
        tree.insert(k, v)
        ref[k] = v
    assert len(tree) == n, f"size mismatch: {len(tree)} != {n}"
    for k in range(n):
        got = tree.get(k)
        assert got == ref[k], f"get({k}) = {got}, expected {ref[k]}"
    assert tree.get(-1) is None
    assert tree.get(n+100) is None
    print(f"  [PASS] insert_and_get n={n} order={order}  (tree height={tree.height()})")


def test_range_scan(n=3000, order=6, seed=2):
    random.seed(seed)
    keys = list(range(n))
    random.shuffle(keys)
    tree = BPlusTree(order=order)
    for k in keys:
        tree.insert(k, k*10)

    lo, hi = 137, 2841
    expected = list(range(lo, hi+1))
    got = [k for k, v in tree.range_scan(lo, hi)]
    assert got == expected, f"range scan mismatch: len(got)={len(got)} len(expected)={len(expected)}"
    for k, v in tree.range_scan(lo, hi):
        assert v == k*10

    full = [k for k, v in tree.scan_all()]
    assert full == list(range(n)), "full scan should be exactly sorted 0..n-1"
    print(f"  [PASS] range_scan n={n} order={order}, range [{lo},{hi}] -> {len(got)} results, full scan sorted OK")


def test_updates(n=1000, order=5, seed=3):
    random.seed(seed)
    tree = BPlusTree(order=order)
    for k in range(n):
        tree.insert(k, "original")
    for k in range(0, n, 2):
        tree.insert(k, "updated")
    for k in range(n):
        expect = "updated" if k % 2 == 0 else "original"
        got = tree.get(k)
        assert got == expect, f"update check failed at {k}: {got} != {expect}"
    assert len(tree) == n, "size should not change on overwrite"
    print(f"  [PASS] updates (overwrite existing keys) n={n}")
