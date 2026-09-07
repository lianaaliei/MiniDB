"""
Cross-validation tests: for every SQL query run through the engine, an
equivalent computation is done in plain Python (lists/dicts, no SQL) over
the same source data, and the two results must match exactly. This is the
same testing strategy used for the B+ tree — trust nothing, verify against
an independent ground truth.
"""
import random
from db import Database


def setup_db(n_users=500, n_orders=1500, seed=42):
    random.seed(seed)
    db = Database()
    db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT, age INT, city TEXT)")
    db.execute("CREATE TABLE orders (id INT PRIMARY KEY, user_id INT, amount REAL, status TEXT)")

    cities = ["Tehran","Shiraz","Isfahan","Mashhad","Tabriz"]
    names = [f"user{i}" for i in range(n_users)]
    users_ref = []
    for i in range(n_users):
        age = random.randint(18, 70)
        city = random.choice(cities)
        db.execute(f"INSERT INTO users (id, name, age, city) VALUES ({i}, '{names[i]}', {age}, '{city}')")
        users_ref.append({"id": i, "name": names[i], "age": age, "city": city})

    statuses = ["pending","shipped","delivered","cancelled"]
    orders_ref = []
    for i in range(n_orders):
        uid = random.randint(0, n_users-1)
        amount = round(random.uniform(5, 500), 2)
        status = random.choice(statuses)
        db.execute(f"INSERT INTO orders (id, user_id, amount, status) VALUES ({i}, {uid}, {amount}, '{status}')")
        orders_ref.append({"id": i, "user_id": uid, "amount": amount, "status": status})

    return db, users_ref, orders_ref


def test_full_scan_and_count(db, users_ref):
    got = db.execute("SELECT * FROM users")
    assert len(got) == len(users_ref), f"count mismatch {len(got)} vs {len(users_ref)}"
    got_sorted = sorted(got, key=lambda r: r["id"])
    ref_sorted = sorted(users_ref, key=lambda r: r["id"])
    for g, r in zip(got_sorted, ref_sorted):
        assert g == r, f"row mismatch: {g} vs {r}"
    print(f"  [PASS] full scan SELECT * FROM users  ({len(got)} rows, all fields match)")


def test_where_equality_pk(db, users_ref):
    target_id = 137
    got = db.execute(f"SELECT * FROM users WHERE id = {target_id}")
    ref = [r for r in users_ref if r["id"] == target_id]
    assert got == ref, f"{got} != {ref}"
    print(f"  [PASS] WHERE id = {target_id} (primary key point lookup via B+ tree index)")


def test_where_range_pk(db, users_ref):
    lo, hi = 50, 120
    got = db.execute(f"SELECT * FROM users WHERE id >= {lo} AND id <= {hi}")
    ref = sorted([r for r in users_ref if lo <= r["id"] <= hi], key=lambda r: r["id"])
    got_sorted = sorted(got, key=lambda r: r["id"])
    assert got_sorted == ref, f"range mismatch: got {len(got_sorted)} expected {len(ref)}"
    print(f"  [PASS] WHERE id BETWEEN {lo} AND {hi} (B+ tree range scan), {len(ref)} rows")


def test_where_non_indexed(db, users_ref):
    got = db.execute("SELECT * FROM users WHERE age > 60 AND city = 'Tehran'")
    ref = sorted([r for r in users_ref if r["age"] > 60 and r["city"] == "Tehran"], key=lambda r: r["id"])
    got_sorted = sorted(got, key=lambda r: r["id"])
    assert got_sorted == ref, f"mismatch: got {len(got_sorted)} expected {len(ref)}"
    print(f"  [PASS] WHERE age > 60 AND city = 'Tehran' (full scan + filter), {len(ref)} rows")


def test_order_by_limit(db, users_ref):
    got = db.execute("SELECT id, name, age FROM users ORDER BY age DESC LIMIT 5")
    ref = sorted(users_ref, key=lambda r: -r["age"])[:5]
    ref_proj = [{"id": r["id"], "name": r["name"], "age": r["age"]} for r in ref]
    assert got == ref_proj, f"{got} != {ref_proj}"
    print(f"  [PASS] ORDER BY age DESC LIMIT 5 -> {[r['age'] for r in got]}")


def test_group_by_count(db, users_ref):
    got = db.execute("SELECT city, COUNT(*) AS n FROM users GROUP BY city")
    ref = {}
    for r in users_ref:
        ref[r["city"]] = ref.get(r["city"], 0) + 1
    got_map = {r["city"]: r["n"] for r in got}
    assert got_map == ref, f"{got_map} != {ref}"
    print(f"  [PASS] GROUP BY city, COUNT(*) -> {got_map}")


def test_aggregate_functions(db, orders_ref):
    got = db.execute("SELECT SUM(amount) AS total, AVG(amount) AS avg, MIN(amount) AS mn, MAX(amount) AS mx FROM orders")[0]
    amounts = [r["amount"] for r in orders_ref]
    assert abs(got["total"] - sum(amounts)) < 1e-6, f"{got['total']} != {sum(amounts)}"
    assert abs(got["avg"] - sum(amounts)/len(amounts)) < 1e-6
    assert abs(got["mn"] - min(amounts)) < 1e-6
    assert abs(got["mx"] - max(amounts)) < 1e-6
    print(f"  [PASS] SUM/AVG/MIN/MAX(amount) -> total={got['total']:.2f} avg={got['avg']:.2f} min={got['mn']} max={got['mx']}")


