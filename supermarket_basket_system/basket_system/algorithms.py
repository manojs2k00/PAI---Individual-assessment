"""The two data structures and associated algorithms.

Notation: V (items), E (edges), B (baskets); m is number of distinct items in a basket.
  build the graph - O(sum of m^2)  each unordered pair once per basket, m(m-1)/2 of them
  top-k using a heap - O(n log k) time, O(k) memory
  Item recommendation - O(deg(item) * log k)
  Basket recommendation - O(sum of deg(a) for a in basket) + O(c log k)
  BFS fewest-links path - O(V + E)
  connected components - O(V + E)
  pair shuffle test - O(P * B * V^2) For each of P shuffles, a matrix multiplication is performed between a basket matrix and an item matrix.
  Checking duplicated rows - O(P * R log R) for R raw rows
"""
import heapq
import itertools
import math
import random
import statistics
import time
from collections import deque

import numpy as np
import pandas as pd

from .config import BasketError, parse_item_name


class CoOccurrenceGraph:
    """Items are nodes; an edge's weight is the number of baskets holding both items.

    Stored as a dict of dicts:  adj["yogurt"]["whole milk"] == adj["whole milk"]["yogurt"] == 167

    Undirected because "bought together" has no direction (confidence, which does, is
    worked out from the counts when needed). I used a dict of dicts rather than a V x V
    matrix because most item pairs are never bought together, so the matrix would be
    mostly zeros. This way it's O(V + E) memory, O(1) to look up an edge and O(degree)
    to list an item's neighbours, which is what the recommender and BFS both need.
    """

    def __init__(self, baskets=()):
        self.adj = {}
        self.basket_count = {}  # item -> number of baskets that contain it
        self.n_baskets = 0
        for basket in baskets:
            self.add_basket(basket)

    def add_basket(self, items):
        """Add one basket: every pair of items in it gets +1 on its edge."""
        unique = sorted(set(items))  # sorted so the result is always the same
        if not unique:
            return
        self.n_baskets += 1
        for item in unique:
            self.basket_count[item] = self.basket_count.get(item, 0) + 1
            self.adj.setdefault(item, {})
        for a, b in itertools.combinations(unique, 2):
            self.adj[a][b] = self.adj[a].get(b, 0) + 1
            self.adj[b][a] = self.adj[b].get(a, 0) + 1

    @property
    def nodes(self):
        return sorted(self.adj)

    def has_node(self, item):
        return item in self.adj

    def node_count(self, item):
        """Number of baskets containing the item."""
        return self.basket_count.get(item, 0)

    def neighbours(self, item):
        return self.adj.get(item, {})

    def weight(self, a, b):
        return self.adj.get(a, {}).get(b, 0)

    def degree(self, item):
        """How many different items it was bought with."""
        return len(self.adj.get(item, {}))

    def weighted_degree(self, item):
        """Total of all its edge weights - a simple 'how connected is this item' score."""
        return sum(self.adj.get(item, {}).values())

    def edges(self, min_weight=1):
        """Each edge once, as (a, b, weight) with a < b."""
        for a in sorted(self.adj):
            for b, w in self.adj[a].items():
                if a < b and w >= min_weight:
                    yield a, b, w

    @property
    def edge_count(self):
        return sum(len(nbrs) for nbrs in self.adj.values()) // 2

    @property
    def density(self):
        """Edges that exist / edges that could exist."""
        v = len(self.adj)
        return 0.0 if v < 2 else self.edge_count / (v * (v - 1) / 2)


class TopKHeap:
    """The k best scores seen so far, kept in a min-heap of size k.

    Used instead of sorting everything so rows can stream in from a SQL cursor:
    O(n log k) time and only k entries in memory.

    Entries are (score, -arrival_number, payload): on a tie the earlier arrival wins, and
    payloads (dicts, tuples...) never get compared with each other.
    """

    def __init__(self, k):
        if k < 1:
            raise ValueError("k must be at least 1")
        self.k = k
        self.heap = []
        self.arrivals = itertools.count()

    def push(self, score, payload):
        entry = (score, -next(self.arrivals), payload)
        if len(self.heap) < self.k:
            heapq.heappush(self.heap, entry)
        elif entry > self.heap[0]:  # better than the weakest of the current top k
            heapq.heapreplace(self.heap, entry)

    def results(self):
        """The top k as (score, payload), best first."""
        return [(score, payload) for score, _, payload in sorted(self.heap, reverse=True)]


