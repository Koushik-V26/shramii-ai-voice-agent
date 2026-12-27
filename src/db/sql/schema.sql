-- =============================================================================
-- SHRamii AI Voice Agent — PostgreSQL Schema & Sample Query
-- =============================================================================

CREATE TABLE IF NOT EXISTS customers (
    customer_id         VARCHAR(32) PRIMARY KEY,
    name                VARCHAR(120) NOT NULL,
    phone               VARCHAR(32)  NOT NULL UNIQUE,
    address             TEXT         NOT NULL,
    landmark            VARCHAR(200) NOT NULL,
    preferred_language  VARCHAR(16)  NOT NULL DEFAULT 'en',
    do_not_call         BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id  VARCHAR(32) PRIMARY KEY,
    name           VARCHAR(120) NOT NULL,
    phone          VARCHAR(32)  NOT NULL UNIQUE,
    skills         TEXT         NOT NULL,
    service_zone   VARCHAR(100) NOT NULL,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id               VARCHAR(32) PRIMARY KEY,
    customer_id            VARCHAR(32) NOT NULL REFERENCES customers(customer_id),
    appliance              VARCHAR(80) NOT NULL,
    problem                TEXT        NOT NULL,
    landmark               VARCHAR(200) NOT NULL,
    requested_date         VARCHAR(16) NOT NULL,
    requested_slot         VARCHAR(32) NOT NULL,
    status                 VARCHAR(32) NOT NULL DEFAULT 'scheduled',
    urgency                VARCHAR(16) NOT NULL DEFAULT 'normal',
    requires_human_review  BOOLEAN     NOT NULL DEFAULT FALSE,
    notes                  TEXT
);

CREATE TABLE IF NOT EXISTS waiting_list (
    wait_id            VARCHAR(32) PRIMARY KEY,
    customer_id        VARCHAR(32) NOT NULL REFERENCES customers(customer_id),
    appliance          VARCHAR(80) NOT NULL,
    problem            TEXT        NOT NULL,
    preferred_date     VARCHAR(16) NOT NULL,
    preferred_slot     VARCHAR(32) NOT NULL,
    priority           INTEGER     NOT NULL DEFAULT 1,
    status             VARCHAR(32) NOT NULL DEFAULT 'waiting',
    assigned_visit_id  VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS call_responses (
    id                     SERIAL PRIMARY KEY,
    call_id                VARCHAR(64) NOT NULL,
    visit_id               VARCHAR(32) REFERENCES visits(visit_id),
    customer_id            VARCHAR(32) NOT NULL REFERENCES customers(customer_id),
    dtmf_key               VARCHAR(16),
    raw_reply              TEXT,
    call_status            VARCHAR(40) NOT NULL,
    override_applied       BOOLEAN     NOT NULL DEFAULT FALSE,
    do_not_call_flag       BOOLEAN     NOT NULL DEFAULT FALSE,
    decision_action        VARCHAR(40) NOT NULL,
    decision_reason        TEXT        NOT NULL,
    requires_human_review  BOOLEAN     NOT NULL DEFAULT FALSE,
    recorded_at            TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS final_schedule (
    schedule_id    SERIAL PRIMARY KEY,
    visit_id       VARCHAR(32) NOT NULL UNIQUE REFERENCES visits(visit_id),
    customer_id    VARCHAR(32) NOT NULL REFERENCES customers(customer_id),
    technician_id  VARCHAR(32) NOT NULL REFERENCES technicians(technician_id),
    slot_date      VARCHAR(16) NOT NULL,
    slot_time      VARCHAR(32) NOT NULL,
    status         VARCHAR(32) NOT NULL DEFAULT 'confirmed',
    source         VARCHAR(32) NOT NULL DEFAULT 'initial',
    reason         TEXT,
    updated_at     TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Prevents assigning the same technician to two visits in the exact same slot
    CONSTRAINT uq_technician_slot UNIQUE (technician_id, slot_date, slot_time)
);

CREATE INDEX IF NOT EXISTS idx_call_responses_call_id ON call_responses(call_id);
CREATE INDEX IF NOT EXISTS idx_final_schedule_date ON final_schedule(slot_date);

-- =============================================================================
-- Sample Query: Tomorrow's schedule ordered by technician and time slot
-- =============================================================================
SELECT
    t.technician_id,
    t.name          AS technician_name,
    fs.slot_date,
    fs.slot_time,
    fs.visit_id,
    c.name          AS customer_name,
    v.appliance,
    v.problem,
    v.landmark,
    fs.status,
    fs.source
FROM technicians t
JOIN final_schedule fs ON fs.technician_id = t.technician_id
JOIN customers c       ON c.customer_id    = fs.customer_id
JOIN visits v          ON v.visit_id       = fs.visit_id
WHERE fs.slot_date = TO_CHAR(CURRENT_DATE + INTERVAL '1 day', 'YYYY-MM-DD')
  AND fs.status != 'held_for_human_review'
  AND v.status != 'escalated_urgent'
  AND v.requires_human_review = FALSE
ORDER BY t.technician_id, fs.slot_time;
