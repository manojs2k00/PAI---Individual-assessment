"""Shared test data: a tiny dataset where every answer was worked out by hand.

  raw_frame()    the 10 rows below as a DataFrame, as if read from the CSV
  toy_db()       an in-memory database already loaded with them
  make_config()  settings that write to a temporary folder and keep the slow tests quick
  make_app()     a full Application with the toy data loaded
  TempDirMixin   gives each test its own temporary folder (self.tmp), deleted afterwards

Raw rows (member, date, item):                          Baskets after cleaning
  1  01-01-2015  milk, bread                             b1 (m1, 2015-01-01): milk, bread
  1  10-01-2015  'Milk ', butter, milk   <- repeat       b2 (m1, 2015-01-10): milk x2, butter
  2  01-01-2015  milk, bread, butter                     b3 (m2, 2015-01-01): milk, bread, butter
  3  15-02-2015  eggs, bread                             b4 (m3, 2015-02-15): eggs, bread

Worked out by hand: 10 raw rows, 9 basket lines, 4 baskets, 3 members, 4 items, 1 repeated row.
Baskets per item: milk 3, bread 3, butter 2, eggs 1.  Pair counts: bread+milk 2, butter+milk 2,
bread+butter 1, bread+eggs 1.  Weighted degree: bread 4, milk 4, butter 3, eggs 1.
"""
import tempfile
from pathlib import Path

import pandas as pd

from basket_system.app import Application
from basket_system.cleaner import DataCleaner
from basket_system.config import AppConfig
from basket_system.database import DatabaseManager

RAW_ROWS = [
    (1, "01-01-2015", "milk"), (1, "01-01-2015", "bread"),
    (1, "10-01-2015", "Milk "), (1, "10-01-2015", "butter"), (1, "10-01-2015", "milk"),
    (2, "01-01-2015", "milk"), (2, "01-01-2015", "bread"), (2, "01-01-2015", "butter"),
    (3, "15-02-2015", "eggs"), (3, "15-02-2015", "bread"),
]


def raw_frame(rows=RAW_ROWS):
    return pd.DataFrame(rows, columns=["Member_number", "Date", "itemDescription"]).astype(str)


def toy_db():
    """In-memory database loaded with the toy rows."""
    db = DatabaseManager(":memory:")
    db.create_schema()
    lines, _, _ = DataCleaner().clean(raw_frame())
    db.bulk_load(lines)
    return db


def make_config(tmp, **overrides):
    """Settings for tests: files go into tmp, and the shuffle test only runs 20 times."""
    csv = tmp / "toy.csv"
    raw_frame().to_csv(csv, index=False)
    settings = dict(csv_path=csv, database_path=tmp / "test.db", output_dir=tmp / "out",
                    log_file=tmp / "out" / "activity.log", null_model_permutations=20,
                    min_pair_support=1, graph_min_edge_weight=1, top_k=3, top_n=3, page_size=5)
    settings.update(overrides)
    return AppConfig(**settings)


def make_app(tmp, **overrides):
    """An Application using an in-memory database, with the toy CSV already loaded."""
    app = Application(make_config(tmp, **overrides), db=DatabaseManager(":memory:"))
    app.load_dataset()
    return app


class TempDirMixin:
    """Add to a test class to get a fresh temporary folder, self.tmp, for every test."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()
