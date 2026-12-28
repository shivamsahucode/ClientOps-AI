\getenv password APP_PASSWORD
CREATE ROLE commerce LOGIN PASSWORD :'password';
CREATE TABLE orders (
    tenant text CHECK (tenant IN ('north','south')),
    id uuid, sku text NOT NULL, quantity integer NOT NULL CHECK (quantity > 0),
    version text NOT NULL, revision text NOT NULL, trace_id text NOT NULL,
    created_at timestamptz DEFAULT now(), status text NOT NULL DEFAULT 'pending',
    result jsonb, http_status integer,
    PRIMARY KEY (tenant,id)
);
CREATE TABLE payments (
    tenant text, order_id uuid, charge_key text, amount_cents integer NOT NULL,
    id uuid DEFAULT gen_random_uuid(), created_at timestamptz DEFAULT now(),
    PRIMARY KEY(tenant,order_id,charge_key),
    FOREIGN KEY(tenant,order_id) REFERENCES orders
);
CREATE TABLE inventory (sku text PRIMARY KEY, available integer NOT NULL, price_cents integer NOT NULL);
INSERT INTO inventory VALUES ('bag',100,2500),('mug',50,1200);
CREATE TABLE events (
    tenant text, order_id uuid, seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz DEFAULT clock_timestamp(), service text NOT NULL, trace_id text NOT NULL,
    span_id text NOT NULL, event text NOT NULL, attributes jsonb NOT NULL,
    FOREIGN KEY(tenant,order_id) REFERENCES orders
);
CREATE INDEX order_timeline ON events(tenant,order_id,seq);
GRANT SELECT ON orders,payments,inventory,events TO commerce;
GRANT INSERT ON orders,payments,events TO commerce;
GRANT UPDATE(status,result,http_status) ON orders TO commerce;
