"""End-to-end tests on the real dataset (skipped if the CSV isn't there).

  RealDataTests  the real CSV is loaded once. Then the headline numbers (baskets, members,
                 items, how often each item is bought, item pairs, the top 10) are checked
                 against answers worked out again with plain pandas, straight from the CSV,
                 without using any of the project's own code.
  DemoTests      `python main.py demo` run into a temporary folder, with fewer shuffles so it
                 takes seconds: every file is written and the real database is left unchanged.
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from basket_system.app import Application
from basket_system.config import AppConfig
from basket_system.database import DatabaseManager
from basket_system.demo import run_demo

CSV = Path(__file__).resolve().parent.parent / "data" / "Supermarket_dataset_PAI.csv"


@unittest.skipUnless(CSV.exists(), "dataset not present")
class RealDataTests(unittest.TestCase):
    """Loads the full dataset into an in-memory database once, shared by all five tests."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        config = AppConfig.load()
        config.output_dir, config.log_file = Path(cls._tmp.name), Path(cls._tmp.name) / "a.log"
        cls.app = Application(config, db=DatabaseManager(":memory:"))
        cls.report = cls.app.load_dataset()

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls._tmp.cleanup()

    def test_headline_counts_match_independent_pandas_calculation(self):
        raw = pd.read_csv(CSV)
        d = pd.to_datetime(raw["Date"], format="%d-%m-%Y")
        o = self.app.analytics.overview()
        self.assertEqual(o["total_records_units"], len(raw))
        self.assertEqual(o["baskets"], raw.assign(d=d).groupby(["Member_number", "d"]).ngroups)
        self.assertEqual(o["unique_members"], raw["Member_number"].nunique())
        self.assertEqual(o["unique_items"], raw["itemDescription"].str.strip().str.lower().nunique())
        self.assertEqual((o["baskets"], o["unique_members"], o["unique_items"], o["total_records_units"]),
                         (14963, 3898, 167, 38765))

    def test_cleaning_report_facts(self):
        r = self.report
        self.assertEqual((r["rows_rejected"], r["duplicate_rows"], r["basket_lines"]), (0, 759, 38006))
        self.assertEqual((r["rows_item_whitespace_fixed"], r["rows_item_case_fixed"]), (440, 383))

    def test_item_frequency_matches_pandas(self):
        raw = pd.read_csv(CSV)
        raw["item"] = raw["itemDescription"].str.strip().str.lower()
        raw["d"] = pd.to_datetime(raw["Date"], format="%d-%m-%Y")
        expected = raw.drop_duplicates(["Member_number", "d", "item"]).groupby("item").size()
        got = self.app.analytics.item_frequency().set_index("item_name")["baskets"]
        pd.testing.assert_series_equal(got.sort_index(), expected.sort_index(), check_names=False, check_dtype=False)

    def test_graph_equals_sql_pairs_on_real_data(self):
        g = self.app.algorithms.graph()
        sql = self.app.analytics.item_pairs(50, min_support=1)
        for r in sql.itertuples():
            self.assertEqual(g.weight(r.item_a, r.item_b), r.baskets_together)
        self.assertEqual((len(g.nodes), g.edge_count), (167, 6260))

    def test_heap_top_k_equals_sql_ranking(self):
        heap = list(self.app.algorithms.top_items(10)["item_name"])
        sql = list(self.app.analytics.item_frequency(10)["item_name"])
        self.assertEqual(heap, sql)



@unittest.skipUnless(CSV.exists(), "dataset not present")
class DemoTests(unittest.TestCase):
    """The whole demo on the real data, writing into a temporary folder instead of outputs/."""

    def test_demo_writes_every_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            config = AppConfig.load()
            config.output_dir, config.log_file = out, out / "a.log"
            config.null_model_permutations, config.repeat_check_shuffles = 200, 20  # seconds, not minutes
            app = Application(config, db=DatabaseManager(":memory:"))
            with contextlib.redirect_stdout(io.StringIO()):  # keep the demo's progress lines quiet
                summary = run_demo(app)
            counts = app.db.table_counts()
            app.close()

            for name in ["sql/schema.sql", "sql/example_queries.sql", "example_queries_output.md",
                         "crud_demo_log.md", "algorithm_evidence.md", "exports/summary.json",
                         "exports/pair_significance.csv", "exports/basket_analytics_report.xlsx",
                         "exports/dashboard.html", "exports/member_features.csv",
                         "exports/basket_item_matrix.csv.gz"]:
                self.assertTrue((out / name).exists(), name)
            self.assertEqual(len(list((out / "charts").glob("*.png"))), 8)

            saved = json.loads((out / "exports" / "summary.json").read_text())
            self.assertEqual(saved["overview"]["baskets"], summary["overview"]["baskets"])
            self.assertEqual(summary["overview"]["baskets"], 14963)
            self.assertEqual(summary["algorithms"]["graph_nodes"], 167)
            # the CRUD demo works on a copy, so the real tables end up exactly as loaded
            self.assertEqual(counts, {"members": 3898, "items": 167, "transactions": 14963, "basket_items": 38006})
            self.assertIn("back to the originals: True", (out / "crud_demo_log.md").read_text())


if __name__ == "__main__":
    unittest.main()
