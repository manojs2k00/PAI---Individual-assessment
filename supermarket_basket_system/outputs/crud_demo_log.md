# CRUD demonstration log

_Run on an in-memory copy, so `supermarket_basket.db` is untouched._

Row counts before: `{'members': 3898, 'items': 167, 'transactions': 14963, 'basket_items': 38006}`

- **CREATE** basket for new member 990001 on 2016-01-15 (names normalised): transaction_id=14964

| item_name | quantity |
| --- | --- |
| whole milk | 1 |
| yogurt | 2 |

- **CREATE duplicate member+date (must be rejected)**: REJECTED: Member 990001 already has a basket on 2016-01-15; use 'add item to basket' instead.
- **CREATE with invalid date (must be rejected)**: REJECTED: Invalid date '2016-02-30'. Use YYYY-MM-DD or DD-MM-YYYY.
- **CREATE with zero quantity (must be rejected)**: REJECTED: Quantity for 'soda' must be at least 1.
- **UPDATE add item to basket**: OK
- **UPDATE item quantity**: OK
- **UPDATE basket date**: OK

After updates:

| item_name | quantity |
| --- | --- |
| soda | 3 |
| whole milk | 1 |
| yogurt | 5 |


READ back by member and by date range:

| transaction_id | basket_ref | member_id | txn_date | distinct_items | units | items |
| --- | --- | --- | --- | --- | --- | --- |
| 14964 | 990001_20160120 | 990001 | 2016-01-20 | 3 | 9 | soda, whole milk, yogurt |

| transaction_id | basket_ref | member_id | txn_date | distinct_items | units | items |
| --- | --- | --- | --- | --- | --- | --- |
| 14964 | 990001_20160120 | 990001 | 2016-01-20 | 3 | 9 | soda, whole milk, yogurt |

- **UPDATE rename item to an existing name (must be rejected)**: REJECTED: An item called 'yogurt' already exists.
- **DELETE item that is used by baskets (RESTRICT protects history)**: REJECTED: Item 'yogurt' appears in existing baskets and cannot be deleted.
- **DELETE one line**: OK -> False
- **DELETE last lines -> empty basket is removed too**: OK -> True
- **READ deleted basket (must be not found)**: REJECTED: No basket with transaction_id 14964.
- **DELETE member and cascade to baskets**: OK -> 1
- **DELETE unknown member (must be rejected)**: REJECTED: Member 990001 does not exist.

Row counts after: `{'members': 3898, 'items': 167, 'transactions': 14963, 'basket_items': 38006}` (members/transactions/basket_items back to the originals: True; item 'tea' pre-existed so items unchanged: True)