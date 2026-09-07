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
