""" Handles all basket-related database operations, including adding, viewing,
searching, updating and deleting baskets and their items. It also includes
a read-only SQL console.

SQL console: run_read_only_query (only allows reading data)

Add: add_basket, add_item_to_basket
View and search: find_basket, get_basket, list_lines, item_exists,
count_baskets, filter_baskets
Update: update_basket_date, update_item_quantity, rename_item
Delete: delete_basket, remove_item_from_basket, delete_member, delete_item

All user inputs are passed into SQL using ? parameters rather than being
added directly to SQL queries. This helps prevent SQL injection.

If something goes wrong that the user can fix, the program shows a clear
error message using BasketError.

"""

import sqlite3
import pandas as pd

from .config import BasketError, parse_date, parse_int, parse_item_name, parse_member_id

# Only these kinds of operation are allowed when the user types their own SQL.
# hasattr: not every Python version has all four names.

READ_ONLY_ACTIONS = {getattr(sqlite3, name) for name in
                     ("SQLITE_SELECT", "SQLITE_READ", "SQLITE_FUNCTION", "SQLITE_RECURSIVE")
                     if hasattr(sqlite3, name)}

# Shown in the SQL console (menu option 6) and written to outputs/ by the demo.

EXAMPLE_QUERIES = {
    "table_row_counts": (
        "Row count of every table",
        """SELECT 'members' AS table_name, COUNT(*) AS rows FROM members
UNION ALL SELECT 'items', COUNT(*) FROM items
UNION ALL SELECT 'transactions', COUNT(*) FROM transactions
UNION ALL SELECT 'basket_items', COUNT(*) FROM basket_items"""),
    "top_items": (
        "Ten most frequently purchased items (number of baskets containing the item)",
        """SELECT i.item_name, COUNT(*) AS baskets, SUM(bi.quantity) AS units
FROM basket_items bi JOIN items i ON i.item_id = bi.item_id
GROUP BY i.item_id ORDER BY baskets DESC, i.item_name LIMIT 10"""),
    "member_history": (
        "Full purchase history of one member (JOIN across three tables)",
        """SELECT t.txn_date, t.basket_ref, i.item_name, bi.quantity
FROM transactions t
JOIN basket_items bi ON bi.transaction_id = t.transaction_id
JOIN items i ON i.item_id = bi.item_id
WHERE t.member_id = 1808 ORDER BY t.txn_date, i.item_name"""),
    "large_baskets_in_range": (
        "Baskets with 6+ distinct items during Q1 2015 (date range + basket size filter)",
        """SELECT basket_ref, txn_date, distinct_items, units, items
FROM v_basket_summary
WHERE txn_date BETWEEN '2015-01-01' AND '2015-03-31' AND distinct_items >= 6
ORDER BY distinct_items DESC, txn_date LIMIT 10"""),
    "monthly_running_total": (
        "Baskets per month with a running total (window function)",
        """SELECT month, baskets, SUM(baskets) OVER (ORDER BY month) AS running_total
FROM (SELECT strftime('%Y-%m', txn_date) AS month, COUNT(*) AS baskets
      FROM transactions GROUP BY month) ORDER BY month LIMIT 12"""),
    "most_active_members": (
        "Ten most active members by number of baskets",
        """SELECT member_id, COUNT(*) AS baskets, MIN(txn_date) AS first_visit, MAX(txn_date) AS last_visit
FROM transactions GROUP BY member_id ORDER BY baskets DESC, member_id LIMIT 10"""),
    "item_pairs": (
        "Ten most common item pairs (self-join on basket_items)",
        """SELECT a.item_name AS item_a, b.item_name AS item_b, COUNT(*) AS baskets_together
FROM basket_items x
JOIN basket_items y ON y.transaction_id = x.transaction_id AND y.item_id > x.item_id
JOIN items a ON a.item_id = x.item_id JOIN items b ON b.item_id = y.item_id
GROUP BY x.item_id, y.item_id ORDER BY baskets_together DESC, item_a, item_b LIMIT 10"""),
    "also_bought_yogurt": (
        "Customers who bought 'yogurt' also bought... (subquery + confidence)",
        """SELECT i.item_name, COUNT(*) AS baskets_together,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM basket_items
                                 WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'yogurt')), 1)
         AS pct_of_yogurt_baskets
FROM basket_items other
JOIN items i ON i.item_id = other.item_id
WHERE other.transaction_id IN (SELECT transaction_id FROM basket_items
                               WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'yogurt'))
  AND i.item_name <> 'yogurt'
GROUP BY i.item_id ORDER BY baskets_together DESC, i.item_name LIMIT 8"""),
    "days_between_visits": (
        "Distribution of days between a member's consecutive baskets (LAG window function)",
        """WITH gaps AS (
  SELECT julianday(txn_date) - julianday(LAG(txn_date) OVER (PARTITION BY member_id ORDER BY txn_date)) AS gap
  FROM transactions)
SELECT CASE WHEN gap <= 30 THEN '1) 1-30 days' WHEN gap <= 90 THEN '2) 31-90 days'
            WHEN gap <= 180 THEN '3) 91-180 days' ELSE '4) over 180 days' END AS gap_band,
       COUNT(*) AS visits
FROM gaps WHERE gap IS NOT NULL GROUP BY gap_band ORDER BY gap_band"""),
    "index_plan_item_search": (
        "Query plan proving the item index is used",
        """EXPLAIN QUERY PLAN SELECT transaction_id FROM basket_items
WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'whole milk')"""),
}

