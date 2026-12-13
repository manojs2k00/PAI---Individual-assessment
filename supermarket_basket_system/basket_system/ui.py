"""The command-line menu. It only asks for input, calls the Application and prints the result.

  1-3  load_dataset, view_records, cleaning_report
  4    search_filter
  5    crud_menu (add / change / delete)
  6    sql_console
  7    analytics_menu
  8    algorithms_menu
  9    charts
  10   export_menu
  11   activity_log

input_fn / output_fn can be swapped, so tests and screenshots can run it with scripted answers.
In a real terminal, option numbers are teal and typed answers amber (the report's colours);
anywhere else (tests, screenshots, pipes, or NO_COLOR set) the text stays plain.
"""
import math
import os
import sys

from .config import BasketError, parse_date, parse_int, parse_item_name, parse_member_id
from .repository import EXAMPLE_QUERIES

WIDTH = 80

# Terminal colours, the same teal and amber as the report's diagrams and screenshots
TEAL, AMBER, RESET = "\033[38;2;31;122;140m", "\033[38;2;233;162;59m", "\033[0m"

# Search criteria for option 4: (label shown, filter_baskets() argument, how to read the answer)

SEARCH_CRITERIA = [
    ("Member number", "member_id", parse_member_id),
    ("Item description (contains)", "item", parse_item_name),
    ("Exact date", "date", parse_date),
    ("Start date", "date_from", parse_date),
    ("End date", "date_to", parse_date),
    ("Minimum basket size (distinct items)", "min_size", lambda s: parse_int(s, "Minimum size", 1)),
    ("Maximum basket size (distinct items)", "max_size", lambda s: parse_int(s, "Maximum size", 1)),
    ("Month (1-12)", "month", lambda s: parse_int(s, "Month", 1, 12)),
    ("Year", "year", lambda s: parse_int(s, "Year", 1900, 2100)),
    ("Basket contains an item bought in at least N baskets", "min_item_frequency",
     lambda s: parse_int(s, "N", 1)),
    ("Basket contains an item bought in at most N baskets (rare items)", "max_item_frequency",
     lambda s: parse_int(s, "N", 1)),
]


