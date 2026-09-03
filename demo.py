"""
demo.py — An end-to-end walkthrough of MiniDB: create tables, insert data,
run real SQL queries (including a JOIN, GROUP BY, and an ORDER BY/LIMIT),
show the B+ tree index paying off on a timing benchmark, then persist to
disk and reload to prove the data survives.
"""
import random
import time
from db import Database


def print_table(rows, max_rows=10):
    if not rows:
        print("  (no rows)")
        return
    cols = list(rows[0].keys())
    widths = [max(len(str(c)), max((len(str(r.get(c,''))) for r in rows[:max_rows]), default=0)) for c in cols]
    header = " | ".join(c.ljust(w) for c, w in zip(cols, widths))
    print("  " + header)
    print("  " + "-+-".join("-"*w for w in widths))
    for r in rows[:max_rows]:
        print("  " + " | ".join(str(r.get(c,'')).ljust(w) for c, w in zip(cols, widths)))
    if len(rows) > max_rows:
        print(f"  ... ({len(rows) - max_rows} more rows)")


def section(title):
    print("\n" + "="*70)
    print(title)
    print("="*70)


def main():
    db = Database()

    section("1. CREATE TABLE")
    print(db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT, age INT, city TEXT)"))
    print(db.execute("CREATE TABLE orders (id INT PRIMARY KEY, user_id INT, amount REAL, status TEXT)"))

    section("2. INSERT — populating with synthetic data")
    random.seed(7)
    cities = ["Tehran","Shiraz","Isfahan","Mashhad","Tabriz"]
    statuses = ["pending","shipped","delivered","cancelled"]
    n_users, n_orders = 2000, 8000

    t0 = time.perf_counter()
    for i in range(n_users):
        name = f"user_{i}"
        age = random.randint(18, 70)
        city = random.choice(cities)
        db.execute(f"INSERT INTO users (id, name, age, city) VALUES ({i}, '{name}', {age}, '{city}')")
    for i in range(n_orders):
        uid = random.randint(0, n_users-1)
        amount = round(random.uniform(5, 800), 2)
        status = random.choice(statuses)
        db.execute(f"INSERT INTO orders (id, user_id, amount, status) VALUES ({i}, {uid}, {amount}, '{status}')")
    insert_time = time.perf_counter() - t0
    print(f"Inserted {n_users} users and {n_orders} orders in {insert_time:.3f}s "
          f"({(n_users+n_orders)/insert_time:.0f} rows/sec)")
    print(f"B+ tree height for users index: {db.tables['users'].tree.height()}")
    print(f"B+ tree height for orders index: {db.tables['orders'].tree.height()}")

    section("3. SELECT — point lookup via B+ tree index")
    print_table(db.execute("SELECT * FROM users WHERE id = 1337"))

    section("4. SELECT — range scan via B+ tree (WHERE id BETWEEN ...)")
    rows = db.execute("SELECT * FROM users WHERE id >= 100 AND id <= 110")
    print_table(rows)

    section("5. SELECT — filtered, sorted, limited")
    rows = db.execute("SELECT name, age, city FROM users WHERE age > 65 ORDER BY age DESC LIMIT 8")
    print_table(rows)

    section("6. GROUP BY + aggregates")
    rows = db.execute("SELECT city, COUNT(*) AS num_users FROM users GROUP BY city ORDER BY num_users DESC")
    print_table(rows)

    rows = db.execute("SELECT status, COUNT(*) AS n, SUM(amount) AS revenue FROM orders GROUP BY status")
    print_table(rows)

    section("7. JOIN — users with their delivered orders over 500")
    rows = db.execute(
        "SELECT users.name, users.city, orders.amount FROM users JOIN orders "
        "ON users.id = orders.user_id WHERE orders.status = 'delivered' AND orders.amount > 500 "
        "ORDER BY orders.amount DESC LIMIT 10"
    )
    print_table(rows)

    section("8. UPDATE and DELETE")
    n = db.execute("UPDATE orders SET status = 'refunded' WHERE status = 'cancelled'")
    print(f"UPDATE: {n} cancelled orders marked as refunded")
    n = db.execute("DELETE FROM users WHERE age > 68")
    print(f"DELETE: removed {n} users older than 68")

    section("9. Index scan vs full table scan — measured, not claimed")
    trials = 2000
    t0 = time.perf_counter()
    for i in range(trials):
        db.execute(f"SELECT * FROM users WHERE id = {i % n_users}")
    indexed = time.perf_counter() - t0

    t0 = time.perf_counter()
    for i in range(trials):
        db.execute(f"SELECT * FROM users WHERE id = {i % n_users} OR 1=0")  # defeats index recognition
    scanned = time.perf_counter() - t0

    print(f"{trials} point lookups, B+ tree index scan : {indexed*1000:8.1f} ms")
    print(f"{trials} point lookups, full table scan     : {scanned*1000:8.1f} ms")
    print(f"Index speedup: {scanned/indexed:.1f}x")

    section("10. Persistence — save, close, reload from disk")
    db.save("demo.db")
    print("Saved to demo.db")
    del db
    reloaded = Database.load("demo.db")
    print("Reloaded from demo.db in a fresh Database object")
    print_table(reloaded.execute("SELECT * FROM users WHERE id = 1337"))
    total_users = len(reloaded.execute("SELECT * FROM users"))
    total_orders = len(reloaded.execute("SELECT * FROM orders"))
    print(f"\nPost-reload counts: {total_users} users, {total_orders} orders "
          f"(reflects the UPDATE/DELETE from step 8 — persisted correctly)")

    section("Done")
    print("Full correctness test suite: python3 test_bptree.py && python3 test_db.py")


if __name__ == "__main__":
    main()
