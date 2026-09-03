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