def top_k(scored, k):
    """Top k of (label, score) pairs, using the heap."""
    heap = TopKHeap(k)
    for label, score in scored:
        heap.push(score, label)
    return [(label, score) for score, label in heap.results()]


class AlgorithmService:
    def __init__(self, db, config):
        self.db = db
        self.config = config
        self._graph = None
        self._graph_built_at = -1  # value of db.changes when the graph was built
        self._significance_cache = {}  # the shuffle test is slow, so keep the last result

    # The graph

    def load_baskets(self):
        """All baskets in date order, as (transaction_id, txn_date, items) tuples."""
        cur = self.db.execute("""
            SELECT t.transaction_id, t.txn_date, i.item_name
            FROM basket_items bi
            JOIN transactions t ON t.transaction_id = bi.transaction_id
            JOIN items i        ON i.item_id = bi.item_id
            ORDER BY t.txn_date, t.transaction_id, i.item_name""")
        baskets = []
        # rows arrive sorted by basket, so groupby gives one group per basket
        for txn_id, rows in itertools.groupby(cur, key=lambda r: r[0]):
            rows = list(rows)
            baskets.append((txn_id, rows[0][1], tuple(r[2] for r in rows)))
        return baskets

    def graph(self, rebuild=False):
        """The co-occurrence graph. It's only rebuilt if the data has changed since last time."""
        if rebuild or self._graph is None or self._graph_built_at != self.db.changes:
            self._graph = CoOccurrenceGraph(items for _, _, items in self.load_baskets())
            self._graph_built_at = self.db.changes
        return self._graph

    def _find_item(self, g, item):
        name = parse_item_name(item)
        if not g.has_node(name):
            raise BasketError(f"Item '{name}' is not in the co-occurrence graph.")
        return name

    # Top-k rankings (heap)

    def top_items(self, k=None):
        g, k = self.graph(), k or self.config.top_k
        ranked = top_k(((item, g.node_count(item)) for item in g.nodes), k)
        return pd.DataFrame(ranked, columns=["item_name", "baskets"])

    def top_members(self, k=None):
        """Most active members. Rows go from the SQL cursor straight into the heap."""
        k = k or self.config.top_k
        cur = self.db.execute("SELECT member_id, COUNT(*) FROM transactions GROUP BY member_id ORDER BY member_id")
        ranked = top_k(((str(member), n) for member, n in cur), k)
        return pd.DataFrame(ranked, columns=["member_id", "baskets"]).astype({"member_id": int})

    def largest_baskets(self, k=None):
        k = k or self.config.top_k
        cur = self.db.execute("SELECT basket_ref, COUNT(*) FROM v_basket_lines "
                              "GROUP BY transaction_id ORDER BY transaction_id")
        return pd.DataFrame(top_k(cur, k), columns=["basket_ref", "distinct_items"])

    def top_pairs(self, k=None):
        g, k = self.graph(), k or self.config.top_k
        ranked = top_k(((f"{a} + {b}", w) for a, b, w in g.edges()), k)
        return pd.DataFrame(ranked, columns=["item_pair", "baskets_together"])

    def hub_items(self, k=None):
        """Items most connected to everything else (weighted degree)."""
        g, k = self.graph(), k or self.config.top_k
        ranked = top_k(((item, g.weighted_degree(item)) for item in g.nodes), k)
        out = pd.DataFrame(ranked, columns=["item_name", "weighted_degree"])
        out["distinct_partners"] = out["item_name"].map(g.degree)
        return out

    # Recommendations

    @staticmethod
    def _pair_scores(g, a, b, together):
        count_a, count_b, n = g.node_count(a), g.node_count(b), g.n_baskets
        return {"confidence": together / count_a,
                "lift": together * n / (count_a * count_b),
                "jaccard": together / (count_a + count_b - together),
                "count": float(together)}

    def recommend(self, item, k=None, metric="confidence", min_count=1):
        """Items most often bought with `item`, ranked by the chosen metric."""
        metrics = ("confidence", "lift", "jaccard", "count")
        if metric not in metrics:
            raise BasketError(f"metric must be one of {metrics}")
        g, k = self.graph(), k or self.config.top_k
        name = self._find_item(g, item)
        heap = TopKHeap(k)
        for other in sorted(g.neighbours(name)):
            together = g.weight(name, other)
            if together >= min_count:
                heap.push(self._pair_scores(g, name, other, together)[metric], other)
        rows = []
        for _, other in heap.results():
            together = g.weight(name, other)
            s = self._pair_scores(g, name, other, together)
            rows.append({"recommended_item": other, "baskets_together": together,
                         "confidence": round(s["confidence"], 4), "lift": round(s["lift"], 3),
                         "jaccard": round(s["jaccard"], 4)})
        return pd.DataFrame(rows, columns=["recommended_item", "baskets_together", "confidence", "lift", "jaccard"])

    def recommend_for_basket(self, basket, k=5, strategy="confidence", graph=None, min_pair_count=None):
        """Suggest items to add to a half-filled basket.

        Each item already in the basket 'votes' for its graph neighbours and the votes are
        added up. strategy can be 'confidence', 'lift' or 'popularity' (the baseline).
        """
        g = graph or self.graph()
        items = [parse_item_name(i) for i in basket]
        min_pair = self.config.graph_min_edge_weight if min_pair_count is None else min_pair_count

        scores = {}
        if strategy == "popularity":
            scores = {i: float(g.node_count(i)) for i in g.nodes}
        else:
            for a in items:
                if not g.has_node(a):
                    continue
                count_a = g.node_count(a)
                for c, together in g.neighbours(a).items():
                    if c in items:
                        continue
                    if strategy == "confidence":
                        scores[c] = scores.get(c, 0.0) + together / count_a
                    elif strategy == "lift" and together >= min_pair:  # lift is noisy for rare pairs
                        scores[c] = scores.get(c, 0.0) + together * g.n_baskets / (count_a * g.node_count(c))

        heap = TopKHeap(k)
        for candidate in sorted(scores):
            if candidate not in items:
                heap.push(scores[candidate], candidate)
        return [item for _, item in heap.results()]

    # Graph traversal

    def shortest_path(self, a, b, min_weight=None):
        """Breadth-first search from a to b, only using links bought together at least min_weight times.

        BFS finds the path with the FEWEST links. It does not look for the strongest chain:
        a link's weight only decides whether the link may be used at all."""
        g = self.graph()
        a, b = self._find_item(g, a), self._find_item(g, b)
        min_weight = self.config.graph_min_edge_weight if min_weight is None else min_weight
        came_from = {a: None}
        queue = deque([a])
        while queue:
            current = queue.popleft()
            if current == b:  # walk back to the start to get the path
                path = []
                while current is not None:
                    path.append(current)
                    current = came_from[current]
                return path[::-1]
            for nxt, w in sorted(g.neighbours(current).items()):
                if w >= min_weight and nxt not in came_from:
                    came_from[nxt] = current
                    queue.append(nxt)
        return None

    def neighbourhood(self, item, hops=2, min_weight=None):
        """Every item reachable within `hops` strong links, with its distance (BFS)."""
        g = self.graph()
        start = self._find_item(g, item)
        min_weight = self.config.graph_min_edge_weight if min_weight is None else min_weight
        distance = {start: 0}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            if distance[current] == hops:
                continue
            for nxt, w in g.neighbours(current).items():
                if w >= min_weight and nxt not in distance:
                    distance[nxt] = distance[current] + 1
                    queue.append(nxt)
        rows = [(i, d) for i, d in distance.items() if i != start]
        rows.sort(key=lambda r: (r[1], r[0]))  # nearest first, then by name
        return pd.DataFrame(rows, columns=["item_name", "hops"])

    def connected_components(self, min_weight=1):
        """Groups of items linked to each other, ignoring links weaker than min_weight (DFS)."""
        g, seen, groups = self.graph(), set(), []
        for start in g.nodes:
            if start in seen:
                continue
            stack, group = [start], []
            seen.add(start)
            while stack:
                current = stack.pop()
                group.append(current)
                for nxt, w in g.neighbours(current).items():
                    if w >= min_weight and nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            groups.append(sorted(group))
        return sorted(groups, key=len, reverse=True)

    def fragmentation_curve(self, thresholds=(1, 2, 5, 10, 20, 40, 80)):
        """How the graph breaks apart as weak links are removed."""
        g, rows = self.graph(), []
        for t in thresholds:
            groups = self.connected_components(t)
            edges_kept = len(list(g.edges(t)))
            isolated = len([grp for grp in groups if len(grp) == 1])
            rows.append({"min_edge_weight": t, "edges_kept": edges_kept, "components": len(groups),
                         "largest_component": len(groups[0]), "isolated_items": isolated})
        return pd.DataFrame(rows)

    # Do the pairs beat chance?

    def _shuffle_setup(self):
        """Baskets as numbers for the shuffle tests: every distinct item in every basket
        becomes one entry in `flat`, and `basket_of[i]` says which basket entry i sits in."""
        baskets = [items for _, _, items in self.load_baskets()]
        all_items = []
        for basket in baskets:
            all_items.extend(basket)
        names = sorted(set(all_items))
        code = {name: n for n, name in enumerate(names)}  # item name -> column number
        flat = np.array([code[i] for i in all_items])
        basket_of = np.repeat(np.arange(len(baskets)), [len(b) for b in baskets])
        return names, code, flat, basket_of

    def association_significance(self, n_permutations=None, seed=None, min_support=None, alpha=0.05):
        """Which frequent pairs are bought together more often than chance?

        Lift isn't enough: baskets are small, so even unrelated items can show lift below 1.
        Null model: shuffle the (basket, item) entries, keeping every basket's size and every
        item's basket count, so only which items sit together is random.

        p_value = share of shuffles that matched or beat the observed count (+1 so it's never 0).
        Bonferroni: significant only if p_value < alpha / pairs_tested, so the smallest possible
        p, 1 / (shuffles + 1), must be below that or nothing can pass (checked in attrs).
        """
        rounds = n_permutations or self.config.null_model_permutations
        seed = self.config.random_seed if seed is None else seed
        min_support = self.config.min_pair_support if min_support is None else min_support
        g = self.graph()
        key = (rounds, seed, min_support, alpha, self.db.changes)
        if self._significance_cache.get("key") == key:
            return self._significance_cache["result"].copy()
        pairs = list(g.edges(min_support))
        if not pairs:
            return pd.DataFrame()

        names, code, flat, basket_of = self._shuffle_setup()
        first = np.array([code[a] for a, _, _ in pairs])
        second = np.array([code[b] for _, b, _ in pairs])
        observed = np.array([w for _, _, w in pairs])
        presence = np.zeros((basket_of.max() + 1, len(names)), dtype=np.float32)  # basket x item, 1 = present
        total = np.zeros(len(pairs))
        total_sq = np.zeros(len(pairs))
        reached = np.zeros(len(pairs))  # shuffles where the count was at least the observed one
        rng = np.random.default_rng(seed)
        for _ in range(rounds):
            presence[:] = 0
            presence[basket_of, rng.permutation(flat)] = 1
            counts = (presence.T @ presence)[first, second]  # [i, j] = baskets holding both i and j
            total += counts
            total_sq += counts * counts
            reached += counts >= observed

        mean = total / rounds
        std = np.sqrt(np.maximum(total_sq / rounds - mean * mean, 0.0))
        p_value = (reached + 1) / (rounds + 1)
        threshold = alpha / len(pairs)
        rows = []
        for n, (a, b, w) in enumerate(pairs):
            raw_lift = w * g.n_baskets / (g.node_count(a) * g.node_count(b))
            obs_to_expected = float("nan")
            if mean[n] > 0:
                obs_to_expected = round(w / mean[n], 3)
            z_score = float("nan")
            if std[n] > 0:
                z_score = round((w - mean[n]) / std[n], 2)
            rows.append({"item_a": a, "item_b": b, "observed": w,
                         "expected_by_chance": round(mean[n], 2), "std": round(std[n], 2),
                         "raw_lift": round(raw_lift, 3), "obs_to_expected": obs_to_expected,
                         "z_score": z_score, "p_value": float(f"{p_value[n]:.3g}"),
                         "significant": bool(p_value[n] < threshold)})
        df = pd.DataFrame(rows).sort_values(["p_value", "z_score", "observed"], ascending=[True, False, False])
        df = df.reset_index(drop=True)
        smallest_p = 1 / (rounds + 1)
        df.attrs.update({"n_permutations": rounds, "seed": seed, "pairs_tested": len(pairs),
                         "min_support": min_support, "alpha": alpha, "bonferroni_threshold": threshold,
                         "smallest_possible_p": smallest_p,
                         "enough_shuffles": smallest_p < threshold,
                         "p_method": "one-sided empirical permutation p-value, (1 + reached) / (1 + shuffles)"})
        self._significance_cache = {"key": key, "result": df}
        return df.copy()

    def duplicate_row_check(self, n_shuffles=None, seed=None):
        """Could the repeated member-date-item rows just be chance?

        Same idea as the pair test, but on raw rows (quantity 3 = 3 rows): shuffle them between
        baskets, keeping each basket's and each item's row count, and count how many land on an
        item already in that basket. Limitation: the CSV has no quantity column, so this can't
        prove the repeats are real purchases - only whether there are unusually many of them.
        """
        rounds = n_shuffles or self.config.repeat_check_shuffles
        seed = self.config.random_seed if seed is None else seed
        rows = self.db.execute("""SELECT transaction_id, item_id, quantity FROM basket_items
                                  ORDER BY transaction_id, item_id""").fetchall()
        if not rows:
            return {}
        quantities = [r[2] for r in rows]
        basket = np.repeat([r[0] for r in rows], quantities)  # one entry per raw row
        items = np.repeat([r[1] for r in rows], quantities)
        observed = len(items) - len(rows)  # extra rows beyond the first of each item in a basket
        rng = np.random.default_rng(seed)
        width = int(items.max()) + 1
        shuffled = []
        for _ in range(rounds):
            pair_ids = basket * width + rng.permutation(items)  # one number per (basket, item) pair
            shuffled.append(len(items) - len(np.unique(pair_ids)))  # rows landing on an item already there
        shuffled = np.array(shuffled)
        expected_mean, expected_std = shuffled.mean(), shuffled.std()
        per_item = self.db.query_df("""SELECT item_id, SUM(quantity) AS row_count, SUM(quantity - 1) AS repeats
                                       FROM basket_items GROUP BY item_id""")
        correlation = per_item["repeats"].corr(per_item["row_count"])
        return {"raw_rows": int(len(items)), "basket_item_lines": len(rows), "observed_repeats": int(observed),
                "shuffles": rounds, "seed": seed, "expected_repeats_mean": round(float(expected_mean), 1),
                "expected_repeats_std": round(float(expected_std), 1),
                "z_score": round(float((observed - expected_mean) / expected_std), 2),
                "correlation_repeats_vs_popularity": round(float(correlation), 3)}

    # Testing the recommender

    def evaluate_recommenders(self, k_values=(1, 3, 5, 10), test_fraction=None, seed=None):
        """Hold-out test: build the graph from earlier baskets, test on later ones.

        Split by date so no test-day basket leaks into training. In each test basket (2+ items)
        one item is hidden and every strategy guesses it from the rest, so all face the same
        cases. attrs["paired"] compares confidence with popularity on those same cases.
        """
        fraction = self.config.eval_test_fraction if test_fraction is None else test_fraction
        seed = self.config.random_seed if seed is None else seed
        baskets = self.load_baskets()  # already in date order
        cut = int(len(baskets) * (1 - fraction))
        while 0 < cut < len(baskets) and baskets[cut - 1][1] == baskets[cut][1]:
            cut -= 1  # move the cut back to the start of that day
        train = [items for _, _, items in baskets[:cut]]
        later = [items for _, _, items in baskets[cut:]]
        test = [items for items in later if len(items) >= 2]
        accounting = {"total_baskets": len(baskets), "train_baskets": len(train),
                      "test_baskets": len(test), "test_excluded_single_item": len(later) - len(test),
                      "cutoff_date": baskets[cut][1] if cut < len(baskets) else None}
        if len(train) + len(test) + accounting["test_excluded_single_item"] != len(baskets):
            raise BasketError("Evaluation split lost some baskets.")

        g = CoOccurrenceGraph(train)
        n_items = len(g.nodes)
        rng = random.Random(seed)
        strategies = ("popularity", "confidence", "lift")
        hits = {(s, k): [] for s in strategies for k in k_values}  # 1/0 per test basket
        random_hits = {k: 0.0 for k in k_values}  # expected hits for random guessing

        for items in test:
            hidden = rng.choice(items)
            visible = [i for i in items if i != hidden]
            for s in strategies:
                guesses = self.recommend_for_basket(visible, k=max(k_values), strategy=s, graph=g)
                for k in k_values:
                    hits[(s, k)].append(int(hidden in guesses[:k]))
            # a random guess picks k of the remaining items; it can never find an item training didn't see
            candidates = max(n_items - len(visible), 1)
            if g.has_node(hidden):
                for k in k_values:
                    random_hits[k] += min(k / candidates, 1.0)

        n = len(test)
        rows = []
        for s in (*strategies, "random"):
            for k in k_values:
                if s == "random":
                    p = random_hits[k] / n
                else:
                    p = sum(hits[(s, k)]) / n
                rows.append({"strategy": s, "k": k, "hit_rate": round(p, 4),
                             "ci95": round(1.96 * math.sqrt(p * (1 - p) / n), 4), "test_baskets": n})
        paired = []
        for k in k_values:
            diffs = [c - p for c, p in zip(hits[("confidence", k)], hits[("popularity", k)])]
            mean = sum(diffs) / n
            sd = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1)) if n > 1 else 0.0
            half = 1.96 * sd / math.sqrt(n)
            paired.append({"k": k, "confidence_minus_popularity": round(mean, 4),
                           "ci95_low": round(mean - half, 4), "ci95_high": round(mean + half, 4),
                           "confidence_only_hits": sum(d > 0 for d in diffs),
                           "popularity_only_hits": sum(d < 0 for d in diffs)})
        out = pd.DataFrame(rows)
        out.attrs.update(accounting)
        out.attrs["paired"] = pd.DataFrame(paired)
        return out

    # Timing

    @staticmethod
    def benchmark_topk(sizes=(10_000, 100_000, 1_000_000), k=10, seed=7, repeats=5):
        """Time my heap against heapq.nlargest and a full sort, on the same data.

        Answers must match before anything is timed; one warm-up run each, then the median
        of `repeats` runs so a single slow run can't skew it.
        """
        rng = random.Random(seed)
        rows = []
        for n in sizes:
            data = [(rng.random(), i) for i in range(n)]

            def own_heap():
                heap = TopKHeap(k)
                for score, i in data:
                    heap.push(score, i)
                return heap.results()

            methods = (("own TopKHeap O(n log k)", own_heap),
                       ("heapq.nlargest O(n log k)", lambda: heapq.nlargest(k, data)),
                       ("sorted()[:k] O(n log n)", lambda: sorted(data, reverse=True)[:k]))
            answers = [list(map(tuple, fn())) for _, fn in methods]  # also the warm-up run
            if any(a != answers[0] for a in answers):
                raise BasketError("Top-k methods disagree, so timing them would mean nothing.")
            for name, fn in methods:
                times = []
                for _ in range(repeats):
                    start = time.perf_counter()
                    fn()
                    times.append(time.perf_counter() - start)
                rows.append({"n": n, "k": k, "method": name, "median_seconds": round(statistics.median(times), 4),
                             "runs": repeats})
        return pd.DataFrame(rows)
