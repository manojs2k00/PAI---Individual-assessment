"""Tests for the statistics, the two data structures and the algorithms.

  AnalyticsTests  every statistic matches the numbers worked out by hand for the toy dataset
  HeapTests       TopKHeap gives the same answers as plain sorting, including ties and odd cases
  GraphTests      CoOccurrenceGraph counts pairs correctly, and agrees with the NetworkX library
  AlgorithmTests  recommendations, BFS paths, connected groups, the two shuffle tests, the
                  hold-out test and the timing benchmark
"""
import heapq
import random
import unittest

import networkx as nx

from basket_system.algorithms import AlgorithmService, CoOccurrenceGraph, TopKHeap, top_k
from basket_system.analytics import BasketAnalytics
from basket_system.config import BasketError
from basket_system.database import DatabaseManager
from basket_system.repository import BasketRepository
from tests.helpers import TempDirMixin, make_config, toy_db


class AnalyticsTests(unittest.TestCase):
    """BasketAnalytics on the toy dataset (answers in helpers.py)."""

    def setUp(self):
        db = toy_db()
        self.addCleanup(db.close)
        self.a = BasketAnalytics(db)

    def test_overview(self):
        o = self.a.overview()
        self.assertEqual((o["total_records_units"], o["basket_lines"], o["unique_members"],
                          o["unique_items"], o["baskets"]), (10, 9, 3, 4, 4))
        self.assertEqual((o["first_date"], o["last_date"]), ("2015-01-01", "2015-02-15"))
        self.assertAlmostEqual(o["avg_distinct_items_per_basket"], 9 / 4, places=3)
        self.assertAlmostEqual(o["avg_baskets_per_member"], 4 / 3, places=3)

    def test_item_frequency_and_least(self):
        top = self.a.item_frequency()
        self.assertEqual(dict(zip(top["item_name"], top["baskets"])), {"bread": 3, "milk": 3, "butter": 2, "eggs": 1})
        self.assertEqual(top.iloc[0]["item_name"], "bread")  # tie with milk broken alphabetically
        self.assertEqual(self.a.item_frequency(1, ascending=True).iloc[0]["item_name"], "eggs")
        milk = top.set_index("item_name").loc["milk"]
        self.assertEqual((milk["baskets"], milk["units"], milk["members"]), (3, 4, 2))

    def test_member_activity(self):
        m = self.a.member_activity()
        self.assertEqual(list(m["member_id"]), [1, 2, 3])
        self.assertEqual(list(m["baskets"]), [2, 1, 1])
        self.assertEqual(int(m.iloc[0]["units"]), 5)

    def test_monthly_weekday_daily(self):
        monthly = self.a.monthly_activity().set_index("month")
        self.assertEqual((monthly.loc["2015-01", "baskets"], monthly.loc["2015-02", "baskets"]), (3, 1))
        self.assertEqual(int(self.a.weekday_activity()["baskets"].sum()), 4)
        self.assertEqual(len(self.a.daily_activity("2015-01-05", "2015-12-31")), 2)

    def test_basket_sizes(self):
        d = self.a.basket_size_distribution().set_index("distinct_items")["baskets"]
        self.assertEqual((d[2], d[3]), (3, 1))
        s = self.a.basket_size_summary()
        self.assertEqual((s["mean_distinct_items"], s["median_distinct_items"], s["max_distinct_items"]), (2.25, 2.0, 3))
        self.assertEqual(s["pct_single_item_baskets"], 0.0)

    def test_pairs_and_metrics(self):
        pairs = self.a.item_pairs(10).set_index(["item_a", "item_b"])
        self.assertEqual(pairs.loc[("bread", "milk"), "baskets_together"], 2)
        self.assertEqual(len(pairs), 4)
        row = pairs.loc[("bread", "milk")]
        self.assertAlmostEqual(row["confidence_a_to_b"], 2 / 3, places=3)
        self.assertAlmostEqual(row["lift"], 2 * 4 / (3 * 3), places=3)  # N * together / (count_a * count_b)
        self.assertEqual(len(self.a.item_pairs(10, min_support=2)), 2)

    def test_also_bought(self):
        df = self.a.also_bought("Milk").set_index("item_name")
        self.assertEqual(df.loc["bread", "baskets_together"], 2)
        self.assertAlmostEqual(df.loc["bread", "confidence"], 2 / 3, places=3)
        with self.assertRaises(BasketError):
            self.a.also_bought("caviar")

    def test_repeat_purchase(self):
        df = self.a.repeat_purchase_by_item(min_buyers=1).set_index("item_name")
        self.assertEqual((df.loc["milk", "buyers"], df.loc["milk", "repeat_buyers"]), (2, 1))  # only member 1 repeats
        self.assertEqual(df.loc["eggs", "repeat_buyers"], 0)

    def test_visit_gaps(self):
        gaps = self.a.visit_gaps()
        self.assertEqual(list(gaps["gap_days"]), [9.0])  # only member 1 has two baskets
        self.assertEqual(self.a.visit_gap_summary()["median_days"], 9.0)

    def test_member_features(self):
        f = self.a.member_features().set_index("member_id")
        self.assertEqual((f.loc[1, "frequency_baskets"], f.loc[1, "total_units"], f.loc[1, "distinct_items"]), (2, 5, 3))
        self.assertEqual(f.loc[1, "mean_gap_days"], 9.0)
        self.assertEqual(f.loc[3, "recency_days"], 0)  # member 3 has the latest purchase in the data
        self.assertEqual(f.loc[1, "tenure_days"], 9)


