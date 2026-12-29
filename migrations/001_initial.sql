-- Initial schema. Generated from backend/models.py; tests check that the two match.

CREATE TABLE predictions (
    id INTEGER NOT NULL,
    event_ticker VARCHAR NOT NULL,
    series_ticker VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    rules TEXT NOT NULL,
    starts_at DATETIME,
    close_time DATETIME NOT NULL,
    fee_multiplier FLOAT NOT NULL,
    mutually_exclusive BOOLEAN NOT NULL,
    status VARCHAR NOT NULL,
    error TEXT,
    research_summary TEXT,
    research_model VARCHAR,
    research_cost_usd FLOAT NOT NULL,
    sources JSON NOT NULL,
    confidence FLOAT,
    spread FLOAT,
    summary TEXT NOT NULL,
    cost_usd FLOAT NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_predictions_category ON predictions (category);
CREATE INDEX ix_predictions_created_at ON predictions (created_at);
CREATE INDEX ix_predictions_event_ticker ON predictions (event_ticker);
CREATE INDEX ix_predictions_status ON predictions (status);

CREATE TABLE council_analyses (
    id INTEGER NOT NULL,
    prediction_id INTEGER NOT NULL,
    persona VARCHAR NOT NULL,
    model_id VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    probabilities JSON NOT NULL,
    confidence VARCHAR,
    key_factors JSON NOT NULL,
    risks JSON NOT NULL,
    reasoning TEXT NOT NULL,
    error TEXT,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cost_usd FLOAT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(prediction_id) REFERENCES predictions (id)
);

CREATE INDEX ix_council_analyses_model_id ON council_analyses (model_id);
CREATE INDEX ix_council_analyses_prediction_id ON council_analyses (prediction_id);

CREATE TABLE prediction_outcomes (
    id INTEGER NOT NULL,
    prediction_id INTEGER NOT NULL,
    market_ticker VARCHAR NOT NULL,
    name VARCHAR NOT NULL,
    yes_bid FLOAT NOT NULL,
    yes_ask FLOAT NOT NULL,
    no_ask FLOAT NOT NULL,
    volume FLOAT NOT NULL,
    open_interest FLOAT NOT NULL,
    probability FLOAT,
    recommendation VARCHAR,
    edge FLOAT,
    expected_value FLOAT,
    reason TEXT,
    PRIMARY KEY (id),
    FOREIGN KEY(prediction_id) REFERENCES predictions (id)
);

CREATE INDEX ix_prediction_outcomes_market_ticker ON prediction_outcomes (market_ticker);
CREATE INDEX ix_prediction_outcomes_prediction_id ON prediction_outcomes (prediction_id);

CREATE TABLE orders (
    id INTEGER NOT NULL,
    outcome_id INTEGER NOT NULL,
    side VARCHAR NOT NULL,
    contracts INTEGER NOT NULL,
    price FLOAT NOT NULL,
    fee FLOAT NOT NULL,
    cost FLOAT NOT NULL,
    broker VARCHAR NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (outcome_id),
    FOREIGN KEY(outcome_id) REFERENCES prediction_outcomes (id)
);


CREATE TABLE results (
    id INTEGER NOT NULL,
    outcome_id INTEGER NOT NULL,
    settlement_value FLOAT NOT NULL,
    pnl FLOAT NOT NULL,
    resolved_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (outcome_id),
    FOREIGN KEY(outcome_id) REFERENCES prediction_outcomes (id)
);