SUMMARY_COLUMNS = "transaction_id, basket_ref, member_id, txn_date, distinct_items, units, items"


class BasketRepository:
    def __init__(self, db):
        self.db = db  # the DatabaseManager that owns the connection

    # SQL typed by the user 

    def run_read_only_query(self, sql, max_rows=1000):
        """Run the user's SQL, reading only. Three checks block any change:
        the authorizer (reads only), query_only mode, and one statement at a time.
        """
        if not sql or not sql.strip():
            raise BasketError("SQL query is empty.")
        conn = self.db.connect()

        def only_reads(action, *_):
            return sqlite3.SQLITE_OK if action in READ_ONLY_ACTIONS else sqlite3.SQLITE_DENY

        conn.execute("PRAGMA query_only = ON")
        conn.set_authorizer(only_reads)
        try:
            cur = conn.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            return pd.DataFrame([tuple(r) for r in cur.fetchmany(max_rows)], columns=columns)
        except sqlite3.Error as exc:
            raise BasketError(f"Query rejected or failed: {exc}") from exc
        finally:  # always unlock again, even if the query failed
            conn.set_authorizer(None)
            conn.execute("PRAGMA query_only = OFF")

    # Create 

    def add_basket(self, member_id, txn_date, items):
        """Create a basket from {item: quantity}; returns its transaction_id. New members and items are added too."""
        member = parse_member_id(member_id)
        day = parse_date(txn_date).isoformat()
        quantities = {}
        for name, qty in items.items():
            name = parse_item_name(name)  # ' TEA ' and 'tea' are the same item, so their quantities add up
            quantities[name] = quantities.get(name, 0) + parse_int(qty, f"Quantity for '{name}'", minimum=1)
        if not quantities:
            raise BasketError("A basket must contain at least one item.")
        try:
            with self.db.transaction() as cur:
                # OR IGNORE: the member / item is only added if it's new
                cur.execute("INSERT OR IGNORE INTO members(member_id) VALUES (?)", (member,))
                cur.execute("INSERT INTO transactions(member_id, txn_date) VALUES (?,?)", (member, day))
                txn_id = cur.lastrowid
                for name, qty in quantities.items():
                    cur.execute("INSERT OR IGNORE INTO items(item_name) VALUES (?)", (name,))
                    cur.execute("INSERT INTO basket_items(transaction_id, item_id, quantity) "
                                "SELECT ?, item_id, ? FROM items WHERE item_name = ?", (txn_id, qty, name))
        except sqlite3.IntegrityError as exc:
            if "transactions.member_id" in str(exc) or "UNIQUE" in str(exc):  # one basket per member per day
                raise BasketError(
                    f"Member {member} already has a basket on {day}; use 'add item to basket' instead.") from exc
            raise BasketError(f"Could not add basket: {exc}") from exc
        return int(txn_id)

    def add_item_to_basket(self, transaction_id, item, quantity=1):
        """Add an item to a basket. If it's already there, its quantity goes up."""
        name = parse_item_name(item)
        qty = parse_int(quantity, "Quantity", minimum=1)
        self._check_basket_exists(transaction_id)
        with self.db.transaction() as cur:
            cur.execute("INSERT OR IGNORE INTO items(item_name) VALUES (?)", (name,))
            cur.execute(
                "INSERT INTO basket_items(transaction_id, item_id, quantity) "
                "SELECT ?, item_id, ? FROM items WHERE item_name = ? "
                "ON CONFLICT(transaction_id, item_id) DO UPDATE SET quantity = quantity + excluded.quantity",
                (transaction_id, qty, name))

    # Read

    def find_basket(self, member_id, txn_date):
        """The member's basket on that date (transaction_id), or None."""
        row = self.db.execute("SELECT transaction_id FROM transactions WHERE member_id = ? AND txn_date = ?",
                           (parse_member_id(member_id), parse_date(txn_date).isoformat())).fetchone()
        return None if row is None else int(row[0])

    def get_basket(self, transaction_id):
        header = self.db.execute(
            "SELECT transaction_id, basket_ref, member_id, txn_date FROM transactions WHERE transaction_id = ?",
            (transaction_id,)).fetchone()
        if header is None:
            raise BasketError(f"No basket with transaction_id {transaction_id}.")
        lines = self.db.query_df("SELECT item_name, quantity FROM v_basket_lines "
                              "WHERE transaction_id = ? ORDER BY item_name", (transaction_id,))
        return {**dict(header), "lines": lines}

    def list_lines(self, limit=20, offset=0):
        return self.db.query_df(
            "SELECT transaction_id, basket_ref, member_id, txn_date, item_name, quantity "
            "FROM v_basket_lines ORDER BY transaction_id, item_name LIMIT ? OFFSET ?", (limit, offset))

    def item_exists(self, item):
        return self.db.scalar("SELECT 1 FROM items WHERE item_name = ?", (parse_item_name(item),)) is not None

    def count_baskets(self):
        return int(self.db.scalar("SELECT COUNT(*) FROM transactions"))

    def filter_baskets(self, member_id=None, item=None, item_exact=False, date=None, date_from=None,
                       date_to=None, min_size=None, max_size=None, month=None, year=None,
                       min_item_frequency=None, max_item_frequency=None, limit=None):
        """Search baskets. Filters left as None are ignored; the rest must all match.

        item: part of a name, e.g. "milk" (exact name if item_exact=True)
        min_size / max_size: number of different items in the basket
        min/max_item_frequency: basket holds an item found in at least / at most N baskets
        """
        # each criterion adds one condition and its value; they're joined with AND at the end

        where, params = [], []
        if member_id is not None:
            where.append("member_id = ?")
            params.append(parse_member_id(member_id))
        if date is not None:
            where.append("txn_date = ?")
            params.append(parse_date(date).isoformat())
        if date_from is not None:
            where.append("txn_date >= ?")
            params.append(parse_date(date_from).isoformat())
        if date_to is not None:
            where.append("txn_date <= ?")
            params.append(parse_date(date_to).isoformat())
        if date_from and date_to and parse_date(date_from) > parse_date(date_to):
            raise BasketError("Start date must not be after end date.")
        if year is not None:
            year = parse_int(year, "Year", 1900, 2100)
            where.append("txn_date BETWEEN ? AND ?")  # a range, so the date index can be used
            params += [f"{year:04d}-01-01", f"{year:04d}-12-31"]
        if month is not None:
            where.append("CAST(strftime('%m', txn_date) AS INTEGER) = ?")
            params.append(parse_int(month, "Month", 1, 12))
        if min_size is not None:
            where.append("distinct_items >= ?")
            params.append(parse_int(min_size, "Minimum size", 1))
        if max_size is not None:
            where.append("distinct_items <= ?")
            params.append(parse_int(max_size, "Maximum size", 1))
        if min_size is not None and max_size is not None and int(min_size) > int(max_size):
            raise BasketError("Minimum basket size must not exceed maximum.")
        if item:
            name = parse_item_name(item)
            baskets_with = ("transaction_id IN (SELECT bi.transaction_id FROM basket_items bi "
                            "JOIN items i ON i.item_id = bi.item_id WHERE ")
            if item_exact:
                where.append(baskets_with + "i.item_name = ?)")
                params.append(name)
            else:
                # escape LIKE's own wildcards so "%" or "_" typed by the user are matched literally
                name = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                where.append(baskets_with + "i.item_name LIKE ? ESCAPE '\\')")
                params.append(f"%{name}%")
        if min_item_frequency is not None:
            where.append("transaction_id IN (SELECT transaction_id FROM basket_items WHERE item_id IN "
                         "(SELECT item_id FROM basket_items GROUP BY item_id HAVING COUNT(*) >= ?))")
            params.append(parse_int(min_item_frequency, "Minimum item frequency", 1))
        if max_item_frequency is not None:
            where.append("transaction_id IN (SELECT transaction_id FROM basket_items WHERE item_id IN "
                         "(SELECT item_id FROM basket_items GROUP BY item_id HAVING COUNT(*) <= ?))")
            params.append(parse_int(max_item_frequency, "Maximum item frequency", 1))

        sql = f"SELECT {SUMMARY_COLUMNS} FROM v_basket_summary"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY txn_date, member_id"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(parse_int(limit, "Limit", 1))
        return self.db.query_df(sql, params)

    # Update 

    def update_basket_date(self, transaction_id, new_date):
        day = parse_date(new_date).isoformat()
        self._check_basket_exists(transaction_id)
        try:
            with self.db.transaction() as cur:
                cur.execute("UPDATE transactions SET txn_date = ? WHERE transaction_id = ?", (day, transaction_id))
        except sqlite3.IntegrityError as exc:
            raise BasketError("That member already has a basket on the new date; delete or merge it first.") from exc

    def update_item_quantity(self, transaction_id, item, quantity):
        name = parse_item_name(item)
        qty = parse_int(quantity, "Quantity", minimum=1)
        with self.db.transaction() as cur:
            cur.execute("UPDATE basket_items SET quantity = ? WHERE transaction_id = ? "
                        "AND item_id = (SELECT item_id FROM items WHERE item_name = ?)", (qty, transaction_id, name))
            changed = cur.rowcount
        if changed == 0:
            raise BasketError(f"Basket {transaction_id} has no item '{name}'.")

    def rename_item(self, old, new):
        """Rename an item. Baskets store the item's id, so they all show the new name."""
        old, new = parse_item_name(old), parse_item_name(new)
        if not self.item_exists(old):
            raise BasketError(f"Item '{old}' does not exist.")
        try:
            with self.db.transaction() as cur:
                cur.execute("UPDATE items SET item_name = ? WHERE item_name = ?", (new, old))
        except sqlite3.IntegrityError as exc:
            raise BasketError(f"An item called '{new}' already exists.") from exc

    # Delete 

    def delete_basket(self, transaction_id):
        """Delete a basket and its lines (cascade). The items themselves stay."""
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM transactions WHERE transaction_id = ?", (transaction_id,))
            removed = cur.rowcount
        if removed == 0:
            raise BasketError(f"No basket with transaction_id {transaction_id}.")

    def remove_item_from_basket(self, transaction_id, item):
        """Remove one item. If the basket is then empty, it's deleted too (returns True)."""
        name = parse_item_name(item)
        basket_deleted = False
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM basket_items WHERE transaction_id = ? "
                        "AND item_id = (SELECT item_id FROM items WHERE item_name = ?)", (transaction_id, name))
            if cur.rowcount == 0:
                raise BasketError(f"Basket {transaction_id} has no item '{name}'.")
            left = cur.execute("SELECT COUNT(*) FROM basket_items WHERE transaction_id = ?",
                               (transaction_id,)).fetchone()[0]
            if left == 0:
                cur.execute("DELETE FROM transactions WHERE transaction_id = ?", (transaction_id,))
                basket_deleted = True
        return basket_deleted

    def delete_member(self, member_id):
        """Delete a member and all their baskets (cascade). Returns how many baskets went."""
        member = parse_member_id(member_id)
        with self.db.transaction() as cur:
            n = cur.execute("SELECT COUNT(*) FROM transactions WHERE member_id = ?", (member,)).fetchone()[0]
            cur.execute("DELETE FROM members WHERE member_id = ?", (member,))
            if cur.rowcount == 0:
                raise BasketError(f"Member {member} does not exist.")
        return int(n)

    def delete_item(self, item):
        """Delete an item only if no basket uses it, so past purchases are never lost."""
        name = parse_item_name(item)
        try:
            with self.db.transaction() as cur:
                cur.execute("DELETE FROM items WHERE item_name = ?", (name,))
                removed = cur.rowcount
        except sqlite3.IntegrityError as exc:
            raise BasketError(f"Item '{name}' appears in existing baskets and cannot be deleted.") from exc
        if removed == 0:
            raise BasketError(f"Item '{name}' does not exist.")

    def _check_basket_exists(self, transaction_id):
        if self.db.scalar("SELECT 1 FROM transactions WHERE transaction_id = ?", (transaction_id,)) is None:
            raise BasketError(f"No basket with transaction_id {transaction_id}.")