class HeapTests(unittest.TestCase):
    """TopKHeap and top_k(), checked against sorted() and heapq on random data."""

    def test_matches_sorted_on_random_data(self):
        rng = random.Random(0)
        for trial in range(25):
            data = [(f"i{n:03d}", rng.randint(0, 20)) for n in range(rng.randint(1, 80))]
            k = rng.randint(1, 12)
            expected = sorted(data, key=lambda x: (-x[1], x[0]))[:k]  # earlier arrival wins ties
            self.assertEqual(top_k(data, k), expected, f"trial {trial}")

    def test_edge_cases(self):
        h = TopKHeap(3)
        self.assertEqual(h.results(), [])
        for score, label in [(1, "a"), (2, "b"), (3, "c"), (0, "z")]:
            h.push(score, label)
        self.assertEqual([p for _, p in h.results()], ["c", "b", "a"])  # 'z' never got in
        with self.assertRaises(ValueError):
            TopKHeap(0)

    def test_matches_heapq_nlargest_with_repeated_values(self):
        rng = random.Random(3)
        for trial in range(25):
            values = [rng.randint(0, 5) for _ in range(rng.randint(0, 60))]  # lots of ties
            for k in (1, 3, len(values) or 1, len(values) + 4):
                got = [score for _, score in top_k(((n, v) for n, v in enumerate(values)), k)]
                self.assertEqual(got, heapq.nlargest(k, values), f"trial {trial}, k={k}")
                self.assertEqual(got, sorted(values, reverse=True)[:k])

    def test_k_bigger_than_input_empty_input_and_bad_k(self):
        self.assertEqual(top_k([], 3), [])
        self.assertEqual(top_k([("a", 1), ("b", 2)], 5), [("b", 2), ("a", 1)])
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                TopKHeap(bad)

    def test_never_holds_more_than_k_and_root_is_weakest(self):
        h = TopKHeap(4)
        for n in range(100):
            h.push(random.Random(n).random(), n)
            self.assertLessEqual(len(h.heap), 4)
        self.assertEqual(h.heap[0][0], min(score for score, _ in h.results()))

    def test_unorderable_payloads_are_safe(self):
        h = TopKHeap(2)
        for i in range(5):
            h.push(1, {"id": i})  # dicts can't be compared, so this would fail without the arrival number
        self.assertEqual(len(h.results()), 2)


class GraphTests(unittest.TestCase):
    """CoOccurrenceGraph built from four small baskets."""

    def setUp(self):
        self.g = CoOccurrenceGraph([["milk", "bread"], ["milk", "butter", "milk"],
                                    ["milk", "bread", "butter"], ["eggs", "bread"]])

    def test_weights_degrees_density(self):
        g = self.g
        self.assertEqual((g.weight("bread", "milk"), g.weight("milk", "bread")), (2, 2))
        self.assertEqual(g.weight("eggs", "milk"), 0)
        self.assertEqual({i: g.weighted_degree(i) for i in g.nodes}, {"bread": 4, "butter": 3, "eggs": 1, "milk": 4})
        self.assertEqual((g.degree("milk"), g.edge_count, g.n_baskets), (2, 4, 4))
        self.assertAlmostEqual(g.density, 4 / 6)
        self.assertEqual(g.node_count("milk"), 3)  # milk twice in one basket still counts once

    def test_edges_listed_once_and_filtered(self):
        self.assertEqual(len(list(self.g.edges())), 4)
        self.assertEqual(len(list(self.g.edges(min_weight=2))), 2)

    def test_no_self_loops_and_weights_are_symmetric(self):
        g = self.g
        for a in g.nodes:
            self.assertNotIn(a, g.neighbours(a))
            for b, w in g.neighbours(a).items():
                self.assertEqual(g.weight(b, a), w)

    def test_pair_counted_once_per_basket_even_with_repeats(self):
        g = CoOccurrenceGraph([["milk", "milk", "bread", "bread", "bread"]])
        self.assertEqual(g.weight("milk", "bread"), 1)
        self.assertEqual(g.edge_count, 1)

    def test_empty_basket_ignored(self):
        g = CoOccurrenceGraph()
        g.add_basket([])
        self.assertEqual(g.n_baskets, 0)

    def test_agrees_with_networkx(self):
        nxg = nx.Graph()
        for a, b, w in self.g.edges():
            nxg.add_edge(a, b, weight=w)
        self.assertEqual(nxg.number_of_edges(), self.g.edge_count)
        for item in self.g.nodes:
            self.assertEqual(nxg.degree(item, weight="weight"), self.g.weighted_degree(item))
        self.assertEqual(nx.shortest_path_length(nxg, "eggs", "butter"), 2)  # eggs - bread - butter


