-- Database schema for the supermarket basket system (SQLite 3.31+ because of the generated column)
--
--   members 1 --- * transactions 1 --- * basket_items * --- 1 items
--
-- A basket (= transaction) is everything one member bought on one date.
-- basket_items links baskets to items; quantity counts repeated member-date-item rows.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS members (
    member_id   INTEGER PRIMARY KEY CHECK (member_id > 0),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS items (
    item_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    item_name   TEXT NOT NULL UNIQUE COLLATE NOCASE
                CHECK (length(trim(item_name)) > 0)
);

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id      INTEGER NOT NULL
                   REFERENCES members(member_id) ON DELETE CASCADE ON UPDATE CASCADE,
    txn_date       TEXT NOT NULL                       -- ISO-8601 (YYYY-MM-DD)
                   CHECK (date(txn_date) IS NOT NULL AND date(txn_date) = txn_date),
    -- Derived basket identifier. A generated column cannot drift out of sync
    -- with member_id / txn_date, so there is no update anomaly to guard against.
    basket_ref     TEXT GENERATED ALWAYS AS
                   (member_id || '_' || replace(txn_date, '-', '')) VIRTUAL,
    -- One basket per member per day: this *is* the basket-identification rule.
    -- The unique index also serves every search by member (leftmost prefix).
    UNIQUE (member_id, txn_date)
);

CREATE TABLE IF NOT EXISTS basket_items (
    transaction_id INTEGER NOT NULL
                   REFERENCES transactions(transaction_id) ON DELETE CASCADE,
    item_id        INTEGER NOT NULL
                   REFERENCES items(item_id) ON DELETE RESTRICT,
    quantity       INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),  -- inferred: times the row was repeated in the CSV
    PRIMARY KEY (transaction_id, item_id)
) WITHOUT ROWID;

-- Search indexes
-- By date / date range (member searches use the UNIQUE(member_id, txn_date) index).
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (txn_date);
-- By item: covering index so "which baskets contain item X?" never touches the table.
CREATE INDEX IF NOT EXISTS idx_basket_items_item ON basket_items (item_id, transaction_id);

-- Convenience views
CREATE VIEW IF NOT EXISTS v_basket_lines AS
SELECT t.transaction_id, t.basket_ref, t.member_id, t.txn_date,
       i.item_id, i.item_name, bi.quantity
FROM basket_items AS bi
JOIN transactions AS t ON t.transaction_id = bi.transaction_id
JOIN items        AS i ON i.item_id        = bi.item_id;

CREATE VIEW IF NOT EXISTS v_basket_summary AS
SELECT transaction_id, basket_ref, member_id, txn_date,
       COUNT(*)                    AS distinct_items,
       SUM(quantity)               AS units,
       GROUP_CONCAT(item_name, ', ') AS items
FROM (SELECT * FROM v_basket_lines ORDER BY transaction_id, item_name)
GROUP BY transaction_id;
