"""The 8 charts, saved as PNG files in <output_dir>/charts.

Each chart title states what the chart shows, so it can be read without studying the axes.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw straight to files, no window needed
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402

TEAL, AMBER, SLATE, INK, GRID, RED = "#1f7a8c", "#e9a23b", "#6b7280", "#1f2937", "#e5e7eb", "#c0392b"
plt.rcParams.update({"font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
                     "axes.edgecolor": SLATE, "axes.labelcolor": INK, "text.color": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.dpi": 100})


def _tidy_axes(ax, grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


class VisualisationService:
    def __init__(self, output_dir):
        self.charts_dir = Path(output_dir) / "charts"
        self.charts_dir.mkdir(parents=True, exist_ok=True)

    def _save_chart(self, fig, name):
        path = self.charts_dir / name
        fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return path

    def plot_top_items(self, freq, n=15):
        d = freq.head(n).iloc[::-1]  # reversed so the biggest bar ends up on top
        fig, ax = plt.subplots(figsize=(9, 5.6))
        ax.barh(d["item_name"], d["baskets"], color=TEAL)
        for y, (b, pct) in enumerate(zip(d["baskets"], d["pct_of_baskets"])):
            ax.text(b + d["baskets"].max() * 0.01, y, f"{b:,}  ({pct:.1f}%)", va="center", fontsize=9)
        ax.set_xlim(0, d["baskets"].max() * 1.22)
        top = freq.iloc[0]
        ax.set_title(f"'{top['item_name'].capitalize()}' is in {top['pct_of_baskets']:.0f}% of all baskets; "
                     f"the top {n} items dominate", loc="left")
        ax.set_xlabel("Number of baskets containing the item")
        _tidy_axes(ax, "x")
        return self._save_chart(fig, "01_top_items.png")

    def plot_monthly_activity(self, monthly):
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        x = np.arange(len(monthly))
        ax.plot(x, monthly["baskets"], color=TEAL, marker="o", linewidth=2)
        mean = monthly["baskets"].mean()
        ax.axhline(mean, color=SLATE, linestyle="--", linewidth=1)
        ax.text(len(x) - 0.5, mean, f" mean {mean:,.0f}", va="bottom", ha="right", color=SLATE, fontsize=9)
        # label the busiest and the quietest month
        high, low = monthly["baskets"].idxmax(), monthly["baskets"].idxmin()
        for idx, colour, dy in ((high, AMBER, 12), (low, RED, -18)):
            ax.annotate(f"{monthly.loc[idx, 'month']}: {monthly.loc[idx, 'baskets']:,}",
                        (idx, monthly.loc[idx, "baskets"]), textcoords="offset points", xytext=(0, dy),
                        ha="center", color=colour, fontweight="bold", fontsize=9)
        ax.set_xticks(x[::2])
        ax.set_xticklabels(monthly["month"][::2], rotation=45, ha="right")
        ax.set_ylim(0, monthly["baskets"].max() * 1.18)
        ax.set_ylabel("Baskets per month")
        first, last = monthly["baskets"].iloc[:12].mean(), monthly["baskets"].iloc[-12:].mean()
        change = (last / first - 1) * 100
        ax.set_title(f"Baskets per month averaged {first:,.0f} in the first 12 months and {last:,.0f} in the "
                     f"last 12 ({change:+.1f}%)", loc="left", fontsize=11)
        _tidy_axes(ax)
        return self._save_chart(fig, "02_monthly_baskets.png")

    def plot_top_members(self, members, distribution, n=15):
        fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.8), gridspec_kw={"width_ratios": [1.1, 1]})
        d = members.head(n)
        left.bar(d["member_id"].astype(str), d["baskets"], color=TEAL)
        left.set_xticks(range(len(d)))
        left.set_xticklabels(d["member_id"].astype(str), rotation=60, ha="right", fontsize=8)
        left.set_ylabel("Baskets (visits)")
        left.set_xlabel("Member number")
        left.set_title(f"Top {n} members (ties broken by units)", loc="left")
        _tidy_axes(left)
        right.bar(distribution["baskets"], distribution["members"], color=AMBER)
        right.set_xlabel("Baskets per member")
        right.set_ylabel("Number of members")
        share = distribution.loc[distribution["baskets"] <= 5, "members"].sum() / distribution["members"].sum() * 100
        right.set_title(f"{share:.0f}% of members have 5 or fewer baskets", loc="left")
        right.set_xticks(distribution["baskets"])
        _tidy_axes(right)
        return self._save_chart(fig, "03_most_active_members.png")

    def plot_basket_sizes(self, dist, mean_size):
        fig, ax = plt.subplots(figsize=(8.5, 4.8))
        ax.bar(dist["distinct_items"], dist["baskets"], color=TEAL, width=0.8)
        for x, b, p in zip(dist["distinct_items"], dist["baskets"], dist["pct_of_baskets"]):
            ax.text(x, b + dist["baskets"].max() * 0.01, f"{p:.1f}%", ha="center", fontsize=9)
        ax.axvline(mean_size, color=AMBER, linestyle="--", linewidth=1.6)
        ax.text(mean_size + 0.1, dist["baskets"].max() * 0.88, f"mean = {mean_size:.2f}", color=AMBER, fontweight="bold")
        ax.set_xticks(dist["distinct_items"])
        ax.set_ylim(0, dist["baskets"].max() * 1.12)
        ax.set_xlabel("Distinct items in basket")
        ax.set_ylabel("Number of baskets")
        # work from the raw counts: adding up the rounded percentages gave 86 instead of 87
        small = 100 * dist.loc[dist["distinct_items"] <= 3, "baskets"].sum() / dist["baskets"].sum()
        ax.set_title(f"{small:.0f}% of baskets hold three or fewer items (long right tail)", loc="left")
        _tidy_axes(ax)
        return self._save_chart(fig, "04_basket_size_histogram.png")

    def plot_weekday_activity(self, weekday):
        fig, ax = plt.subplots(figsize=(8, 4.2))
        ax.bar(weekday["weekday"], weekday["baskets"], color=TEAL)
        for i, v in enumerate(weekday["baskets"]):
            ax.text(i, v + weekday["baskets"].max() * 0.01, f"{v:,}", ha="center", fontsize=9)
        ax.set_ylim(0, weekday["baskets"].max() * 1.15)
        ax.set_ylabel("Baskets")
        ax.set_title("No weekday effect: every day carries about one-seventh of the baskets", loc="left")
        _tidy_axes(ax)
        return self._save_chart(fig, "05_weekday_activity.png")

    @staticmethod
    def _draw_graph(ax, edges, counts, title, edge_colours=None):
        """Draw a set of weighted edges.

        Without edge_colours: spring layout (good for the busy 'hub' picture).
        With edge_colours: items placed on a circle and edges coloured by observed / expected.
        """
        g = nx.Graph()
        for a, b, w in edges:
            g.add_edge(a, b, weight=w)
        circular = edge_colours is not None
        if circular:
            pos = nx.circular_layout(g)
        else:
            pos = nx.spring_layout(g, weight="weight", seed=42, k=1.4 / np.sqrt(max(len(g), 1)), iterations=200)
        wmax = max(w for _, _, w in edges)
        widths = [1.2 + 4.5 * g[a][b]["weight"] / wmax for a, b in g.edges]
        sizes = [120 + (700 if circular else 1800) * counts[n] / max(counts.values()) for n in g.nodes]
        if circular:
            colour_of = {frozenset(e[:2]): c for e, c in zip(edges, edge_colours)}
            cols = [colour_of[frozenset((a, b))] for a, b in g.edges]
            vmax = max(edge_colours)
            nx.draw_networkx_edges(g, pos, ax=ax, width=widths, edge_color=cols, edge_cmap=plt.cm.YlOrRd,
                                   edge_vmin=1.0, edge_vmax=vmax)
            sm = plt.cm.ScalarMappable(cmap=plt.cm.YlOrRd, norm=plt.Normalize(1.0, vmax))
            plt.colorbar(sm, ax=ax, fraction=0.035, pad=0.02, label="observed / expected by chance")
        else:
            nx.draw_networkx_edges(g, pos, ax=ax, width=widths, edge_color="#9ca3af", alpha=0.8)
        nx.draw_networkx_nodes(g, pos, ax=ax, node_size=sizes, node_color=TEAL, edgecolors="white", linewidths=1.5)
        for node, (x, y) in pos.items():
            if circular:  # labels sit outside the circle so they don't overlap
                ax.text(x * 1.16, y * 1.16, node, ha="left" if x > 0.05 else ("right" if x < -0.05 else "center"),
                        va="center", fontsize=8.5)
            else:
                ax.text(x, y, node, ha="center", va="center", fontsize=8, color=INK,
                        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
        ax.set_title(title, loc="left", fontsize=10.5)
        ax.margins(0.3 if circular else 0.12)
        ax.axis("off")

    def plot_cooccurrence_graph(self, graph, significance=None, n_edges=28, n_assoc=12):
        counts = {i: graph.node_count(i) for i in graph.nodes}
        strongest = sorted(graph.edges(), key=lambda e: (-e[2], e[0], e[1]))[:n_edges]
        two_panels = significance is not None and len(significance) > 0
        fig, axes = plt.subplots(1, 2 if two_panels else 1, figsize=(14 if two_panels else 8, 6.6))
        axes = np.atleast_1d(axes)
        self._draw_graph(axes[0], strongest, counts, f"A. Strongest {n_edges} links by raw co-purchase count\n"
                         "(popularity hubs dominate: a star around whole milk)")
        if two_panels:
            top = significance.head(n_assoc)
            edges = [(r.item_a, r.item_b, r.observed) for r in top.itertuples()]
            self._draw_graph(axes[1], edges, counts, f"B. Top {n_assoc} links ranked by p-value against chance\n"
                             "(edge colour = observed / expected by chance)",
                             edge_colours=top["obs_to_expected"].tolist())
        fig.suptitle("Item co-occurrence graph (node size = baskets containing the item)",
                     x=0.01, ha="left", fontsize=13, fontweight="bold")
        return self._save_chart(fig, "06_cooccurrence_graph.png")

    def plot_observed_vs_expected(self, sig):
        fig, ax = plt.subplots(figsize=(7.4, 6.2))
        not_sig = sig[~sig["significant"]]
        is_sig = sig[sig["significant"]]
        ax.scatter(not_sig["expected_by_chance"], not_sig["observed"], s=18, color=TEAL, alpha=0.55,
                   label="Not significant")
        ax.scatter(is_sig["expected_by_chance"], is_sig["observed"], s=60, color=RED, label="Significant (permutation p, Bonferroni)",
                   edgecolors="white", zorder=3)
        lim = max(sig["observed"].max(), sig["expected_by_chance"].max()) * 1.08
        ax.plot([0, lim], [0, lim], color=SLATE, linestyle="--", linewidth=1)
        ax.text(lim * 0.62, lim * 0.56, "observed = expected", color=SLATE, rotation=38, fontsize=9)
        # put the labels in the empty top-left corner, each joined to its dot by a thin line
        for n, r in enumerate(is_sig.itertuples()):
            ax.annotate(f"{r.item_a} + {r.item_b}", (r.expected_by_chance, r.observed),
                        xytext=(lim * 0.03, lim * (0.66 - 0.065 * n)), textcoords="data", ha="left",
                        fontsize=8, color=RED, arrowprops=dict(arrowstyle="-", color=RED, lw=0.7, alpha=0.7))
        ax.set_xlim(0, lim)
        ax.set_ylim(0, lim)
        shuffles = sig.attrs.get("n_permutations")
        ax.set_xlabel("Expected co-occurrences by chance (mean of "
                      + (f"{shuffles:,} " if shuffles else "") + "size-preserving shuffles)")
        ax.set_ylabel("Observed co-occurrences")
        ax.set_title(f"Only {len(is_sig)} of {len(sig)} frequent pairs beat chance after Bonferroni:\n"
                     "most 'associations' are popularity", loc="left")
        ax.legend(frameon=False, loc="upper left")
        _tidy_axes(ax, "both")
        return self._save_chart(fig, "07_observed_vs_expected_pairs.png")

    def plot_recommender_evaluation(self, ev):
        ks = sorted(ev["k"].unique())
        strategies = ["random", "lift", "confidence", "popularity"]
        colours = {"random": "#d1d5db", "lift": AMBER, "confidence": TEAL, "popularity": INK}
        labels = {"random": "Random", "lift": "Graph: lift", "confidence": "Graph: confidence",
                  "popularity": "Popularity baseline"}
        fig, ax = plt.subplots(figsize=(9, 5))
        width = 0.2
        for j, s in enumerate(strategies):
            d = ev[ev["strategy"] == s].set_index("k").loc[ks]
            ax.bar(np.arange(len(ks)) + (j - 1.5) * width, d["hit_rate"] * 100, width, color=colours[s],
                   yerr=d["ci95"] * 100, error_kw={"elinewidth": 1, "capsize": 2, "ecolor": SLATE}, label=labels[s])
        ax.set_xticks(np.arange(len(ks)))
        ax.set_xticklabels([f"Top {k}" for k in ks])
        ax.set_ylabel("Hit rate (%): hidden item recovered\n(error bar = 95% interval)")
        n = int(ev["test_baskets"].iloc[0])
        ax.set_title(f"Hold-out test ({n:,} later baskets): popularity is hard to beat", loc="left")
        ax.legend(frameon=False, ncol=2)
        _tidy_axes(ax)
        return self._save_chart(fig, "08_recommender_evaluation.png")
