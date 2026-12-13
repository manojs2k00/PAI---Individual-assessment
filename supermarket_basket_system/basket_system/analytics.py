"""Basket statistics. SQL does the counting, pandas tidies up the results.

Words used the same way across the project:
  record / unit   one row of the original CSV (one item bought once)
  basket line     one member + date + item (quantity can be more than 1)
  basket          all the lines with the same member and date
  item frequency  how many baskets contain the item
"""
import pandas as pd

from .config import BasketError, parse_item_name

WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


class BasketAnalytics:
    def __init__(self, db):
        self.db = db

    def _limit(self, sql, top_n):
        return (sql + " LIMIT ?", (int(top_n),)) if top_n else (sql, ())

    # Totals

    def overview(self):
        db = self.db
        baskets = int(db.scalar("SELECT COUNT(*) FROM transactions"))
        units = db.scalar("SELECT COALESCE(SUM(quantity), 0) FROM basket_items")
        lines = db.scalar("SELECT COUNT(*) FROM basket_items")
        members = db.scalar("SELECT COUNT(DISTINCT member_id) FROM transactions")
        return {
            "total_records_units": int(units),
            "basket_lines": int(lines),
            "unique_members": int(members),
            "unique_items": int(db.scalar("SELECT COUNT(DISTINCT item_id) FROM basket_items")),
            "baskets": baskets,
            "first_date": db.scalar("SELECT MIN(txn_date) FROM transactions"),
            "last_date": db.scalar("SELECT MAX(txn_date) FROM transactions"),
            "avg_distinct_items_per_basket": round(lines / baskets, 3) if baskets else 0.0,
            "avg_units_per_basket": round(units / baskets, 3) if baskets else 0.0,
            "avg_baskets_per_member": round(baskets / members, 3) if members else 0.0,
        }

    # Items

    def item_frequency(self, top_n=None, ascending=False):
        """Items ranked by how many baskets they're in. ascending=True gives the least bought."""
        order = "ASC" if ascending else "DESC"  # only ever one of these two words, never user text
        sql = f"""
            SELECT i.item_name,
                   COUNT(*)                     AS baskets,
                   SUM(bi.quantity)             AS units,
                   COUNT(DISTINCT t.member_id)  AS members,
                   ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM transactions), 2) AS pct_of_baskets
            FROM basket_items bi
            JOIN items i        ON i.item_id = bi.item_id
            JOIN transactions t ON t.transaction_id = bi.transaction_id
            GROUP BY i.item_id
            ORDER BY baskets {order}, i.item_name"""
        return self.db.query_df(*self._limit(sql, top_n))

    def repeat_purchase_by_item(self, min_buyers=30, top_n=None):
        """For each item: what share of its buyers bought it again on another day."""
        df = self.db.query_df("""
            WITH member_item AS (
                SELECT t.member_id, bi.item_id, COUNT(*) AS n_baskets
                FROM basket_items bi JOIN transactions t ON t.transaction_id = bi.transaction_id
                GROUP BY t.member_id, bi.item_id)
            SELECT i.item_name, COUNT(*) AS buyers,
                   SUM(n_baskets >= 2) AS repeat_buyers,
                   ROUND(100.0 * SUM(n_baskets >= 2) / COUNT(*), 1) AS repeat_rate_pct
            FROM member_item mi JOIN items i ON i.item_id = mi.item_id
            GROUP BY mi.item_id HAVING COUNT(*) >= ?
            ORDER BY repeat_rate_pct DESC, buyers DESC, i.item_name""", (int(min_buyers),))
        return df.head(top_n) if top_n else df

    # Members

    def member_activity(self, top_n=None):
        sql = """
            SELECT t.member_id,
                   COUNT(DISTINCT t.transaction_id) AS baskets,
                   SUM(bi.quantity)                 AS units,
                   COUNT(DISTINCT bi.item_id)       AS distinct_items,
                   MIN(t.txn_date) AS first_purchase, MAX(t.txn_date) AS last_purchase
            FROM transactions t JOIN basket_items bi ON bi.transaction_id = t.transaction_id
            GROUP BY t.member_id
            ORDER BY baskets DESC, units DESC, t.member_id"""
        return self.db.query_df(*self._limit(sql, top_n))

    def baskets_per_member_distribution(self):
        return self.db.query_df("""
            SELECT baskets, COUNT(*) AS members FROM
              (SELECT member_id, COUNT(*) AS baskets FROM transactions GROUP BY member_id)
            GROUP BY baskets ORDER BY baskets""")

    def visit_gaps(self):
        """Days between each member's consecutive visits."""
        return self.db.query_df("""
            SELECT member_id, txn_date,
                   julianday(txn_date) - julianday(LAG(txn_date) OVER
                       (PARTITION BY member_id ORDER BY txn_date)) AS gap_days
            FROM transactions""").dropna(subset=["gap_days"])

    def visit_gap_summary(self):
        gaps = self.visit_gaps()["gap_days"]
        if gaps.empty:
            return {}
        return {"gaps_observed": int(len(gaps)), "mean_days": round(float(gaps.mean()), 1),
                "median_days": float(gaps.median()), "p25_days": float(gaps.quantile(.25)),
                "p75_days": float(gaps.quantile(.75)),
                "share_within_30_days_pct": round(float((gaps <= 30).mean() * 100), 1)}

    def member_features(self):
        """One row per member (recency, frequency, variety), for clustering or ML later."""
        base = self.db.query_df("""
            SELECT t.member_id,
                   COUNT(DISTINCT t.transaction_id)  AS frequency_baskets,
                   SUM(bi.quantity)                  AS total_units,
                   COUNT(DISTINCT bi.item_id)        AS distinct_items,
                   MIN(t.txn_date) AS first_purchase, MAX(t.txn_date) AS last_purchase
            FROM transactions t JOIN basket_items bi ON bi.transaction_id = t.transaction_id
            GROUP BY t.member_id""")
        if base.empty:
            return base
        gaps = self.visit_gaps().groupby("member_id")["gap_days"].mean().rename("mean_gap_days")
        feats = base.merge(gaps, how="left", left_on="member_id", right_index=True)
        first = pd.to_datetime(feats["first_purchase"])
        last = pd.to_datetime(feats["last_purchase"])
        feats["recency_days"] = (last.max() - last).dt.days  # from the last date in the data, not today
        feats["tenure_days"] = (last - first).dt.days
        feats["avg_basket_units"] = (feats["total_units"] / feats["frequency_baskets"]).round(3)
        feats["item_variety_ratio"] = (feats["distinct_items"] / feats["total_units"]).round(3)
        feats["mean_gap_days"] = feats["mean_gap_days"].round(1)
        return feats.sort_values("member_id").reset_index(drop=True)

    # Time

    def monthly_activity(self):
        return self.db.query_df("""
            SELECT strftime('%Y-%m', t.txn_date)    AS month,
                   COUNT(DISTINCT t.transaction_id) AS baskets,
                   SUM(bi.quantity)                 AS units,
                   COUNT(DISTINCT t.member_id)      AS active_members
            FROM transactions t JOIN basket_items bi ON bi.transaction_id = t.transaction_id
            GROUP BY month ORDER BY month""")

    def daily_activity(self, date_from=None, date_to=None):
        sql, where, params = "SELECT txn_date, COUNT(*) AS baskets FROM transactions", [], []
        if date_from:
            where.append("txn_date >= ?")
            params.append(date_from)
        if date_to:
            where.append("txn_date <= ?")
            params.append(date_to)
        if where:
            sql += " WHERE " + " AND ".join(where)
        return self.db.query_df(sql + " GROUP BY txn_date ORDER BY txn_date", params)

    def weekday_activity(self):
        df = self.db.query_df("""SELECT CAST(strftime('%w', txn_date) AS INTEGER) AS dow, COUNT(*) AS baskets
                                 FROM transactions GROUP BY dow ORDER BY dow""")
        df["weekday"] = df["dow"].map(dict(enumerate(WEEKDAYS)))  # SQLite counts Sunday as 0
        return df[["weekday", "baskets"]]

    # Basket sizes

    def basket_size_distribution(self):
        df = self.db.query_df("""
            SELECT distinct_items, COUNT(*) AS baskets FROM
              (SELECT transaction_id, COUNT(*) AS distinct_items FROM basket_items GROUP BY transaction_id)
            GROUP BY distinct_items ORDER BY distinct_items""")
        df["pct_of_baskets"] = (100 * df["baskets"] / df["baskets"].sum()).round(2)
        df["cumulative_pct"] = df["pct_of_baskets"].cumsum().round(2)
        return df

    def basket_size_summary(self):
        sizes = self.db.query_df("""SELECT COUNT(*) AS n, SUM(quantity) AS units
                                    FROM basket_items GROUP BY transaction_id""")
        if sizes.empty:
            return {}
        n = sizes["n"]
        return {"mean_distinct_items": round(float(n.mean()), 2), "median_distinct_items": float(n.median()),
                "max_distinct_items": int(n.max()), "std_distinct_items": round(float(n.std()), 2),
                "pct_single_item_baskets": round(float((n == 1).mean() * 100), 1),
                "pct_baskets_5_plus_items": round(float((n >= 5).mean() * 100), 1),
                "mean_units": round(float(sizes["units"].mean()), 2)}

    # Items bought together

    def item_pairs(self, top_n=20, min_support=1):
        """Most common pairs in the same basket, with support, confidence both ways and lift.

        The self-join uses y.item_id > x.item_id so each pair is counted once, not twice.
        """
        pairs = self.db.query_df("""
            SELECT a.item_name AS item_a, b.item_name AS item_b, COUNT(*) AS baskets_together
            FROM basket_items x
            JOIN basket_items y ON y.transaction_id = x.transaction_id AND y.item_id > x.item_id
            JOIN items a ON a.item_id = x.item_id JOIN items b ON b.item_id = y.item_id
            GROUP BY x.item_id, y.item_id HAVING COUNT(*) >= ?
            ORDER BY baskets_together DESC, item_a, item_b LIMIT ?""", (int(min_support), int(top_n)))
        if pairs.empty:
            return pairs
        freq = self.item_frequency().set_index("item_name")["baskets"]
        n = int(self.db.scalar("SELECT COUNT(*) FROM transactions"))
        count_a, count_b = pairs["item_a"].map(freq), pairs["item_b"].map(freq)
        pairs["support_pct"] = (100 * pairs["baskets_together"] / n).round(3)
        pairs["confidence_a_to_b"] = (pairs["baskets_together"] / count_a).round(4)
        pairs["confidence_b_to_a"] = (pairs["baskets_together"] / count_b).round(4)
        pairs["lift"] = (pairs["baskets_together"] * n / (count_a * count_b)).round(3)
        return pairs

    def also_bought(self, item, top_n=10):
        """'Customers who bought ITEM also bought ...' with confidence and lift."""
        name = parse_item_name(item)
        item_id = self.db.scalar("SELECT item_id FROM items WHERE item_name = ?", (name,))
        if item_id is None:
            raise BasketError(f"Item '{name}' not found.")
        n = int(self.db.scalar("SELECT COUNT(*) FROM transactions"))
        base = int(self.db.scalar("SELECT COUNT(*) FROM basket_items WHERE item_id = ?", (item_id,)))
        df = self.db.query_df("""
            SELECT i.item_name, COUNT(*) AS baskets_together,
                   (SELECT COUNT(*) FROM basket_items b WHERE b.item_id = o.item_id) AS item_baskets
            FROM basket_items o JOIN items i ON i.item_id = o.item_id
            WHERE o.item_id <> ?
              AND o.transaction_id IN (SELECT transaction_id FROM basket_items WHERE item_id = ?)
            GROUP BY o.item_id ORDER BY baskets_together DESC, i.item_name LIMIT ?""",
                              (item_id, item_id, int(top_n)))
        df["confidence"] = (df["baskets_together"] / base).round(4)
        df["lift"] = (df["baskets_together"] * n / (base * df["item_baskets"])).round(3)
        return df.drop(columns="item_baskets")
