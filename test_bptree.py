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


def test_delete(n=2000, order=6, seed=4):
    random.seed(seed)
    keys = list(range(n))
    random.shuffle(keys)
    tree = BPlusTree(order=order)
    for k in keys:
        tree.insert(k, k)

    to_delete = set(random.sample(range(n), n//3))
    for k in to_delete:
        ok = tree.delete(k)
        assert ok, f"delete({k}) should succeed"
    assert len(tree) == n - len(to_delete)

    for k in range(n):
        got = tree.get(k)
        if k in to_delete:
            assert got is None, f"deleted key {k} should return None, got {got}"
        else:
            assert got == k, f"surviving key {k} should still be present"

    remaining_scan = [k for k, v in tree.scan_all()]
    expected_remaining = sorted(set(range(n)) - to_delete)
    assert remaining_scan == expected_remaining, "range scan after delete should skip tombstones"

    assert tree.delete(-999) is False, "deleting nonexistent key should return False"
    print(f"  [PASS] delete n={n}, deleted={len(to_delete)}, remaining scan correct, tombstones skipped")


def test_various_orders(n=1500):
    for order in [4, 5, 8, 16, 32, 100]:
        random.seed(order)
        keys = list(range(n))
        random.shuffle(keys)
        tree = BPlusTree(order=order)
        for k in keys:
            tree.insert(k, k*2)
        scan = [k for k, v in tree.scan_all()]
        assert scan == list(range(n)), f"order={order} scan failed"
        for k in range(0, n, 97):
            assert tree.get(k) == k*2
        print(f"  [PASS] order={order:4d}  height={tree.height()}  n={n}")


def test_string_keys():
    tree = BPlusTree(order=8)
    words = ["banana","apple","cherry","date","fig","grape","kiwi","lemon",
             "mango","nectarine","orange","peach","quince","raspberry"]
    for i, w in enumerate(words):
        tree.insert(w, i)
    scan = [k for k,v in tree.scan_all()]
    assert scan == sorted(words), "string keys should scan in lexical order"
    assert tree.get("mango") == words.index("mango")
    got = [k for k,v in tree.range_scan("date","mango")]
    expected = [w for w in sorted(words) if "date" <= w <= "mango"]
    assert got == expected
    print(f"  [PASS] string keys, lexical ordering and range scan correct")


def test_duplicate_insert_order_independence():
    """Insert the same key set in many different random orders; the
    resulting sorted scan must always be identical."""
    n = 800
    base_keys = list(range(n))
    reference = None
    for trial in range(6):
        random.seed(100+trial)
        keys = base_keys[:]
        random.shuffle(keys)
        tree = BPlusTree(order=6+trial)
        for k in keys:
            tree.insert(k, k)
        scan = [k for k,v in tree.scan_all()]
        if reference is None:
            reference = scan
        else:
            assert scan == reference, f"trial {trial} produced different scan order"
    print(f"  [PASS] insertion-order independence across 6 trials confirmed")


if __name__ == "__main__":
    print("Running B+ tree correctness test suite...")
    test_insert_and_get()
    test_range_scan()
    test_updates()
    test_delete()
    test_various_orders()
    test_string_keys()
    test_duplicate_insert_order_independence()
    print("\nALL B+ TREE TESTS PASSED.")
