# Data structure and algorithm evidence

## Co-occurrence graph
- nodes (items): **167**
- edges (pairs ever bought together): **6,260** of 13,861 possible (density 0.452)
- built from 14,963 baskets in 0.04s; each basket's *distinct* items give m(m-1)/2 unordered pairs, 37,686 edge updates in total
- no self-loops and every weight is stored both ways (checked by the unit tests)

## Top-k with bounded min-heap

| item_name | baskets |
| --- | --- |
| whole milk | 2363 |
| other vegetables | 1827 |
| rolls/buns | 1646 |
| soda | 1453 |
| yogurt | 1285 |
| root vegetables | 1041 |
| tropical fruit | 1014 |
| bottled water | 908 |
| sausage | 903 |
| citrus fruit | 795 |

| item_pair | baskets_together |
| --- | --- |
| other vegetables + whole milk | 222 |
| rolls/buns + whole milk | 209 |
| soda + whole milk | 174 |
| whole milk + yogurt | 167 |
| other vegetables + rolls/buns | 158 |
| other vegetables + soda | 145 |
| sausage + whole milk | 134 |
| tropical fruit + whole milk | 123 |
| other vegetables + yogurt | 121 |
| rolls/buns + soda | 121 |

| basket_ref | distinct_items |
| --- | --- |
| 1780_20150712 | 10 |
| 4941_20150115 | 9 |
| 2086_20150309 | 9 |
| 2393_20150417 | 9 |
| 1290_20150424 | 9 |

## Hub items (weighted degree)

| item_name | weighted_degree | distinct_partners |
| --- | --- | --- |
| whole milk | 4533 | 155 |
| other vegetables | 3362 | 153 |
| rolls/buns | 3174 | 152 |
| soda | 2784 | 150 |
| yogurt | 2551 | 146 |
| tropical fruit | 2002 | 147 |
| root vegetables | 1969 | 142 |
| sausage | 1918 | 145 |

## Recommendations: customers who bought `yogurt` (confidence)

| recommended_item | baskets_together | confidence | lift | jaccard |
| --- | --- | --- | --- | --- |
| whole milk | 167 | 0.13 | 0.823 | 0.048 |
| other vegetables | 121 | 0.0942 | 0.771 | 0.0405 |
| rolls/buns | 117 | 0.0911 | 0.828 | 0.0416 |
| soda | 87 | 0.0677 | 0.697 | 0.0328 |
| sausage | 86 | 0.0669 | 1.109 | 0.0409 |
| tropical fruit | 78 | 0.0607 | 0.896 | 0.0351 |
| citrus fruit | 69 | 0.0537 | 1.011 | 0.0343 |
| root vegetables | 64 | 0.0498 | 0.716 | 0.0283 |

## Recommendations: `yogurt` ranked by lift (support >= 10)

| recommended_item | baskets_together | confidence | lift | jaccard |
| --- | --- | --- | --- | --- |
| soft cheese | 19 | 0.0148 | 1.475 | 0.0134 |
| detergent | 16 | 0.0125 | 1.444 | 0.0114 |
| chewing gum | 21 | 0.0163 | 1.359 | 0.0145 |
| pasta | 14 | 0.0109 | 1.347 | 0.0101 |
| pot plants | 13 | 0.0101 | 1.294 | 0.0094 |
| mustard | 10 | 0.0078 | 1.266 | 0.0073 |
| herbs | 17 | 0.0132 | 1.253 | 0.0119 |
| canned fish | 11 | 0.0086 | 1.114 | 0.0079 |

## Partial-basket recommendation

Basket ['yogurt', 'sausage'] -> suggestions: `['whole milk', 'other vegetables', 'rolls/buns', 'soda', 'tropical fruit']`

## BFS shortest path (fewest links, using only links with weight >= 10)
`baking powder` to `packaged fruit/vegetables`: baking powder -> whole milk -> rolls/buns -> packaged fruit/vegetables

BFS counts links; it does not look for the strongest chain. Link weight is only a filter.

## Connected components as the link-strength threshold rises

| min_edge_weight | edges_kept | components | largest_component | isolated_items |
| --- | --- | --- | --- | --- |
| 1 | 6260 | 1 | 167 | 0 |
| 2 | 4011 | 8 | 160 | 7 |
| 5 | 1885 | 42 | 126 | 41 |
| 10 | 962 | 71 | 97 | 70 |
| 20 | 412 | 104 | 64 | 103 |
| 40 | 131 | 132 | 36 | 131 |
| 80 | 30 | 152 | 16 | 151 |

## Are the repeated rows just chance? (500 shuffles, seed 42)

Every raw row is shuffled between baskets, keeping each basket's row count and each item's row count. Observed extra (repeated) rows: **759**; expected by chance: **805.5 (SD 27.2)**, z = -1.71. Correlation of an item's repeats with its row count: 0.916. This shows the number of repeats is ordinary; it cannot prove they are multi-unit purchases.

## Do pairs beat chance? (20,000 shuffles, seed 42)

