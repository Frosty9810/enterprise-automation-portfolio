CREATE TABLE IF NOT EXISTS cases (
  event TEXT PRIMARY KEY, invoice TEXT UNIQUE NOT NULL,
  proposal TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
  decision TEXT, receipt TEXT NOT NULL, deliveries INTEGER NOT NULL DEFAULT 1
);
CREATE VIEW IF NOT EXISTS recovery_metrics AS
SELECT status, count(*) AS cases, sum(deliveries-1) AS replays,
       sum(json_extract(receipt,'$.localEffects')) AS observed_effects
FROM cases GROUP BY status;
