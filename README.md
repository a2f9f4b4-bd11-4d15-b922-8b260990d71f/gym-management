# Quản lý phòng gym & Lịch tập cá nhân

Single-site gym MVP: members and staff, packages with recurring invoices and payments, group-class and PT
scheduling with zero double-booking, room maintenance, a weekly calendar and reports — behind role-based login,
with a Vietnamese server-rendered web UI.

- **Spec (PRD):** `Đặc tả sản phẩm – #9 Quản lý phòng gym & Lịch tập cá nhân.md`
- **Implementation plan:** `docs/superpowers/plans/2026-11-30-gym-management.md` — tasks, exact code, tests,
  design decisions on the PRD's open questions, and the hand-off notes.

**Stack:** Python ≥ 3.12, PostgreSQL 16 (`btree_gist`, `unaccent`), psycopg 3 (raw SQL, no ORM), FastAPI +
Jinja2 (no JavaScript), argon2, pytest + httpx `TestClient`, Docker Compose (or podman) for Postgres.

## Status

| Tasks | Status | What |
|---|---|---|
| 1–10 | ✅ Done, reviewed | Database + all business rules, service layer, seed data, reports queries, web foundation (login, roles), member/staff/package/invoice/payment/debtor screens |
| 11 | ⏳ Open | Rooms, class scheduling, session detail and maintenance screens (F4, F7) |
| 12 | ⏳ Open | PT booking and class enrollment screens (F5, F6) |
| 13 | ⏳ Open | Weekly calendar, reports screen, role permission matrix (F8, NFR roles) |
| 14 | ⏳ Open (after 11–13) | End-to-end PRD §8 acceptance tests; finalize this README |

Until Task 11 lands, nav links to `/sessions/…`, `/rooms`, `/maintenance`, `/week` and `/reports` return 404.
That is expected.

## Run locally

```bash
docker compose up -d db                     # Postgres 16 on localhost:5432 (user/pass/db: gym/gym/gym)
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli seed            # sample data (refuses a non-empty DB)
.venv/bin/uvicorn app.web.main:app --reload
```

Open http://localhost:8000. Sample logins (password `matkhau123`): `quanly` (manager), `letan` (receptionist),
`hlv.minh` / `hlv.lan` (trainers).

Reset the dev database (needed after pulling migration changes):

```bash
docker compose down -v && docker compose up -d db
.venv/bin/python -m app.cli migrate && .venv/bin/python -m app.cli seed
```

### Configuration

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql://gym:gym@localhost:5432/gym` | App database |
| `TEST_DATABASE_URL` | `postgresql://gym:gym@localhost:5432/gym_test` | Must end in `_test`; recreated by the test run |
| `SECRET_KEY` | random per process | Signs the session cookie. **Set it** for real deployments and anything with more than one worker, or logins reset on restart / bounce between workers |

### CLI

```bash
python -m app.cli migrate                                   # apply pending SQL migrations
python -m app.cli seed [--today YYYY-MM-DD]                 # sample data
python -m app.cli create-user <username> --role manager|receptionist|trainer [--staff-id <person id>]
python -m app.cli billing [--as-of YYYY-MM-DD]              # bill every elapsed period; safe to re-run
```

Billing: schedule `python -m app.cli billing` daily (or a manager presses "Lập hóa đơn kỳ mới" on the Hóa đơn
page). Each run bills every period elapsed since a subscription's last invoice, never duplicates, and never bills
paused periods; resuming a paused package bills the current period immediately.

## Tests

```bash
.venv/bin/pytest            # full suite (needs the db container running)
.venv/bin/pytest -m slow    # 1-year performance test (~500 members / ~5,000 sessions), every query < 1 s
```

Tests use the separate `gym_test` database and run each test inside one transaction that is rolled back.
`tests/factories.py` has data builders and `set_today(conn, date)` to pin the app clock.

## Project layout

