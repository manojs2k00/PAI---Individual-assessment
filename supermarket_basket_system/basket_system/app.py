"""Application: builds every part of the system once and runs the main workflows.

The menu (ui.py) and the demo (demo.py) both call these methods, so each workflow is
written once, here:
  load_dataset             CSV -> clean -> fresh database; keeps the cleaning results
  export_cleaned_dataset   cleaned lines, baskets, rejected rows and cleaning report
  export_database_records  the database as it is now (after any edits) as one CSV
  analytics_tables         summary tables shared by the Excel report and the dashboard
  generate_all_charts      the 8 PNG charts
  build_dashboard          one HTML page: KPI cards, then each chart with its table
"""
from pathlib import Path

import pandas as pd

from .algorithms import AlgorithmService
from .analytics import BasketAnalytics
from .cleaner import DataCleaner
from .config import AppConfig, BasketError
from .database import DatabaseManager
from .exporter import ReportExporter
from .loader import DataLoader
from .logger import ActivityLogger
from .repository import BasketRepository
from .visualisation import VisualisationService


class Application:
    def __init__(self, config=None, db=None):
        """Pass `db` to use a different database (the tests use an in-memory one)."""
        self.config = config or AppConfig.load()
        self.logger = ActivityLogger(self.config.log_file)
        self.loader = DataLoader()
        self.cleaner = DataCleaner(self.config.date_format, self.config.duplicate_policy,
                                   self.config.min_valid_date, self.config.max_valid_date,
                                   self.config.fuzzy_name_threshold)
        self.db = db or DatabaseManager(self.config.database_path)
        self.repository = BasketRepository(self.db)
        self.analytics = BasketAnalytics(self.db)
        self.algorithms = AlgorithmService(self.db, self.config)
        self.visualisation = VisualisationService(self.config.output_dir)
        self.exporter = ReportExporter(self.config.output_dir)
        # filled in by load_dataset()
        self.clean_lines = None
        self.rejected_rows = None
        self.cleaning_report = None

    def load_dataset(self, csv_path=None):
        """Returns the cleaning report."""
        path = Path(csv_path) if csv_path else self.config.csv_path
        raw = self.loader.load_csv(path)
        lines, rejected, report = self.cleaner.clean(raw)
        self.db.reset_schema()
        counts = self.db.bulk_load(lines)
        self.clean_lines, self.rejected_rows, self.cleaning_report = lines, rejected, report
        self.logger.log("load_dataset", file=path.name, rows=report["rows_loaded"],
                        baskets=counts["transactions"], rejected=report["rows_rejected"])
        return report

    def ensure_ready(self):
        if not self.db.is_loaded():
            raise BasketError("No data in the database yet. Choose 'Load / refresh dataset' first.")

    def export_cleaned_dataset(self):
        """Only works after load_dataset() in this session - the cleaning results aren't stored in the database."""
        if self.cleaning_report is None:
            raise BasketError("Load the dataset in this session to export its cleaning results.")
        lines = self.clean_lines.assign(txn_date=self.clean_lines["txn_date"].dt.strftime("%Y-%m-%d"))
        baskets = self.cleaner.group_baskets(self.clean_lines)
        baskets = baskets.assign(txn_date=baskets["txn_date"].dt.strftime("%Y-%m-%d"))
        # audit trail: every item name the cleaner changed
        name_changes = pd.DataFrame(self.cleaning_report["item_name_changes"],
                                    columns=["original_name", "cleaned_name", "rows"])
        files = {
            "cleaned_lines": self.exporter.to_csv(lines, "cleaned_basket_lines"),
            "baskets": self.exporter.to_csv(baskets, "cleaned_baskets"),
            "rejected_rows": self.exporter.to_csv(self.rejected_rows, "rejected_rows"),
            "cleaning_report": self.exporter.to_json(self.cleaning_report, "cleaning_report"),
            "name_changes": self.exporter.to_csv(name_changes, "item_name_changes"),
        }
        self.logger.log("export_cleaned_dataset", files=len(files))
        return files

    def export_database_records(self):
        self.ensure_ready()
        df = self.db.query_df("SELECT transaction_id, basket_ref, member_id, txn_date, item_name, quantity "
                              "FROM v_basket_lines ORDER BY transaction_id, item_name")
        path = self.exporter.to_csv(df, "database_basket_lines")
        self.logger.log("export_database_records", rows=len(df))
        return path

    def analytics_tables(self):
        a, n = self.analytics, self.config.top_n
        return {
            "Overview": pd.DataFrame(list(a.overview().items()), columns=["metric", "value"]),
            "Top items": a.item_frequency(n),
            "Least bought items": a.item_frequency(n, ascending=True),
            "Top members": a.member_activity(n),
            "Monthly activity": a.monthly_activity(),
            "Weekday activity": a.weekday_activity(),
            "Basket sizes": a.basket_size_distribution(),
            "Repeat purchase": a.repeat_purchase_by_item(top_n=n),
            "Item pairs": a.item_pairs(n * 2, self.config.min_pair_support),
        }

    def generate_all_charts(self, significance=None, evaluation=None):
        """The last three charts need the shuffle test and the hold-out test. Both are slow,
        so pass their results in if you already have them; otherwise they're run here."""
        self.ensure_ready()
        a, v = self.analytics, self.visualisation
        if significance is None:
            significance = self.algorithms.association_significance()
        if evaluation is None:
            evaluation = self.algorithms.evaluate_recommenders()
        paths = [
            v.plot_top_items(a.item_frequency()),
            v.plot_monthly_activity(a.monthly_activity()),
            v.plot_top_members(a.member_activity(15), a.baskets_per_member_distribution()),
            v.plot_basket_sizes(a.basket_size_distribution(), a.basket_size_summary()["mean_distinct_items"]),
            v.plot_weekday_activity(a.weekday_activity()),
            v.plot_cooccurrence_graph(self.algorithms.graph(), significance),
            v.plot_observed_vs_expected(significance),
            v.plot_recommender_evaluation(evaluation),
        ]
        self.logger.log("generate_charts", count=len(paths))
        return paths

    def build_dashboard(self):
        self.ensure_ready()
        sig = self.algorithms.association_significance()  # also needed for a caption below
        charts = self.generate_all_charts(sig)
        tables, overview = self.analytics_tables(), self.analytics.overview()
        kpis = {"Records (units)": f"{overview['total_records_units']:,}", "Baskets": f"{overview['baskets']:,}",
                "Members": f"{overview['unique_members']:,}", "Items": overview["unique_items"],
                "Avg items / basket": overview["avg_distinct_items_per_basket"],
                "Period": f"{overview['first_date']} to {overview['last_date']}"}
        top = tables["Top items"].iloc[0]
        n_significant = int(sig["significant"].sum())
        # (heading, table or None, chart, caption) - charts are in generate_all_charts() order
        sections = [
            ("Most frequently purchased items", tables["Top items"], charts[0],
             f"{top['item_name']} appears in {top['pct_of_baskets']}% of baskets."),
            ("Monthly basket activity", tables["Monthly activity"], charts[1], "Baskets per calendar month."),
            ("Most active members", tables["Top members"], charts[2], "Visits per member and the overall distribution."),
            ("Basket sizes", tables["Basket sizes"], charts[3], "Distinct items per basket."),
            ("Weekday pattern", None, charts[4], "Baskets by day of week."),
            ("Item co-occurrence graph", tables["Item pairs"], charts[5],
             "Left: strongest raw links. Right: links that beat the chance baseline."),
            ("Do item pairs beat chance?", None, charts[6],
             f"{n_significant} of {len(sig)} frequent pairs beat chance after Bonferroni correction "
             f"({sig.attrs['n_permutations']:,} shuffles, permutation p-values)."),
            ("Recommender hold-out test", None, charts[7], "Hit rate of hidden-item recovery on later baskets."),
        ]
        path = self.exporter.dashboard_html("Supermarket Basket Analytics Dashboard", kpis, sections)
        self.logger.log("build_dashboard", file=path.name)
        return path

    def close(self):
        self.db.close()
        self.logger.close()
