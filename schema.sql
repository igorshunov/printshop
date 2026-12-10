CREATE TABLE IF NOT EXISTS tariffs (
    id INTEGER PRIMARY KEY,
    format TEXT NOT NULL,
    paper TEXT NOT NULL,
    unit_kopecks INTEGER NOT NULL CHECK (unit_kopecks BETWEEN 1 AND 10000000),
    setup_kopecks INTEGER NOT NULL CHECK (setup_kopecks BETWEEN 0 AND 10000000),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    UNIQUE (format, paper)
);

CREATE TABLE IF NOT EXISTS cart_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    checkout_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_lines (
    tariff_id INTEGER PRIMARY KEY REFERENCES tariffs(id),
    quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 10000)
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    checkout_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    total_kopecks INTEGER NOT NULL CHECK (total_kopecks > 0)
);

CREATE TABLE IF NOT EXISTS order_lines (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
    format TEXT NOT NULL,
    paper TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 10000),
    unit_kopecks INTEGER NOT NULL CHECK (unit_kopecks BETWEEN 1 AND 10000000),
    setup_kopecks INTEGER NOT NULL CHECK (setup_kopecks BETWEEN 0 AND 10000000),
    total_kopecks INTEGER GENERATED ALWAYS AS (quantity * unit_kopecks + setup_kopecks) STORED,
    PRIMARY KEY (order_id, tariff_id)
);

CREATE INDEX IF NOT EXISTS order_lines_tariff ON order_lines(tariff_id);
CREATE VIEW IF NOT EXISTS quote_lines AS
SELECT t.id AS tariff_id, t.format, t.paper, c.quantity, t.unit_kopecks, t.setup_kopecks,
       c.quantity * t.unit_kopecks + t.setup_kopecks AS total_kopecks
FROM cart_lines AS c JOIN tariffs AS t ON t.id = c.tariff_id;
