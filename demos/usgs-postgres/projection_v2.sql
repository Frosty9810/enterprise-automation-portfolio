CREATE TABLE significance_plan (
    singleton boolean PRIMARY KEY CHECK (singleton),
    contract_version integer NOT NULL,
    january_batch text NOT NULL REFERENCES batches(batch),
    february_batch text NOT NULL REFERENCES batches(batch),
    CHECK (january_batch <> february_batch),
    UNIQUE (contract_version)
);

CREATE TABLE significance_checkpoints (
    contract_version integer NOT NULL REFERENCES significance_plan(contract_version),
    month text NOT NULL CHECK (month IN ('2025-01', '2025-02')),
    batch text NOT NULL REFERENCES batches(batch),
    row_count integer NOT NULL CHECK (row_count >= 0),
    PRIMARY KEY (contract_version, batch),
    UNIQUE (contract_version, month)
);

CREATE TABLE significance_observations (
    contract_version integer NOT NULL,
    batch text NOT NULL,
    record_index integer NOT NULL,
    event_id text NOT NULL,
    updated bigint NOT NULL,
    significance bigint,
    PRIMARY KEY (contract_version, batch, record_index),
    UNIQUE (contract_version, batch, event_id),
    FOREIGN KEY (batch, record_index) REFERENCES outcomes(batch, record_index),
    FOREIGN KEY (contract_version, batch)
        REFERENCES significance_checkpoints(contract_version, batch) DEFERRABLE INITIALLY DEFERRED
);