class AlgorithmTests(TempDirMixin, unittest.TestCase):
    """AlgorithmService on the toy database, plus two tiny hand-made databases."""

    def setUp(self):
        super().setUp()
        self.db = toy_db()
        self.addCleanup(self.db.close)
        self.al = AlgorithmService(self.db, make_config(self.tmp))

    def db_with(self, baskets):
        """A fresh in-memory database holding only these baskets: [(member, date, {item: qty}), ...]."""
        db = DatabaseManager(":memory:")
        self.addCleanup(db.close)
        db.create_schema()
        repo = BasketRepository(db)
        for member, day, items in baskets:
            repo.add_basket(member, day, items)
        return db

    def test_graph_matches_sql_pair_counts(self):
        sql = BasketAnalytics(self.db).item_pairs(100)
        g = self.al.graph()
        for r in sql.itertuples():
            self.assertEqual(g.weight(r.item_a, r.item_b), r.baskets_together)
        self.assertEqual(g.edge_count, len(sql))

    def test_top_k_methods(self):
        self.assertEqual(list(self.al.top_items(2)["item_name"]), ["bread", "milk"])
        self.assertEqual(list(self.al.top_members(1)["member_id"]), [1])
        self.assertEqual(self.al.largest_baskets(1).iloc[0]["distinct_items"], 3)
        self.assertEqual(self.al.top_pairs(1).iloc[0]["baskets_together"], 2)
        self.assertEqual(self.al.hub_items(1).iloc[0]["weighted_degree"], 4)

    def test_recommend(self):
        rec = self.al.recommend("milk", 5)
        self.assertEqual(set(rec["recommended_item"]), {"bread", "butter"})
        self.assertAlmostEqual(rec.iloc[0]["confidence"], 2 / 3, places=3)
        with self.assertRaisesRegex(BasketError, "not in the co-occurrence graph"):
            self.al.recommend("caviar")
        with self.assertRaisesRegex(BasketError, "metric must be one of"):
            self.al.recommend("milk", metric="magic")

    def test_recommend_for_basket_excludes_items_already_present(self):
        out = self.al.recommend_for_basket(["milk", "bread"], 5)
        self.assertNotIn("milk", out)
        self.assertNotIn("bread", out)
        self.assertIn("butter", out)

    def test_shortest_path_and_neighbourhood(self):
        self.assertEqual(self.al.shortest_path("eggs", "butter", 1), ["eggs", "bread", "butter"])
        self.assertIsNone(self.al.shortest_path("eggs", "butter", 2))  # eggs only has a weight-1 link
        self.assertEqual(self.al.shortest_path("milk", "milk"), ["milk"])
        hood = self.al.neighbourhood("eggs", hops=1, min_weight=1)
        self.assertEqual(list(hood["item_name"]), ["bread"])

    def test_components_and_fragmentation(self):
        self.assertEqual(len(self.al.connected_components(1)), 1)
        groups = self.al.connected_components(2)
        self.assertEqual(sorted(len(g) for g in groups), [1, 3])  # {bread, milk, butter} and {eggs}
        curve = self.al.fragmentation_curve((1, 2, 3))
        self.assertEqual(list(curve["components"]), [1, 2, 4])  # no edge reaches weight 3

    def test_graph_rebuilds_after_crud(self):
        before = self.al.graph()
        self.assertIs(before, self.al.graph())  # cached while nothing changes
        BasketRepository(self.db).add_basket(7, "2016-01-01", {"milk": 1, "tea": 1})
        after = self.al.graph()
        self.assertIsNot(before, after)
        self.assertEqual(after.weight("milk", "tea"), 1)

    def test_bfs_counts_links_not_link_strength(self):
        # a-d bought together once (weak), but a-b and b-d five times each (strong)
        baskets = [(1, "2015-01-01", {"a": 1, "d": 1})]
        for n in range(5):
            baskets += [(10 + n, "2015-01-01", {"a": 1, "b": 1}), (20 + n, "2015-01-01", {"b": 1, "d": 1})]
        al = AlgorithmService(self.db_with(baskets), make_config(self.tmp))
        self.assertEqual(al.shortest_path("a", "d", 1), ["a", "d"])  # fewest links, though the link is weak
        self.assertEqual(al.shortest_path("a", "d", 2), ["a", "b", "d"])  # weak link filtered out

    def test_null_model_is_deterministic_and_well_formed(self):
        a = self.al.association_significance(n_permutations=30, seed=1, min_support=1)
        b = self.al.association_significance(n_permutations=30, seed=1, min_support=1)
        self.assertTrue(a.equals(b))
        for col in ("observed", "expected_by_chance", "obs_to_expected", "z_score", "p_value", "significant"):
            self.assertIn(col, a.columns)
        self.assertEqual(len(a), 4)
        self.assertTrue(((a["p_value"] >= 1 / 31) & (a["p_value"] <= 1)).all())
        # 30 shuffles can't give a p-value below 1/31, far above 0.05/4, so nothing may be called significant
        self.assertFalse(a.attrs["enough_shuffles"])
        self.assertFalse(a["significant"].any())
        self.assertEqual(a.attrs["pairs_tested"], 4)

    def test_null_model_matches_hand_worked_probability(self):
        # Two baskets {a, b} and {c, d}. Dealing a, b, c, d into two baskets of two at random
        # puts a with b in 1 of 3 ways, so a+b is expected 1/3 of a time and reaches its
        # observed count (1) in about 1/3 of the shuffles.
        db = self.db_with([(1, "2015-01-01", {"a": 1, "b": 1}), (2, "2015-01-02", {"c": 1, "d": 1})])
        sig = AlgorithmService(db, make_config(self.tmp)).association_significance(
            n_permutations=6000, seed=3, min_support=1)
        row = sig[(sig.item_a == "a") & (sig.item_b == "b")].iloc[0]
        self.assertAlmostEqual(row["expected_by_chance"], 1 / 3, delta=0.03)
        self.assertAlmostEqual(row["p_value"], 1 / 3, delta=0.03)
        self.assertAlmostEqual(row["obs_to_expected"], 1 / row["expected_by_chance"], delta=0.01)

    def test_duplicate_row_check(self):
        out = self.al.duplicate_row_check(n_shuffles=50, seed=1)
        self.assertEqual((out["raw_rows"], out["basket_item_lines"], out["observed_repeats"]), (10, 9, 1))
        self.assertGreaterEqual(out["expected_repeats_mean"], 0)

    def test_evaluation_shape(self):
        ev = self.al.evaluate_recommenders(k_values=(1, 2), test_fraction=0.5, seed=1)
        self.assertEqual(set(ev["strategy"]), {"popularity", "confidence", "lift", "random"})
        self.assertTrue(((ev["hit_rate"] >= 0) & (ev["hit_rate"] <= 1)).all())
        paired = ev.attrs["paired"]
        for r in paired.itertuples():
            conf = ev[(ev.strategy == "confidence") & (ev.k == r.k)]["hit_rate"].iloc[0]
            pop = ev[(ev.strategy == "popularity") & (ev.k == r.k)]["hit_rate"].iloc[0]
            self.assertAlmostEqual(r.confidence_minus_popularity, conf - pop, places=3)
            self.assertLessEqual(r.ci95_low, r.ci95_high)

    def test_evaluation_accounts_for_every_basket(self):
        BasketRepository(self.db).add_basket(9, "2016-01-01", {"tea": 3})  # a later basket with one distinct item
        ev = self.al.evaluate_recommenders(k_values=(1,), test_fraction=0.4, seed=1)
        a = ev.attrs
        self.assertEqual((a["total_baskets"], a["train_baskets"], a["test_baskets"], a["test_excluded_single_item"]),
                         (5, 3, 1, 1))
        self.assertEqual(a["cutoff_date"], "2015-02-15")

    def test_evaluation_never_splits_one_day(self):
        # 5 baskets, 20% test would cut between the two 2015-01-01 baskets: the cut moves to the start of that day
        BasketRepository(self.db).add_basket(9, "2016-01-01", {"tea": 3})
        ev = self.al.evaluate_recommenders(k_values=(1,), test_fraction=0.8, seed=1)
        self.assertEqual(ev.attrs["train_baskets"], 0)
        self.assertEqual(ev.attrs["cutoff_date"], "2015-01-01")

    def test_benchmark_runs(self):
        df = AlgorithmService.benchmark_topk(sizes=(500,), k=5, repeats=1)
        self.assertEqual(len(df), 3)
        self.assertEqual(set(df.columns), {"n", "k", "method", "median_seconds", "runs"})


if __name__ == "__main__":
    unittest.main()
