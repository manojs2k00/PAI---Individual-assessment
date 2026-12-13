"""The class owns the one SQLite connection. The tables and views are in schema.sql.

  connect / close              open once (foreign keys on), close at the end
  transaction()                every change goes through this: all of it is saved or none
  execute / query_df / scalar  run a query -> cursor / DataFrame / single value
  create_schema / reset_schema build the tables from schema.sql (reset drops them first)
  bulk_load                    insert the cleaned lines in one transaction
  changes                      counter the algorithms check to know when to rebuild the graph
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


class DatabaseManager:
    def __init__(self, db_path=":memory:"):
        self.db_path = str(db_path)
        self._conn = None
        self.changes = 0  # +1 after every saved change

    # Connection

    def connect(self):
        if self._conn is None:
            if self.db_path != ":memory:":
                Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            # isolation_level=None: we open and commit transactions ourselves in transaction()
            self._conn = sqlite3.connect(self.db_path, isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")  # SQLite has these switched off by default
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @contextmanager
    def transaction(self):
        """Use as `with db.transaction() as cur:` - commits at the end, or rolls back on any error."""
        cur = self.connect().cursor()
        cur.execute("BEGIN")
        try:
            yield cur
            cur.execute("COMMIT")
        except BaseException:  
            cur.execute("ROLLBACK")
            raise
        self.changes += 1

    def execute(self, sql, params=()):
        return self.connect().execute(sql, params)

    def query_df(self, sql, params=()):
        """For our own SQL only - SQL typed by the user goes through BasketRepository.run_read_only_query."""
        cur = self.connect().execute(sql, params)
        columns = [d[0] for d in cur.description] if cur.description else []
        return pd.DataFrame([tuple(r) for r in cur.fetchall()], columns=columns)

    def scalar(self, sql, params=()):
        row = self.connect().execute(sql, params).fetchone()
        return None if row is None else row[0]

    # Schema and loading

    def create_schema(self):
        self.connect().executescript(SCHEMA_FILE.read_text(encoding="utf-8"))

    def reset_schema(self):
        """Drop everything and create empty tables again.
        Views go first, and each table before the ones it references."""
        self.connect().executescript("""
            DROP VIEW IF EXISTS v_basket_summary;
            DROP VIEW IF EXISTS v_basket_lines;
            DROP TABLE IF EXISTS basket_items;
            DROP TABLE IF EXISTS transactions;
            DROP TABLE IF EXISTS items;
            DROP TABLE IF EXISTS members;
        """)
        self.create_schema()

    def bulk_load(self, lines):
        """Insert the cleaned lines into the four tables.

        One transaction with executemany is far quicker than committing row by row.
        Transaction ids are handed out in date order (baskets added later just get the next id).
        """
        members = sorted(int(m) for m in lines["member_number"].unique())
        item_names = sorted(lines["item_name"].unique())
        baskets = (lines[["basket_id", "member_number", "txn_date"]]
                   .drop_duplicates("basket_id")
                   .sort_values(["txn_date", "member_number"]))
        basket_to_txn = {}
        txn_rows = []
        for txn_id, (basket_id, member, day) in enumerate(baskets.itertuples(index=False), start=1):
            basket_to_txn[basket_id] = txn_id
            txn_rows.append((txn_id, int(member), day.strftime("%Y-%m-%d")))

        with self.transaction() as cur:
            cur.executemany("INSERT INTO members(member_id) VALUES (?)", [(m,) for m in members])
            cur.executemany("INSERT INTO items(item_name) VALUES (?)", [(i,) for i in item_names])
            item_ids = {r["item_name"]: r["item_id"] for r in cur.execute("SELECT item_id, item_name FROM items")}
            cur.executemany("INSERT INTO transactions(transaction_id, member_id, txn_date) VALUES (?,?,?)",
                            txn_rows)
            line_rows = [(basket_to_txn[b], item_ids[i], int(q))
                         for b, i, q in zip(lines["basket_id"], lines["item_name"], lines["quantity"])]
            cur.executemany("INSERT INTO basket_items(transaction_id, item_id, quantity) VALUES (?,?,?)",
                            line_rows)
        return {"members": len(members), "items": len(item_names),
                "transactions": len(txn_rows), "basket_items": len(line_rows)}

    def copy_to_memory(self):
        """A separate in-memory copy, so the demo and tests can change data without touching the real file."""
        copy = DatabaseManager(":memory:")
        self.connect().backup(copy.connect())
        return copy

    def table_counts(self):
        return {t: int(self.scalar(f"SELECT COUNT(*) FROM {t}"))
                for t in ("members", "items", "transactions", "basket_items")}

    def is_loaded(self):
        try:
            return self.scalar("SELECT COUNT(*) FROM transactions") > 0
        except sqlite3.Error:  # the tables don't exist yet
            return False
