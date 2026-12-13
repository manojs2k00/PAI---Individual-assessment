"""Tests for the database: its rules, adding / changing / deleting, searching and SQL safety.

  SchemaTests         the database's own rules hold (foreign keys, one basket per member per day ...)
  ReadOnlyQueryTests  the SQL console runs SELECTs but refuses anything that changes data
  CrudTests           adding, updating and deleting work, and a failed change leaves nothing behind
  FilterTests         each search filter, filters combined, bad filters and SQL injection attempts
  PersistenceTests    saved changes are still there after the file is closed and opened again

The first four groups start every test from a fresh copy of the 10-row toy dataset (helpers.py),
so one test can never affect another.
"""
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from basket_system.config import BasketError
from basket_system.cleaner import DataCleaner
from basket_system.database import DatabaseManager
from basket_system.repository import EXAMPLE_QUERIES, BasketRepository
from tests.helpers import raw_frame, toy_db


class ToyDatabaseTest(unittest.TestCase):
    """Shared set-up: self.db is a fresh toy database and self.repo queries it."""

    def setUp(self):
        self.db = toy_db()
        self.repo = BasketRepository(self.db)
        self.addCleanup(self.db.close)


class SchemaTests(ToyDatabaseTest):
    """The rules built into schema.sql."""

    def test_bulk_load_counts(self):
        self.assertEqual(self.db.table_counts(),
                         {"members": 3, "items": 4, "transactions": 4, "basket_items": 9})

    def test_required_indexes_exist(self):
        names = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertIn("idx_transactions_date", names)
        self.assertIn("idx_basket_items_item", names)

    def test_generated_basket_ref(self):
        self.assertEqual(self.db.scalar("SELECT basket_ref FROM transactions WHERE member_id=1 AND txn_date='2015-01-10'"),
                         "1_20150110")

    def test_foreign_keys_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO transactions(member_id, txn_date) VALUES (999, '2015-01-01')")

    def test_unique_member_date(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO transactions(member_id, txn_date) VALUES (1, '2015-01-01')")

    def test_check_constraints(self):
        for sql in ("INSERT INTO transactions(member_id, txn_date) VALUES (1, '2015-02-30')",
                    "INSERT INTO transactions(member_id, txn_date) VALUES (1, '01-02-2015')",
                    "INSERT INTO basket_items VALUES (1, 1, 0)",
                    "INSERT INTO items(item_name) VALUES ('   ')"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql):
                self.db.execute(sql)

    def test_item_names_unique_case_insensitively(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO items(item_name) VALUES ('MILK')")

    def test_copy_is_independent(self):
        copy = self.db.copy_to_memory()
        self.addCleanup(copy.close)
        copy.execute("DELETE FROM transactions")
        self.assertEqual(self.db.table_counts()["transactions"], 4)
        self.assertEqual(copy.table_counts()["transactions"], 0)

    def test_reset_schema_empties_database(self):
        self.db.reset_schema()
        self.assertFalse(self.db.is_loaded())


class ReadOnlyQueryTests(ToyDatabaseTest):
    """The SQL console: reading is allowed, changing anything is not."""

    def test_select_works(self):
        self.assertEqual(int(self.repo.run_read_only_query("SELECT COUNT(*) AS n FROM transactions")["n"][0]), 4)

    def test_writes_ddl_pragma_and_multi_statements_are_blocked(self):
        for sql in ("DELETE FROM items", "DROP TABLE items", "UPDATE items SET item_name='x'",
                    "INSERT INTO members(member_id) VALUES (77)", "PRAGMA query_only = OFF",
                    "SELECT 1; DELETE FROM items", "ATTACH DATABASE ':memory:' AS x"):
            with self.assertRaises(BasketError, msg=sql):
                self.repo.run_read_only_query(sql)
        self.assertEqual(self.db.table_counts()["items"], 4)

    def test_connection_usable_for_writes_afterwards(self):
        self.repo.run_read_only_query("SELECT 1")
        self.repo.add_basket(9, "2016-01-01", {"tea": 1})  # fails if the read-only lock was left on

    def test_empty_query_rejected(self):
        with self.assertRaises(BasketError):
            self.repo.run_read_only_query("  ")

    def test_all_example_queries_run(self):
        for key, (_, sql) in EXAMPLE_QUERIES.items():
            self.assertIsNotNone(self.repo.run_read_only_query(sql), key)


class CrudTests(ToyDatabaseTest):
    """Adding, updating and deleting baskets, items and members."""

    def test_create_normalises_and_creates_member_and_items(self):
        txn_id = self.repo.add_basket("42", "05-03-2016", {" TEA ": 2, "tea": 1})
        basket = self.repo.get_basket(txn_id)
        self.assertEqual(basket["basket_ref"], "42_20160305")
        self.assertEqual(basket["lines"].to_dict("records"), [{"item_name": "tea", "quantity": 3}])

    def test_create_duplicate_member_date_rejected_and_rolled_back(self):
        with self.assertRaisesRegex(BasketError, "already has a basket"):
            self.repo.add_basket(1, "2015-01-01", {"brand new item": 1})
        self.assertFalse(self.repo.item_exists("brand new item"))  # the transaction was rolled back
        self.assertEqual(self.db.table_counts()["transactions"], 4)

    def test_failed_write_part_way_through_is_rolled_back(self):
        before = self.db.table_counts()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction() as cur:
                cur.execute("INSERT INTO members(member_id) VALUES (500)")   # this works...
                cur.execute("INSERT INTO basket_items(transaction_id, item_id, quantity) VALUES (999, 1, 1)")  # orphan
        self.assertEqual(self.db.table_counts(), before)  # ...but is undone with the failed step

    def test_create_validation(self):
        for args in ((1, "2015-02-30", {"x": 1}), ("abc", "2015-01-01", {"x": 1}),
                     (5, "2015-01-01", {}), (5, "2015-01-01", {"x": 0}), (5, "2015-01-01", {"  ": 1})):
            with self.assertRaises(BasketError, msg=str(args)):
                self.repo.add_basket(*args)

    def test_add_item_increments_existing_quantity(self):
        txn_id = self.repo.find_basket(1, "2015-01-10")
        self.repo.add_item_to_basket(txn_id, "Milk", 3)
        lines = self.repo.get_basket(txn_id)["lines"].set_index("item_name")["quantity"]
        self.assertEqual(int(lines["milk"]), 5)

    def test_update_quantity_and_date(self):
        txn_id = self.repo.find_basket(3, "2015-02-15")
        self.repo.update_item_quantity(txn_id, "eggs", 6)
        self.repo.update_basket_date(txn_id, "2015-02-16")
        self.assertEqual(self.repo.get_basket(txn_id)["txn_date"], "2015-02-16")
        self.assertEqual(self.repo.get_basket(txn_id)["basket_ref"], "3_20150216")  # generated column follows
        with self.assertRaisesRegex(BasketError, "has no item"):
            self.repo.update_item_quantity(txn_id, "caviar", 1)

    def test_update_date_conflict(self):
        txn_id = self.repo.find_basket(1, "2015-01-10")
        with self.assertRaisesRegex(BasketError, "already has a basket on the new date"):
            self.repo.update_basket_date(txn_id, "2015-01-01")

    def test_rename_item(self):
        self.repo.rename_item("eggs", "free-range eggs")
        self.assertTrue(self.repo.item_exists("free-range eggs"))
        with self.assertRaisesRegex(BasketError, "already exists"):
            self.repo.rename_item("milk", "bread")
        with self.assertRaisesRegex(BasketError, "does not exist"):
            self.repo.rename_item("caviar", "x")

    def test_remove_last_item_deletes_basket(self):
        txn_id = self.repo.add_basket(8, "2016-01-01", {"tea": 1})
        self.assertTrue(self.repo.remove_item_from_basket(txn_id, "tea"))
        with self.assertRaises(BasketError):
            self.repo.get_basket(txn_id)

    def test_delete_basket_cascades_to_lines(self):
        txn_id = self.repo.find_basket(2, "2015-01-01")
        self.repo.delete_basket(txn_id)
        self.assertEqual(self.db.table_counts()["basket_items"], 6)
        with self.assertRaises(BasketError):
            self.repo.delete_basket(txn_id)

    def test_delete_member_cascades(self):
        self.assertEqual(self.repo.delete_member(1), 2)
        self.assertEqual(self.db.table_counts()["transactions"], 2)
        with self.assertRaises(BasketError):
            self.repo.delete_member(1)

    def test_delete_item_in_use_is_restricted(self):
        with self.assertRaisesRegex(BasketError, "cannot be deleted"):
            self.repo.delete_item("milk")
        self.repo.add_basket(9, "2016-01-01", {"tea": 1})
        self.repo.delete_basket(self.repo.find_basket(9, "2016-01-01"))
        self.repo.delete_item("tea")  # nobody uses it now, so this is allowed

    def test_writes_bump_change_counter_reads_do_not(self):
        before = self.db.changes
        self.repo.filter_baskets(member_id=1)
        self.assertEqual(self.db.changes, before)
        self.repo.add_basket(11, "2016-01-01", {"tea": 1})
        self.assertEqual(self.db.changes, before + 1)


class FilterTests(ToyDatabaseTest):
    """Searching baskets with filter_baskets()."""

    def refs(self, **criteria):
        """The basket refs a search returns, e.g. refs(member_id=1) -> ['1_20150101', '1_20150110']."""
        return list(self.repo.filter_baskets(**criteria)["basket_ref"])

    def test_single_criteria(self):
        self.assertEqual(self.refs(member_id=1), ["1_20150101", "1_20150110"])
        self.assertEqual(self.refs(date=date(2015, 2, 15)), ["3_20150215"])
        self.assertEqual(self.refs(date="2015-01-01"), ["1_20150101", "2_20150101"])
        self.assertEqual(self.refs(date_from="2015-01-05", date_to="2015-01-31"), ["1_20150110"])
        self.assertEqual(self.refs(min_size=3), ["2_20150101"])
        self.assertEqual(self.refs(max_size=2), ["1_20150101", "1_20150110", "3_20150215"])
        self.assertEqual(self.refs(month=2), ["3_20150215"])
        self.assertEqual(len(self.refs(year=2015)), 4)
        self.assertEqual(self.refs(year=2016), [])

    def test_item_substring_and_exact(self):
        self.assertEqual(self.refs(item="but"), ["2_20150101", "1_20150110"])
        self.assertEqual(self.refs(item="eggs"), ["3_20150215"])
        self.assertEqual(self.refs(item="butt", item_exact=True), [])
        self.assertEqual(self.refs(item="Butter", item_exact=True), ["2_20150101", "1_20150110"])

    def test_item_frequency_filters(self):
        self.assertEqual(self.refs(max_item_frequency=1), ["3_20150215"])  # eggs is only in 1 basket
        self.assertEqual(len(self.refs(min_item_frequency=3)), 4)          # every basket has milk or bread

    def test_combined_criteria_are_anded(self):
        self.assertEqual(self.refs(item="milk", month=1, min_size=3), ["2_20150101"])
        self.assertEqual(self.refs(member_id=1, item="butter", year=2015), ["1_20150110"])

    def test_result_columns_and_limit(self):
        df = self.repo.filter_baskets(limit=2)
        self.assertEqual(len(df), 2)
        self.assertIn("items", df.columns)

    def test_date_range_includes_both_ends(self):
        self.assertEqual(self.refs(date_from="2015-01-01", date_to="2015-01-10"),
                         ["1_20150101", "2_20150101", "1_20150110"])
        self.assertEqual(self.refs(date_from="2015-01-02", date_to="2015-01-09"), [])

    def test_invalid_filters(self):
        for criteria in (dict(month=13), dict(min_size=0), dict(min_size=4, max_size=2),
                         dict(date_from="2015-02-01", date_to="2015-01-01"), dict(member_id="x")):
            with self.assertRaises(BasketError, msg=str(criteria)):
                self.repo.filter_baskets(**criteria)

    def test_sql_injection_is_inert(self):
        for payload in ("x'; DROP TABLE items; --", "' OR '1'='1", "\" OR 1=1 --"):
            self.assertEqual(self.refs(item=payload), [])
            with self.assertRaises(BasketError):
                self.repo.filter_baskets(member_id=payload)  # not a number, so rejected before any SQL
        self.assertEqual(self.db.table_counts()["items"], 4)

    def test_like_wildcards_are_escaped(self):
        self.assertEqual(self.refs(item="%"), [])
        self.assertEqual(self.refs(item="_ilk"), [])


class PersistenceTests(unittest.TestCase):
    """Uses a real file instead of memory, to check changes are saved to disk."""

    def test_changes_survive_closing_and_reopening_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shop.db"
            db = DatabaseManager(path)
            db.create_schema()
            db.bulk_load(DataCleaner().clean(raw_frame())[0])
            repo = BasketRepository(db)
            txn_id = repo.add_basket(42, "2016-03-05", {"tea": 1})
            repo.update_item_quantity(txn_id, "tea", 4)
            repo.delete_member(3)
            db.close()

            again = DatabaseManager(path)
            again_repo = BasketRepository(again)
            try:
                self.assertEqual(again_repo.get_basket(txn_id)["lines"].to_dict("records"),
                                 [{"item_name": "tea", "quantity": 4}])
                self.assertEqual(again_repo.filter_baskets(member_id=3).shape[0], 0)  # delete was kept
                self.assertEqual(again.scalar("PRAGMA foreign_keys"), 1)        # on for the new connection too
                with self.assertRaises(sqlite3.IntegrityError):
                    again.execute("INSERT INTO transactions(member_id, txn_date) VALUES (123456, '2016-01-01')")
            finally:
                again.close()


if __name__ == "__main__":
    unittest.main()