def test_group_by_aggregate(db, orders_ref):
    got = db.execute("SELECT status, COUNT(*) AS n, SUM(amount) AS total FROM orders GROUP BY status")
    ref = {}
    for r in orders_ref:
        s = r["status"]
        if s not in ref: ref[s] = {"n": 0, "total": 0.0}
        ref[s]["n"] += 1
        ref[s]["total"] += r["amount"]
    for row in got:
        s = row["status"]
        assert row["n"] == ref[s]["n"], f"count mismatch for {s}"
        assert abs(row["total"] - ref[s]["total"]) < 1e-6, f"sum mismatch for {s}"
    assert len(got) == len(ref)
    print(f"  [PASS] GROUP BY status, COUNT(*), SUM(amount) -> {len(got)} groups, all match")


def test_join(db, users_ref, orders_ref):
    got = db.execute(
        "SELECT users.name, orders.amount FROM users JOIN orders ON users.id = orders.user_id "
        "WHERE orders.status = 'delivered' LIMIT 100000"
    )
    users_by_id = {u["id"]: u for u in users_ref}
    ref = []
    for o in orders_ref:
        if o["status"] == "delivered":
            u = users_by_id[o["user_id"]]
            ref.append({"name": u["name"], "amount": o["amount"]})
    got_sorted = sorted(got, key=lambda r: (r["name"], r["amount"]))
    ref_sorted = sorted(ref, key=lambda r: (r["name"], r["amount"]))
    assert got_sorted == ref_sorted, f"join mismatch: got {len(got_sorted)} expected {len(ref_sorted)}"
    print(f"  [PASS] JOIN users/orders WHERE status='delivered' -> {len(got)} rows match reference nested-loop join")


def test_update(db, users_ref):
    db.execute("UPDATE users SET age = 99 WHERE id = 5")
    got = db.execute("SELECT age FROM users WHERE id = 5")[0]
    assert got["age"] == 99, got
    print(f"  [PASS] UPDATE users SET age=99 WHERE id=5 -> confirmed age is now 99")


def test_delete(db):
    before = len(db.execute("SELECT * FROM users"))
    n = db.execute("DELETE FROM users WHERE id = 5")
    after = len(db.execute("SELECT * FROM users"))
    assert n == 1 and after == before - 1, f"before={before} after={after} n={n}"
    got = db.execute("SELECT * FROM users WHERE id = 5")
    assert got == [], f"deleted row should not be found, got {got}"
    print(f"  [PASS] DELETE FROM users WHERE id=5 -> row count {before} -> {after}, lookup confirms gone")


def test_persistence(tmp_path="test_persist.db"):
    db = Database()
    db.execute("CREATE TABLE t (id INT PRIMARY KEY, val TEXT, score REAL)")
    for i in range(200):
        db.execute(f"INSERT INTO t (id, val, score) VALUES ({i}, 'item{i}', {i*1.5})")
    db.execute("DELETE FROM t WHERE id = 7")
    db.execute("UPDATE t SET val = 'CHANGED' WHERE id = 42")

    db.save(tmp_path)
    del db

    reloaded = Database.load(tmp_path)
    rows = reloaded.execute("SELECT * FROM t ORDER BY id ASC")
    assert len(rows) == 199, f"expected 199 rows after delete, got {len(rows)}"
    ids = [r["id"] for r in rows]
    assert 7 not in ids, "deleted row survived persistence!"
    changed = reloaded.execute("SELECT val FROM t WHERE id = 42")[0]
    assert changed["val"] == "CHANGED", changed
    r99 = reloaded.execute("SELECT * FROM t WHERE id = 99")[0]
    assert r99["score"] == 99*1.5

    import os
    os.remove(tmp_path)
    print(f"  [PASS] save() -> close -> load() round trip: {len(rows)} rows, delete/update both survived disk persistence")


def test_index_speedup_benchmark(db, n_users):
    import time
    trials = 400
    t0 = time.perf_counter()
    for i in range(trials):
        db.execute(f"SELECT * FROM users WHERE id = {i % n_users}")
    indexed_time = time.perf_counter() - t0

    # force a full scan by using a non-indexed-recognizable condition
    t0 = time.perf_counter()
    for i in range(trials):
        db.execute(f"SELECT * FROM users WHERE id = {i % n_users} OR 1=0")
    scan_time = time.perf_counter() - t0

    print(f"  [INFO] {trials} point lookups via B+ tree index: {indexed_time*1000:.1f}ms")
    print(f"  [INFO] {trials} equivalent full table scans:    {scan_time*1000:.1f}ms")
    print(f"  [INFO] index speedup: {scan_time/indexed_time:.1f}x")


if __name__ == "__main__":
    print("Setting up test database (500 users, 1500 orders)...")
    db, users_ref, orders_ref = setup_db()
    print("\nRunning cross-validated query tests...")
    test_full_scan_and_count(db, users_ref)
    test_where_equality_pk(db, users_ref)
    test_where_range_pk(db, users_ref)
    test_where_non_indexed(db, users_ref)
    test_order_by_limit(db, users_ref)
    test_group_by_count(db, users_ref)
    test_aggregate_functions(db, orders_ref)
    test_group_by_aggregate(db, orders_ref)
    test_join(db, users_ref, orders_ref)
    test_update(db, users_ref)
    test_delete(db)
    test_persistence()
    print("\nBenchmarking index scan vs full table scan...")
    test_index_speedup_benchmark(db, 500)
    print("\nALL DATABASE TESTS PASSED.")