- tested family: the 412 pairs bought together in at least 20 baskets
- null model: the (basket, distinct item) entries are shuffled between baskets, so every basket keeps its size and every item keeps its basket count
- p-value: one-sided empirical permutation p-value, (1 + reached) / (1 + shuffles); smallest possible p = 5.00e-05
- correction: Bonferroni, p < 0.05 / 412 = 1.21e-04
- obs_to_expected = observed / expected_by_chance (not association-rule lift); z_score is descriptive only

**1 of 412** pairs are significant.

| item_a | item_b | observed | expected_by_chance | std | raw_lift | obs_to_expected | z_score | p_value | significant |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| curd | sausage | 44 | 22.82 | 4.61 | 1.447 | 1.928 | 4.6 | 5e-05 | True |
| sausage | yogurt | 86 | 57.18 | 7.13 | 1.109 | 1.504 | 4.04 | 0.00015 | False |
| bottled beer | whole milk | 107 | 77.21 | 8.12 | 0.999 | 1.386 | 3.67 | 0.0002 | False |
| frankfurter | other vegetables | 77 | 50.63 | 6.72 | 1.116 | 1.521 | 3.92 | 0.0003 | False |
| brown bread | canned beer | 36 | 19.93 | 4.28 | 1.363 | 1.806 | 3.75 | 0.0003 | False |
| napkins | pastry | 26 | 12.94 | 3.49 | 1.519 | 2.009 | 3.75 | 0.0006 | False |
| bottled beer | sausage | 50 | 30.69 | 5.33 | 1.222 | 1.629 | 3.62 | 0.0006 | False |
| sausage | whole milk | 134 | 102.23 | 9.35 | 0.94 | 1.311 | 3.4 | 0.00075 | False |
| citrus fruit | specialty chocolate | 21 | 9.66 | 3.02 | 1.654 | 2.174 | 3.76 | 0.0009 | False |
| beverages | sausage | 23 | 11.36 | 3.29 | 1.537 | 2.025 | 3.54 | 0.0011 | False |

Top raw pairs vs chance:

| item_a | item_b | observed | expected_by_chance | std | raw_lift | obs_to_expected | z_score | p_value | significant |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| other vegetables | whole milk | 222 | 202.02 | 12.8 | 0.769 | 1.099 | 1.56 | 0.0648 | False |
| rolls/buns | whole milk | 209 | 182.73 | 12.15 | 0.804 | 1.144 | 2.16 | 0.018 | False |
| soda | whole milk | 174 | 162.1 | 11.48 | 0.758 | 1.073 | 1.04 | 0.162 | False |
| whole milk | yogurt | 167 | 143.9 | 10.91 | 0.823 | 1.161 | 2.12 | 0.0209 | False |
| other vegetables | rolls/buns | 158 | 143.26 | 10.89 | 0.786 | 1.103 | 1.35 | 0.0958 | False |
| other vegetables | soda | 145 | 127.07 | 10.48 | 0.817 | 1.141 | 1.71 | 0.0505 | False |

## Recommender hold-out
- all 14,963 baskets: 11,960 training (before 2015-07-27) + 2,964 test + 39 later baskets left out because they hold only one distinct item
- the graph and popularity counts use training baskets only; every method sees the same test cases
- hit rate (ci95 = half-width of the 95% normal-approximation interval):

| strategy | 1 | 3 | 5 | 10 |
| --- | --- | --- | --- | --- |
| confidence | 0.081 | 0.1738 | 0.2483 | 0.3782 |
| lift | 0.0202 | 0.0634 | 0.1059 | 0.1856 |
| popularity | 0.0891 | 0.1869 | 0.2611 | 0.3974 |
| random | 0.0061 | 0.0182 | 0.0303 | 0.0606 |

| strategy | 1 | 3 | 5 | 10 |
| --- | --- | --- | --- | --- |
| confidence | 0.0098 | 0.0136 | 0.0156 | 0.0175 |
| lift | 0.0051 | 0.0088 | 0.0111 | 0.014 |
| popularity | 0.0103 | 0.014 | 0.0158 | 0.0176 |
| random | 0.0028 | 0.0048 | 0.0062 | 0.0086 |

Paired comparison on the same test baskets (confidence minus popularity, 95% interval):

| k | confidence_minus_popularity | ci95_low | ci95_high | confidence_only_hits | popularity_only_hits |
| --- | --- | --- | --- | --- | --- |
| 1 | -0.0081 | -0.0134 | -0.0028 | 20 | 44 |
| 3 | -0.0132 | -0.0204 | -0.0059 | 41 | 80 |
| 5 | -0.0128 | -0.0209 | -0.0047 | 56 | 94 |
| 10 | -0.0192 | -0.0297 | -0.0087 | 98 | 155 |

## Top-10 selection timing (median seconds of 5 runs, after a warm-up; all methods return the same top 10)

| method | 10000 | 100000 | 1000000 |
| --- | --- | --- | --- |
| heapq.nlargest O(n log k) | 0.0002 | 0.0014 | 0.0143 |
| own TopKHeap O(n log k) | 0.0007 | 0.0072 | 0.0715 |
| sorted()[:k] O(n log n) | 0.0013 | 0.0178 | 0.3345 |