```
app/
  migrations/001–004_*.sql   schema, constraints, triggers, views — every PRD §6 rule lives here
  services/                  business operations (people, auth, packages, billing, scheduling,
                             maintenance, reports, clock); raise BusinessError with Vietnamese messages
  web/main.py                app factory, session middleware, error handlers
  web/deps.py                role dependencies (MANAGER, DESK, ANY)
  web/templating.py          render, flash() and redirect() helpers
  web/formatting.py          Vietnamese date/money formatting and form parsing
  web/routes/                one router per area; registered in routes/__init__.py (ALL)
  web/templates/             Jinja2; shared helpers in macros.html
  errors.py                  DB constraint/trigger → BusinessError translation
  seed.py, cli.py
tests/                       pytest; conftest.py provides conn, app, client_as(username) fixtures
```

### Where the rules live

Every business rule BR-01…BR-17 is enforced in PostgreSQL, so it holds even for data entered outside the UI.
No-overlap rules (trainer, room, member) are `EXCLUDE USING gist` constraints on half-open `tstzrange` columns;
capacity, eligibility, maintenance and payment caps are `BEFORE` triggers that raise Vietnamese messages naming the
conflict (e.g. `HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối).`), shown directly in the UI.
Invoice status (`invoice_status` view) and debtors (`debtor` view) are computed, not stored.

## For AI coding agents

If you are an agent picking up this repo, read this section first.

1. **Read the plan, then your task.** The plan
   (`docs/superpowers/plans/2026-11-30-gym-management.md`) is the source of truth; the PRD is the authority it
   argues from. Read its header, *Global Constraints*, *Decisions*, *Hand-off* (including *Known follow-ups*) and
   *Review Focus*, then the task you are working on. Each task gives exact files, an **Interfaces** block with the
   signatures it consumes, complete code and tests, and the commands to run. Follow it step by step (TDD: failing
   test → implement → pass → commit). If you use the superpowers skills, execute it with
   `superpowers:subagent-driven-development` or `superpowers:executing-plans`.
2. **Do the open tasks in order: 11 → 12 → 13 → 14.** Tasks 1–10 are done — do not redo or restructure them.
   All service functions the screens need already exist and are tested; screens only call them.
3. **Branch:** work on `feat/gym-mvp` (or a branch off it). Commit per task with a message naming the task and
   PRD features, e.g. `feat: rooms, class scheduling and maintenance screens (Task 11, F4, F7)`.
4. **Before you start:** make sure the db container is up and the suite is green (`.venv/bin/pytest`).
   **Before you finish a task:** the full suite must pass again — no skipped or deleted tests.

### Conventions (copy from `app/web/routes/members.py`, `billing.py` and their templates)

- Roles via `Depends(MANAGER | DESK | ANY)` from `app/web/deps.py`. Trainers must never see payment data.
- Multi-field forms: catch `BusinessError`, re-render the form with `error=str(e)` and status **400**.
  One-button actions: `flash(...)` + `redirect(...)` (303).
- Register every new router in `app/web/routes/__init__.py` (`ALL`).
- In `sessions.py`, declare `/sessions/new-class` and `/sessions/new-pt` **before** `/sessions/{session_id}`.
- Dates/times: always the app clock — SQL `app_today()`, Python `clock.today(conn)` — never `now()` /
  `datetime.now()`, or pinned-date tests break. Store `timestamptz`; display in `Asia/Ho_Chi_Minh`.
- UI text is Vietnamese. Format with `app/web/formatting.py`: dates `dd/mm/yyyy`, money `1.500.000 ₫`.
  Parse money with `parse_money` (whole đồng only).
- Never delete invoices, payments or maintenance tickets (status changes only); sessions and enrollments are
  cancelled, not deleted. A scheduled session is immutable — cancel and recreate to move it.
- New business rules go in the database (a new migration file `app/migrations/005_*.sql`, never edit released
  ones), with a Vietnamese message mapped in `app/errors.py` if it's a constraint.
- No JavaScript, no ORM, no new dependencies unless the plan calls for them.

### Gotchas

- Service code wraps work in `conn.transaction()`; in tests these become savepoints inside the per-test rollback.
- Back-to-back bookings (18:00–19:00 then 19:00–20:00) must be **allowed** — ranges are half-open `[)`.
- A trainer who is also a member cannot teach and train at overlapping times; the DB already rejects it.
- Expected seed-data numbers (debts, revenue, utilization) are hard-coded in the Task 14 acceptance tests; if one
  fails, fix the code, not the test, unless you re-derived the arithmetic by hand.