class UserInterface:
    def __init__(self, app, input_fn=input, output_fn=print):
        self.app = app
        self.inp = input_fn
        self.say = output_fn
        self.last_search = None  # result of the last search, so it can be exported
        # colour only for a person typing at a real terminal
        self.colour = (input_fn is input and output_fn is print and sys.stdout.isatty()
                       and "NO_COLOR" not in os.environ)
        if self.colour:
            self.inp = self.amber_input

    # Small helpers

    @staticmethod
    def amber_input(prompt):
        """input(), with the answer shown in amber while it is typed."""
        try:
            return input(prompt + AMBER)
        finally:
            print(RESET, end="", flush=True)

    def option(self, number, label):
        """One numbered menu line; the number is teal in a real terminal."""
        shown = f"{number:>2}"
        if self.colour:
            shown = TEAL + shown + RESET
        self.say(f" {shown}  {label}")

    def banner(self, title):
        self.say("\n" + "=" * WIDTH)
        self.say(f" {title}")
        self.say("=" * WIDTH)

    def ask(self, prompt, parser=None, optional=False, hint=" (Enter to skip)"):
        """Ask until the answer is valid. If optional, a blank answer returns None."""
        while True:
            answer = self.inp(f"{prompt}{hint if optional else ''}: ").strip()
            if answer == "":
                if optional:
                    return None
                self.say("  ! A value is required.")
                continue
            try:
                return parser(answer) if parser else answer
            except BasketError as exc:
                self.say(f"  ! {exc}")
                self.app.logger.log_error("invalid_input", f"{prompt!r} -> {answer!r}: {exc}")

    def confirm(self, question):
        return self.ask(f"  {question} [y/N]").lower().startswith("y")

    def show(self, df, max_rows=None, title=""):
        """Print a table, at most max_rows (default: page_size in config.ini)."""
        if title:
            self.say(f"\n{title}")
        if df is None or df.empty:
            self.say("  (no records found)")
            return
        n = max_rows or self.app.config.page_size
        self.say(df.head(n).to_string(index=False, max_colwidth=58))
        if len(df) > n:
            self.say(f"  ... showing {n} of {len(df):,} rows")

    def show_values(self, values):
        """Print a dict as 'name   value' lines."""
        for key, value in values.items():
            self.say(f"  {key.replace('_', ' '):<34}{value:>10}")

    def menu(self, title, options, back_label="Back"):
        """Numbered options until the user picks 0. options = [(label, function), ...]"""
        while True:
            self.banner(title)
            for number, (label, _) in enumerate(options, start=1):
                self.option(number, label)
            self.option(0, back_label)
            choice = self.ask("Select an option", lambda s: parse_int(s, "Option", 0, len(options)))
            if choice == 0:
                return
            self.run_safely(options[choice - 1][1])

    def run_safely(self, action):
        """Run an action; a BasketError is shown as a message instead of crashing."""
        try:
            action()
        except BasketError as exc:
            self.say(f"  ! {exc}")
            self.app.logger.log_error(getattr(action, "__name__", "action"), str(exc))

    def logged(self, event, key, name, action):
        """Wrap an action so running it is logged first."""
        def run():
            self.app.logger.log(event, **{key: name})
            action()
        run.__name__ = name  # so an error is logged under this name, not 'run'
        return run

    # Main menu

    def run(self):
        main_options = [
            ("Load / refresh dataset (CSV -> clean -> SQLite)", self.load_dataset),
            ("View cleaned records (paged)", self.view_records),
            ("Data-cleaning report", self.cleaning_report),
            ("Search & filter baskets", self.search_filter),
            ("Add / update / delete records (CRUD)", self.crud_menu),
            ("SQL console (read-only) and example queries", self.sql_console),
            ("Statistics and analytics", self.analytics_menu),
            ("Algorithms: co-occurrence graph and top-k heap", self.algorithms_menu),
            ("Visualisations (charts)", self.charts),
            ("Export (CSV / Excel / dashboard)", self.export_menu),
            ("Activity log", self.activity_log),
        ]
        try:
            self.say("\nSupermarket Basket Data Management and AI-Ready Analytics System")
            if not self.app.db.is_loaded():
                self.say("The database is empty; choose option 1 to load the dataset.")
            while True:
                self.banner("MAIN MENU  |  " + self.status())
                for number, (label, _) in enumerate(main_options, start=1):
                    self.option(number, label)
                self.option(0, "Exit")
                choice = self.ask("Select an option", lambda s: parse_int(s, "Option", 0, len(main_options)))
                if choice == 0:
                    self.say("Goodbye.")
                    break
                self.run_safely(main_options[choice - 1][1])
        except (EOFError, KeyboardInterrupt):
            self.say("\nSession ended.")

    def status(self):
        if not self.app.db.is_loaded():
            return "database empty"
        o = self.app.analytics.overview()
        return f"{o['baskets']:,} baskets | {o['unique_members']:,} members | {o['unique_items']} items"

    # 1-3: Load, view, cleaning report

    def load_dataset(self):
        self.say(f"Loading {self.app.config.csv_path.name} ...")
        report = self.app.load_dataset()
        self.say("Done. Cleaning summary:")
        for line in self.app.cleaner.summary_lines(report):
            self.say("  " + line)

    def view_records(self):
        self.app.ensure_ready()
        size, page = self.app.config.page_size, 0
        total = self.app.db.scalar("SELECT COUNT(*) FROM basket_items")
        pages = math.ceil(total / size)
        while True:
            self.show(self.app.repository.list_lines(size, page * size), max_rows=size,
                      title=f"Cleaned basket lines, page {page + 1} of {pages:,}")
            cmd = self.ask("[n]ext / [p]revious / [q]uit").lower()
            if cmd.startswith("n") and (page + 1) * size < total:
                page += 1
            elif cmd.startswith("p") and page > 0:
                page -= 1
            elif cmd.startswith("q"):
                return

    def cleaning_report(self):
        if self.app.cleaning_report is None:
            raise BasketError("No cleaning report in this session; run option 1 first.")
        self.banner("DATA-CLEANING REPORT")
        for line in self.app.cleaner.summary_lines(self.app.cleaning_report):
            self.say("  " + line)
        if self.app.cleaning_report["duplicate_policy"] == "quantity":
            handling = "kept as quantity > 1"
        else:
            handling = "dropped (each kept once)"
        self.say(f"\nDuplicate handling: repeated member-date-item rows are {handling} "
                 "(policy set in config.ini).")

    # 4: Search

    def search_filter(self):
        self.app.ensure_ready()
        self.say("\nFilter criteria (combine any number; they are joined with AND):")
        for n, (label, _, _) in enumerate(SEARCH_CRITERIA, start=1):
            self.option(n, label)
        picks = self.ask("Enter the numbers to use, comma-separated (e.g. 2,9)", self._read_picks)
        values = {}
        for n in picks:
            label, argument, parser = SEARCH_CRITERIA[n - 1]
            values[argument] = self.ask(f"  {label}", parser)
        result = self.app.repository.filter_baskets(**values)
        # remember the filters too, so an export of this result says how it was made
        self.last_search = result.assign(filters_used="; ".join(f"{k}={v}" for k, v in values.items()))
        self.app.logger.log("filter_baskets", criteria=",".join(values), matches=len(result))
        self.show(result, title=f"{len(result):,} matching baskets")

    @staticmethod
    def _read_picks(text):
        """'2, 9' -> [2, 9]"""
        picks = set()
        try:
            for part in text.replace(" ", "").split(","):
                if part:
                    picks.add(int(part))
        except ValueError:
            raise BasketError("Enter numbers separated by commas, e.g. 2,9.") from None
        picks = sorted(picks)
        if not picks or picks[0] < 1 or picks[-1] > len(SEARCH_CRITERIA):
            raise BasketError(f"Choose numbers between 1 and {len(SEARCH_CRITERIA)}.")
        return picks

    # 5: Add / update / delete

    def crud_menu(self):
        self.app.ensure_ready()
        self.menu("RECORD MANAGEMENT (CRUD)", [
            ("Show a basket (by member and date)", self._crud_show),
            ("Add a new basket", self._crud_add_basket),
            ("Add an item to an existing basket", self._crud_add_item),
            ("Change a basket's date", self._crud_change_date),
            ("Change an item's quantity in a basket", self._crud_change_qty),
            ("Rename an item everywhere", self._crud_rename_item),
            ("Remove an item from a basket", self._crud_remove_item),
            ("Delete a whole basket", self._crud_delete_basket),
            ("Delete a member and all their baskets", self._crud_delete_member),
        ], back_label="Back to main menu")

    def ask_quantity(self, prompt="  Quantity"):
        return self.ask(prompt, lambda s: parse_int(s, "Quantity", 1, 99))

    def find_basket(self):
        """Ask for member and date; returns the basket's transaction_id."""
        member = self.ask("  Member number", parse_member_id)
        day = self.ask("  Basket date (YYYY-MM-DD or DD-MM-YYYY)", parse_date)
        txn_id = self.app.repository.find_basket(member, day)
        if txn_id is None:
            raise BasketError(f"Member {member} has no basket on {day}.")
        return txn_id

    def print_basket(self, txn_id):
        b = self.app.repository.get_basket(txn_id)
        self.say(f"  Basket {b['basket_ref']} (transaction {b['transaction_id']}): "
                 f"member {b['member_id']} on {b['txn_date']}")
        self.show(b["lines"])

    def _crud_show(self):
        self.print_basket(self.find_basket())

    def _crud_add_basket(self):
        member = self.ask("  Member number", parse_member_id)
        day = self.ask("  Basket date (YYYY-MM-DD or DD-MM-YYYY)", parse_date)
        items = {}
        while True:
            name = self.ask("  Item description", parse_item_name, optional=True, hint=" (Enter to finish)")
            if name is None:
                break
            items[name] = items.get(name, 0) + self.ask_quantity()
        txn_id = self.app.repository.add_basket(member, day, items)
        self.app.logger.log("add_basket", member=member, date=day, items=len(items))
        self.say("  Created.")
        self.print_basket(txn_id)

    def _crud_add_item(self):
        txn_id = self.find_basket()
        name = self.ask("  Item description", parse_item_name)
        qty = self.ask_quantity()
        self.app.repository.add_item_to_basket(txn_id, name, qty)
        self.app.logger.log("add_item_to_basket", transaction=txn_id, item=name, quantity=qty)
        self.print_basket(txn_id)

    def _crud_change_date(self):
        txn_id = self.find_basket()
        new_date = self.ask("  New date", parse_date)
        self.app.repository.update_basket_date(txn_id, new_date)
        self.app.logger.log("update_basket_date", transaction=txn_id, new_date=new_date)
        self.print_basket(txn_id)

    def _crud_change_qty(self):
        txn_id = self.find_basket()
        name = self.ask("  Item description", parse_item_name)
        qty = self.ask_quantity("  New quantity")
        self.app.repository.update_item_quantity(txn_id, name, qty)
        self.app.logger.log("update_item_quantity", transaction=txn_id, item=name, quantity=qty)
        self.print_basket(txn_id)

    def _crud_rename_item(self):
        old = self.ask("  Current item description", parse_item_name)
        new = self.ask("  New item description", parse_item_name)
        self.app.repository.rename_item(old, new)
        self.app.logger.log("rename_item", old=old, new=new)
        self.say(f"  Renamed '{old}' to '{new}'.")

    def _crud_remove_item(self):
        txn_id = self.find_basket()
        name = self.ask("  Item description to remove", parse_item_name)
        basket_gone = self.app.repository.remove_item_from_basket(txn_id, name)
        self.app.logger.log("remove_item_from_basket", transaction=txn_id, item=name, basket_deleted=basket_gone)
        if basket_gone:
            self.say("  Item removed; the basket is now empty, so it was deleted too.")
        else:
            self.say("  Item removed.")
            self.print_basket(txn_id)

    def _crud_delete_basket(self):
        txn_id = self.find_basket()
        self.print_basket(txn_id)
        if self.confirm("Delete this basket permanently?"):
            self.app.repository.delete_basket(txn_id)
            self.app.logger.log("delete_basket", transaction=txn_id)
            self.say("  Deleted.")
        else:
            self.say("  Cancelled.")

    def _crud_delete_member(self):
        member = self.ask("  Member number", parse_member_id)
        if self.confirm(f"Delete member {member} and ALL of their baskets?"):
            n = self.app.repository.delete_member(member)
            self.app.logger.log("delete_member", member=member, baskets=n)
            self.say(f"  Deleted member {member} and {n} basket(s).")
        else:
            self.say("  Cancelled.")

    # 6: SQL console

    def sql_console(self):
        self.app.ensure_ready()
        names = list(EXAMPLE_QUERIES)
        self.say("\nExample queries:")
        for n, key in enumerate(names, start=1):
            self.option(n, EXAMPLE_QUERIES[key][0])
        self.say("Tables: members, items, transactions, basket_items; views: v_basket_lines, v_basket_summary")
        text = self.ask("Enter an example number, or type your own SELECT statement")
        if text.isdigit():
            n = parse_int(text, "Example", 1, len(names))
            description, sql = EXAMPLE_QUERIES[names[n - 1]]
            self.say(f"\n-- {description}\n{sql}")
        else:
            sql = text
        result = self.app.repository.run_read_only_query(sql)
        self.app.logger.log("sql_query", rows=len(result), sql=" ".join(sql.split())[:120])
        self.show(result, max_rows=25)

    # 7: Statistics

    def analytics_menu(self):
        self.app.ensure_ready()
        a, n = self.app.analytics, self.app.config.top_n

        def overview():
            self.banner("OVERVIEW")
            for key, value in a.overview().items():
                shown = f"{value:,}" if isinstance(value, int) else str(value)
                self.say(f"  {key.replace('_', ' '):<34}{shown:>14}")

        def basket_sizes():
            self.show(a.basket_size_distribution(), max_rows=12, title="Basket sizes")
            self.show_values(a.basket_size_summary())

        def visit_gaps():
            self.say("\n  Days between a member's consecutive baskets:")
            self.show_values(a.visit_gap_summary())

        def also_bought():
            item = self.ask("  Item", parse_item_name)
            self.show(a.also_bought(item, n), title=f"Customers who bought '{item}' also bought:")

        def top_items():
            self.show(a.item_frequency(n), title="Top items")

        def least_items():
            self.show(a.item_frequency(n, True), title="Least frequent items")

        def top_members():
            self.show(a.member_activity(n), title="Most active members")

        def monthly():
            self.show(a.monthly_activity(), max_rows=24, title="Monthly activity")

        def weekday():
            self.show(a.weekday_activity(), title="Weekday activity")

        def repeat_purchases():
            self.show(a.repeat_purchase_by_item(top_n=n), title="Repeat-purchase rate")

        def item_pairs():
            self.show(a.item_pairs(n, self.app.config.min_pair_support), title="Top item pairs")

        def member_features():
            self.show(a.member_features(), title="Member features")

        reports = [  # (menu label, name used in the log, what to run)
            ("Overview (records, members, items, baskets)", "overview", overview),
            (f"Most frequently purchased items (top {n})", "top_items", top_items),
            (f"Least frequently purchased items (bottom {n})", "least_items", least_items),
            (f"Most active members (top {n})", "members", top_members),
            ("Monthly basket activity", "monthly", monthly),
            ("Weekday activity", "weekday", weekday),
            ("Basket-size distribution and summary", "basket_size", basket_sizes),
            ("Repeat purchases by item", "repeat", repeat_purchases),
            ("Days between visits", "visit_gaps", visit_gaps),
            ("Common item combinations (support, confidence, lift)", "pairs", item_pairs),
            ("Customers who bought X also bought...", "also_bought", also_bought),
            ("Member feature table (AI-ready, preview)", "features", member_features),
        ]
        options = []
        for label, log_name, action in reports:
            options.append((label, self.logged("analytics", "report", log_name, action)))
        self.menu("STATISTICS AND ANALYTICS", options, back_label="Back to main menu")

    # 8: Algorithms

    def algorithms_menu(self):
        self.app.ensure_ready()
        al, k = self.app.algorithms, self.app.config.top_k
        min_w = self.app.config.graph_min_edge_weight

        def top_k_lists():
            self.show(al.top_items(k), title=f"Top {k} items (bounded min-heap)")
            self.show(al.top_members(k), title=f"Top {k} members")
            self.show(al.largest_baskets(k), title=f"{k} largest baskets")
            self.show(al.top_pairs(k), title=f"Top {k} item pairs (graph edges)")

        def recommend_item():
            item = self.ask("  Item", parse_item_name)
            metric = self.ask("  Rank by confidence / lift / jaccard / count (Enter = confidence)", optional=True)
            metric = (metric or "confidence").lower()
            floor = min_w if metric == "lift" else 1  # lift is unreliable for rare pairs
            self.show(al.recommend(item, k, metric, min_count=floor),
                      title=f"Recommendations for '{item}' ranked by {metric}")

        def recommend_basket():
            text = self.ask("  Items already in the basket, comma-separated")
            items = [parse_item_name(p) for p in text.split(",") if p.strip()]
            self.say(f"\n  Suggested additions: {al.recommend_for_basket(items, 5)}")

        def shortest_path():
            a = self.ask("  From item", parse_item_name)
            b = self.ask("  To item", parse_item_name)
            strength = self.ask(f"  Minimum link strength (Enter = {min_w})",
                                lambda s: parse_int(s, "Strength", 1), optional=True)
            path = al.shortest_path(a, b, strength)
            if path:
                self.say(f"\n  {' -> '.join(path)}   ({len(path) - 1} hops)")
            else:
                self.say("\n  No path at this link strength.")

        def neighbourhood():
            item = self.ask("  Item", parse_item_name)
            hops = self.ask("  Hops (Enter = 2)", lambda s: parse_int(s, "Hops", 1, 6), optional=True) or 2
            self.show(al.neighbourhood(item, hops), max_rows=30,
                      title=f"Items within {hops} strong links of '{item}'")

        def significance():
            self.say(f"\n  Shuffling {self.app.config.null_model_permutations:,} times, "
                     "this can take around 15 seconds the first time ...")
            sig = al.association_significance()
            self.show(sig, max_rows=12, title="Pairs ranked by permutation p-value")
            a = sig.attrs
            self.say(f"\n  {int(sig['significant'].sum())} of {a['pairs_tested']} pairs are significant "
                     f"(p < {a['alpha']} / {a['pairs_tested']} = {a['bonferroni_threshold']:.6f}, Bonferroni). "
                     f"obs_to_expected = observed / expected by chance.")
            if not a["enough_shuffles"]:
                self.say(f"  Note: with {a['n_permutations']:,} shuffles the smallest possible p-value is "
                         f"{a['smallest_possible_p']:.6f}, so no pair can pass. Raise null_model_permutations "
                         "in config.ini.")

        def evaluation():
            ev = al.evaluate_recommenders()
            a = ev.attrs
            self.show(ev.pivot(index="strategy", columns="k", values="hit_rate").reset_index(),
                      title="Hit rate @k on later baskets (higher is better)")
            self.say(f"\n  {a['total_baskets']:,} baskets = {a['train_baskets']:,} training (before {a['cutoff_date']})"
                     f" + {a['test_baskets']:,} test + {a['test_excluded_single_item']} later baskets with one item")
            self.show(a["paired"], title="Confidence minus popularity on the same test baskets (95% interval)")

        def hub_items():
            self.show(al.hub_items(k), title="Hub items")

        def fragmentation():
            self.show(al.fragmentation_curve(), title="Connected components by minimum link weight")

        def benchmark():
            self.show(al.benchmark_topk(), max_rows=12, title="Top-10 selection time")

        actions = [  # (menu label, name used in the log, what to run)
            ("Top-k rankings with the bounded min-heap", "top_k_heap", top_k_lists),
            ("Recommend items for one item (graph neighbours)", "recommend", recommend_item),
            ("Recommend additions to a partial basket", "recommend_basket", recommend_basket),
            ("Hub items (weighted-degree centrality)", "hubs", hub_items),
            ("Shortest path between two items (BFS, fewest links)", "shortest_path_bfs", shortest_path),
            ("Item neighbourhood within N hops (BFS)", "neighbourhood_bfs", neighbourhood),
            ("Graph fragmentation vs link strength (components)", "components", fragmentation),
            ("Which pairs beat chance? (shuffle null model)", "significance", significance),
            ("Evaluate recommenders (chronological hold-out)", "evaluation", evaluation),
            ("Benchmark: heap vs sorting (timing)", "benchmark", benchmark),
        ]
        options = []
        for label, log_name, action in actions:
            options.append((label, self.logged("algorithm", "name", log_name, action)))
        self.menu("ALGORITHMS: CO-OCCURRENCE GRAPH AND TOP-K HEAP", options, back_label="Back to main menu")

    # 9: Charts

    def charts(self):
        self.app.ensure_ready()
        self.say("Generating charts (the statistical charts run the shuffle test and the hold-out evaluation)...")
        for path in self.app.generate_all_charts():
            self.say(f"  saved {path}")

    # 10: Export

    def export_menu(self):
        self.app.ensure_ready()
        app, exporter = self.app, self.app.exporter

        def filtered():
            if self.last_search is None or self.last_search.empty:
                raise BasketError("Run a search (option 4 on the main menu) with at least one match first.")
            path = exporter.to_csv(self.last_search, exporter.timestamped("filtered_baskets"))
            app.logger.log("export_filtered_csv", rows=len(self.last_search), file=path.name)
            self.say(f"  Saved {path}")

        def excel():
            path = exporter.to_excel(app.analytics_tables(), "basket_analytics_report")
            app.logger.log("export_excel", file=path.name)
            self.say(f"  Saved {path}")

        def dashboard():
            self.say("  Building dashboard (runs the statistical tests and draws all charts)...")
            self.say(f"  Saved {app.build_dashboard()}")

        def cleaned():
            for label, path in app.export_cleaned_dataset().items():
                self.say(f"  {label:<16}{path}")

        def db_records():
            self.say(f"  Saved {app.export_database_records()}")

        def features():
            path = exporter.to_csv(app.analytics.member_features(), "member_features")
            app.logger.log("export_member_features")
            self.say(f"  Saved {path}")

        def matrix():
            path = exporter.one_hot_matrix(app.algorithms.load_baskets())
            app.logger.log("export_one_hot")
            self.say(f"  Saved {path}")

        self.menu("EXPORT", [
            ("Last search result -> CSV", filtered),
            ("Analytics report -> Excel workbook", excel),
            ("Dashboard -> single HTML file", dashboard),
            ("Cleaned dataset, rejected rows and cleaning report", cleaned),
            ("Current database records -> CSV", db_records),
            ("Member feature table -> CSV (AI-ready)", features),
            ("Basket x item one-hot matrix -> CSV.gz (AI-ready)", matrix),
        ], back_label="Back to main menu")

    # 11: Activity log

    def activity_log(self):
        self.banner("RECENT ACTIVITY (newest last)")
        lines = self.app.logger.recent_activity(20)
        if not lines:
            lines = ["(nothing logged yet)"]
        for line in lines:
            self.say("  " + line)
