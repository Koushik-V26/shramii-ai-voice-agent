# PostgreSQL Schema & Sample Query

The runnable SQL DDL lives in [`src/db/sql/schema.sql`](../src/db/sql/schema.sql) and is mirrored by SQLAlchemy 2.0 ORM models in [`src/db/models.py`](../src/db/models.py).

## Tables & Relationships

| Table | Primary Key | Foreign Keys | Key Constraints / Purpose |
|---|---|---|---|
| `customers` | `customer_id` | — | `phone UNIQUE`, stores address, landmark, language, and `do_not_call` flag. |
| `technicians` | `technician_id` | — | `phone UNIQUE`, 3 seeded technicians (`skills`, `service_zone`, `is_active`). |
| `visits` | `visit_id` | `customer_id → customers` | 10 seeded visits; tracks `status`, `urgency`, `requires_human_review`, `notes`. |
| `waiting_list` | `wait_id` | `customer_id → customers` | 4 prioritized waiting-list entries ready to backfill cancelled slots. |
| `call_responses` | `id` (serial) | `visit_id → visits` (nullable), `customer_id → customers` | Index on `call_id`; logs every DTMF key, reply, override/DNC flag, decision, and 1-line reason. |
| `final_schedule` | `schedule_id` (serial) | `visit_id → visits`, `customer_id → customers`, `technician_id → technicians` | `UNIQUE (visit_id)` and **`CONSTRAINT uq_technician_slot UNIQUE (technician_id, slot_date, slot_time)`**. |

### Transactional 3-Stage Seeding (`init_and_seed`)

PostgreSQL enforces foreign keys strictly on every `INSERT`, so `src/db/postgres.py` seeds in three explicit flush stages inside one transaction (with `session.rollback()` on any error):

1. **Stage 1 (Parents):** Insert 3 `technicians`, 10 booking `customers`, 4 waiting-list `customers` → `session.flush()`.
2. **Stage 2 (Appointments):** Insert 10 `visits`, 4 `waiting_list` entries → `session.flush()`.
3. **Stage 3 (Schedule):** Insert 10 `final_schedule` rows → `session.commit()`.

Repeated calls skip seeding when `technicians` is already populated (`not reset`).

## Duplicate-Slot & Safety Dispatch Guarantees

- **No double-booking:** `uq_technician_slot` rejects assigning the same technician to two visits in the same `(slot_date, slot_time)`. `assign_schedule_slot()` catches `IntegrityError`, rolls back, and returns `(False, "UNIQUE constraint prevented duplicate technician-slot allocation.")`.
- **Safe urgent hold:** `update_visit_status(..., status="escalated_urgent")` atomically marks `visits.status = 'escalated_urgent'` and `final_schedule.status = 'held_for_human_review'` without deleting the row (history preserved, slot protected).

## Sample Query: Tomorrow's Dispatchable Schedule by Technician

```sql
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
```

Docker Compose mounts `src/db/sql/schema.sql` into `/docker-entrypoint-initdb.d/01_schema.sql` for automatic schema creation on first PostgreSQL boot.
