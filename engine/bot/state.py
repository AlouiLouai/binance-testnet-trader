"""SQLite state: order intents are saved before sending; each fill is applied exactly once."""
import json
import sqlite3


class State:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS orders(
          cid TEXT PRIMARY KEY, ledger TEXT, symbol TEXT, purpose TEXT, candle TEXT, qty TEXT,
          stop TEXT, created REAL, order_id INTEGER, status TEXT, applied INTEGER DEFAULT 0,
          filled TEXT, quote TEXT);
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);""")
        if "finished" not in {r["name"] for r in self.db.execute("PRAGMA table_info(orders)")}:
            self.db.execute("ALTER TABLE orders ADD COLUMN finished REAL")

    def get(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))

    def orders(self, where="1", *args):
        return [dict(r) for r in self.db.execute(f"SELECT * FROM orders WHERE {where} ORDER BY created, rowid", args)]

    def add(self, **row):
        self.db.execute(f"INSERT INTO orders({','.join(row)}) VALUES({','.join('?' * len(row))})",
                        list(row.values()))

    def update(self, cid, **row):
        self.db.execute(f"UPDATE orders SET {','.join(k + '=?' for k in row)} WHERE cid=?", [*row.values(), cid])

    def atomically(self, fn):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            fn()
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
