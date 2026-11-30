# Gym Management & Personal Training Schedule — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the single-site gym MVP described in the PRD: members and staff, packages with recurring invoices and payments, group-class and PT scheduling that never double-books, room maintenance, a weekly calendar, and basic reports, behind role-based login, with a Vietnamese web UI.

**Architecture:** PostgreSQL is the source of truth for every business rule (section 6 of the PRD). No-overlap rules are `EXCLUDE USING gist` constraints on `tstzrange` columns. Cross-table rules (capacity, eligibility, maintenance, payment caps) are `BEFORE` triggers that raise Vietnamese messages. A thin Python service layer (raw SQL via psycopg 3, no ORM) turns DB errors into `BusinessError`. FastAPI serves server-rendered Jinja2 pages (no JavaScript), with role checks in route dependencies.

**Tech Stack:** Python ≥ 3.12, PostgreSQL 16 (extensions `btree_gist`, `unaccent`), psycopg 3 + psycopg_pool, FastAPI, Jinja2, Starlette `SessionMiddleware` (signed cookie), argon2-cffi, pytest + httpx `TestClient`, Docker Compose for Postgres.

**Spec:** `Đặc tả sản phẩm – #9 Quản lý phòng gym & Lịch tập cá nhân.md` (repo root). Executors read both documents.

## Global Constraints

- Every rule BR-01…BR-17 holds "ngay cả khi dữ liệu được nhập không qua giao diện". Enforce it in the database (constraint or trigger). Python checks only improve the messages.
- Invoices, payments and maintenance tickets are never deleted, only given a new status. Sessions and enrollments are cancelled, never deleted.
- UI language is Vietnamese. Dates show as `dd/mm/yyyy`, money as `1.500.000 ₫`, times in `Asia/Ho_Chi_Minh` (UTC+7, no DST).
- A rejection shows the reason in Vietnamese and names the conflict, e.g. `HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối).`
- Roles: **Quản lý** (manager) can do everything. **Lễ tân** (receptionist) handles daily operations but cannot delete data or change package prices. **HLV** (trainer) sees only their own schedule and rosters, never payment information.
- Billing cycles are 1, 3 or 12 months, and price must be > 0. An invoice is due 7 days after its period starts. Each session lasts 30–120 minutes.
- Calendar and report queries return in < 1 s with about 1 year of data (~500 members, ~5,000 sessions).
- Out of scope: member self-booking, multiple branches, online payment, refunds, promotions, per-equipment tracking, check-in, staff payroll/rosters, email/SMS.

## Decisions on the PRD's open questions and ambiguities

These are defaults chosen to unblock implementation. Each one is isolated, so changing it later is a local edit.

1. **Due date = debt threshold (§9 Q1):** one milestone, as BR-09 states. `due_date = period_start + 7`. An invoice that is not fully paid becomes `overdue` the day after `due_date`, and its member counts as in debt (`nợ phí`) from that day.
2. **Pausing (§9 Q2) and billing runs:** each billing run bills every period elapsed since a subscription's last invoice, up to the period containing the run date, so a missed or late run never skips a period. Paused subscriptions get no new invoices. Resuming immediately bills the period containing the resume date (app clock), and the next run continues after it, so the periods spent paused are never billed. Subscriptions have no end date, so nothing gets extended.
3. **Late PT cancellation (§9 Q3):** free and unlimited.
4. **PT price (§9 Q4):** PT sessions are included in the package. There is no separate charge.
5. **Invoice status** is computed in a view (`invoice_status`), not stored, so "Quá hạn" is always current without a cron job.
6. **Revenue** (FR-22) is cash collected: payments grouped by the month of `paid_at` (VN time) and by package.
7. **"Hội viên sắp hết gói trong 7 ngày"** means an active subscription whose *current billing period* ends within the next 7 days, i.e. renewal is due.
8. **Scheduled sessions are immutable.** To move one, cancel it and create a new one. This keeps the overlap logic simple and the history honest.
9. **A maintenance ticket cannot be created over already-scheduled sessions** in that room. The error lists them so staff cancel them first. Completing a ticket frees the room.
10. **A person who is both trainer and member** cannot teach and train at overlapping times. Both directions are checked.
11. **Only the three roles in PRD §3 log in.** Technicians don't log in, and receptionists file tickets for them. Accounts are created with the CLI (`python -m app.cli create-user`).

## Hand-off: who builds what

| Tasks | Owner | Notes |
|---|---|---|
| 1–10 | Claude (subagent-driven, reviewed per task) | Database, services, seed, web foundation, member/staff and billing screens |
| **11, 12, 13** | **Teammate** | Rooms/classes/maintenance screens, PT and enrollment screens, weekly calendar, reports screen and permission matrix |
| **14** | **Teammate** (after 11–13) | End-to-end acceptance tests over HTTP plus README. Needs every screen. |

**For the teammate:**
- Continue on branch `feat/gym-mvp`. Tasks 1–10 are committed there, and each task's commit message names its features.
- Every service function your screens call already exists and is tested: `app/services/scheduling.py`, `maintenance.py`, `reports.py`, `people.py`, `clock.py`. The **Interfaces** block of each of your tasks lists the exact signatures.
- Copy the patterns from Tasks 9–10 (`app/web/routes/members.py`, `billing.py` and their templates):
  - `Depends(DESK|MANAGER|ANY)` for roles
  - `BusinessError` → re-render the form with `error` and status 400 (multi-field forms)
  - `flash()` + `redirect()` (one-button actions)
  - the `macros.html` helpers
- Register each new router in `app/web/routes/__init__.py`.
- In `sessions.py`, declare `/sessions/new-class` and `/sessions/new-pt` **before** `/sessions/{session_id}`.
- Run: `docker compose up -d db`, then `.venv/bin/pytest`. Demo data: `python -m app.cli migrate && python -m app.cli seed`, then `uvicorn app.web.main:app --reload`, and log in as `quanly` / `matkhau123`.
- Until Task 11 lands, links to `/sessions/…`, `/rooms`, `/maintenance`, `/week` and `/reports` in the nav and on member pages return 404. That's expected.
- After pulling, recreate any dev DB (`docker compose down -v && docker compose up -d db`, then `python -m app.cli migrate && python -m app.cli seed`): migrations 003/004 were edited before release.
- Any new date/time rule must use SQL `app_today()` / `clock.today(conn)`, never the wall clock (`now()`, `datetime.now()`), so pinned-date tests work.
- Validation errors (e.g. a non-numeric path parameter like `/members/abc`) now render a Vietnamese 422 page ("Dữ liệu gửi lên không hợp lệ.").
- Billing: each run bills every elapsed period since the last invoice; resuming a paused package bills the current period immediately; paused periods are never billed. In the README (Task 14), recommend scheduling `python -m app.cli billing` daily, and note that multi-worker deploys must set `SECRET_KEY`.

### Known follow-ups after Tasks 1–10 (from reviews, not yet fixed)
- `NumericValueOutOfRange` shows "Số tiền quá lớn." even for oversized integers. Use a neutral message or bound `parse_int`.
- If billing runs were missed before a pause, those active periods stay unbilled after resume.
- Possible gaps for Task 14 and the README:
  - creating sessions in the past;
  - very old or far-future subscription start dates;
  - invoice and people lists are capped at 500 and 50 rows with no paging;
  - "Kết thúc gói" has no confirmation step;
  - English CLI messages.
- Missing tests, coverable by Task 13's permission matrix and the acceptance tests:
  - trainers getting 403 on billing pages;
  - the manager editing a package successfully;
  - 404s on invoices and subscriptions.

## Review Focus

These five inputs aren't tested by the PRD's acceptance list but will hit real users. Each one has a test in the owning task.

1. **Back-to-back bookings** (18:00–19:00, then 19:00–20:00 for the same trainer or room) must be *allowed*. Ranges are half-open `[)`. Tested in Task 5.
2. **Two receptionists booking the last seat or paying the same invoice at once.** Only one wins and the other gets a clear message, with no over-capacity and no overpayment. Tested in Task 4 (payments) and Task 6 (last seat).
3. **Subscriptions starting on the 29th–31st.** Periods must be contiguous with no gaps (31/01 → 28/02 → 31/03), and re-running billing must never create a duplicate. Tested in Task 3.
4. **Time zones.** A class typed as 18:00 is stored, shown and quoted in error messages as 18:00 Vietnam time, whatever the DB session timezone. Sessions crossing midnight (23:30–00:30) still conflict correctly. Tested in Task 5, plus form parsing in Task 8.
5. **A trainer who is also a member** (FR-03 makes this normal) enrolling in a class while teaching, or being scheduled to teach while enrolled. Both are rejected. Tested in Task 6.

---

## File Structure

```
.gitignore
docker-compose.yml                 Postgres 16 for dev + tests
requirements.txt / requirements-dev.txt
pytest.ini
README.md
app/
  __init__.py
  config.py                        env-driven settings (DB URLs, secret, TZ)
  db.py                            connect(), get_pool() (dict rows, VN timezone)
  errors.py                        BusinessError + psycopg error → Vietnamese message
  migrate.py                       applies app/migrations/*.sql once each
  migrations/
    001_base.sql                   extensions, app_today(), formatting fns, reject_change()
    002_people.sql                 person, member, staff, app_user
    003_billing.sql                package, subscription, invoice, payment, views, billing fns
    004_scheduling.sql             room, maintenance_ticket, training_session, enrollment, triggers
  services/
    clock.py                       today(conn) — honours app.today override
    people.py                      F1: members, staff, search
    auth.py                        users, password hashing, login check
    packages.py                    F2: packages, subscriptions
    billing.py                     F3: invoices, payments, billing run, debtors
    scheduling.py                  F4–F6: rooms, classes, PT, enrollment, listings
    maintenance.py                 F7: tickets
    reports.py                     F8: FR-22 reports
  seed.py                          deterministic sample data (relative to a given day)
  cli.py                           migrate | create-user | seed | billing
  web/
    __init__.py
    main.py                        create_app(), exception handlers, `app`
    deps.py                        get_conn, current_user, role guards
    templating.py                  Jinja env, render/redirect/flash
    formatting.py                  VND/date/time formatting + form parsing
    routes/{__init__,auth,members,staff,packages,billing,rooms,sessions,maintenance,week,reports}.py
    templates/…                    one folder per area (listed in each task)
    static/app.css
tests/
  __init__.py
  conftest.py                      test DB creation, rollback-per-test `conn`, web fixtures
  factories.py                     tiny helpers that build data through the services
  test_*.py                        one file per area (named in each task)
```

**How tests isolate:** the session fixture recreates `gym_test` and migrates it. The `conn` fixture opens a non-autocommit connection and rolls back after each test. Service functions wrap writes in `with conn.transaction()`, which becomes a savepoint inside the test transaction. Production uses a pool in **autocommit** mode, so the same `with conn.transaction()` is a real transaction that commits before the response is sent. Concurrency tests use the `committed_url` fixture, which truncates afterwards.

**How "today" is controlled:** every date rule calls SQL `app_today()`, which returns `current_setting('app.today')` if set, else today's date in VN time. Tests and the seed pin it with `SELECT set_config('app.today', '2026-11-04', true)`, which is scoped to the transaction.

---

### Task 1: Project scaffold, DB harness, migration runner, base SQL

**Files:**
- Create: `.gitignore`, `docker-compose.yml`, `requirements.txt`, `requirements-dev.txt`, `pytest.ini`
- Create: `app/__init__.py`, `app/config.py`, `app/db.py`, `app/errors.py`, `app/migrate.py`, `app/migrations/001_base.sql`
- Create: `tests/__init__.py`, `tests/conftest.py`, `tests/factories.py`
- Test: `tests/test_base.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `app.config.DATABASE_URL: str`, `TEST_DATABASE_URL: str`, `SECRET_KEY: str`, `TZ = "Asia/Ho_Chi_Minh"`
  - `app.db.connect(url: str | None = None, *, autocommit: bool = False) -> psycopg.Connection` (dict rows, session tz VN)
  - `app.db.get_pool(url: str) -> psycopg_pool.ConnectionPool` (autocommit connections)
  - `app.errors.BusinessError(Exception)`; `app.errors.business_rules()` context manager; `app.errors.CONSTRAINT_MESSAGES: dict[str, str]`
  - `app.migrate.migrate(conn) -> list[str]` (does **not** commit)
  - SQL: `app_today() -> date`, `fmt_vnd(numeric) -> text`, `fmt_slot(tstzrange) -> text` (`"18:00–19:00 ngày 03/11/2026"`), `fmt_span(tstzrange) -> text` (`"từ 08:00 06/11/2026 đến 12:00 06/11/2026"`), trigger fn `reject_change()` (raises `TG_ARGV[0]`)
  - Fixtures: `database_url`, `conn`. Factories: `VN`, `unique()`, `phone()`, `at(day, "HH:MM")`, `set_today(conn, day)`

- [ ] **Step 1: Initialise the repo and environment files**

```bash
cd /home/karpy/Lab/m3
git init
```

`.gitignore`:
```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.env
```

`docker-compose.yml`:
```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: gym
      POSTGRES_PASSWORD: gym
      POSTGRES_DB: gym
    ports:
      - "5432:5432"
    volumes:
      - gymdata:/var/lib/postgresql/data
volumes:
  gymdata:
```

`requirements.txt`:
```
fastapi>=0.115
uvicorn[standard]>=0.32
jinja2>=3.1
python-multipart>=0.0.12
psycopg[binary,pool]>=3.2
itsdangerous>=2.2
argon2-cffi>=23.1
```

`requirements-dev.txt`:
```
-r requirements.txt
pytest>=8.3
httpx>=0.27
```

`pytest.ini`:
```ini
[pytest]
testpaths = tests
pythonpath = .
addopts = -m "not slow"
markers =
    slow: performance tests with a year of data (run with: pytest -m slow)
```

```bash
docker compose up -d db
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

- [ ] **Step 2: Write config, db, errors, migrate**

`app/__init__.py`: empty file.

`app/config.py`:
```python
import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://gym:gym@localhost:5432/gym")
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://gym:gym@localhost:5432/gym_test")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
TZ = "Asia/Ho_Chi_Minh"
```

`app/db.py`:
```python
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config


def _kwargs(autocommit: bool) -> dict:
    return {"row_factory": dict_row, "autocommit": autocommit, "options": f"-c timezone={config.TZ}"}


def connect(url: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(url or config.DATABASE_URL, **_kwargs(autocommit))


_pools: dict[str, ConnectionPool] = {}


def get_pool(url: str) -> ConnectionPool:
    """Autocommit pool: each `with conn.transaction()` in a service is a real, committed transaction."""
    if url not in _pools:
        _pools[url] = ConnectionPool(url, kwargs=_kwargs(autocommit=True), min_size=1, max_size=10, open=True)
    return _pools[url]
```

`app/errors.py`:
```python
from contextlib import contextmanager

import psycopg
from psycopg import errors as pg


class BusinessError(Exception):
    """A rejected operation. str(error) is a Vietnamese message that is safe to show to users."""


# Constraint / unique-index name -> message. Trigger errors (RAISE EXCEPTION) carry their own message.
CONSTRAINT_MESSAGES: dict[str, str] = {
    "person_phone_key": "Số điện thoại đã được dùng cho người khác.",
    "person_email_key": "Email đã được dùng cho người khác.",
    "person_phone_format": "Số điện thoại không hợp lệ (cần 10 chữ số, bắt đầu bằng 0).",
    "person_name_not_blank": "Họ tên không được để trống.",
    "staff_type_valid": "Loại nhân viên phải là HLV, kỹ thuật viên hoặc lễ tân.",
    "app_user_username_key": "Tên đăng nhập đã tồn tại.",
    "package_name_key": "Tên gói đã tồn tại.",
    "package_price_positive": "Giá gói phải lớn hơn 0.",
    "package_cycle_valid": "Chu kỳ thanh toán phải là 1, 3 hoặc 12 tháng.",
    "subscription_one_active_per_member": "Hội viên đã có một gói đang hiệu lực. Hãy tạm dừng hoặc kết thúc gói đó trước.",
    "invoice_one_per_period": "Kỳ thanh toán này đã có hóa đơn.",
    "payment_amount_positive": "Số tiền thanh toán phải lớn hơn 0.",
    "payment_method_valid": "Hình thức thanh toán phải là tiền mặt, chuyển khoản hoặc thẻ.",
    "room_name_key": "Tên phòng đã tồn tại.",
    "room_capacity_positive": "Sức chứa phòng phải lớn hơn 0.",
    "session_duration_valid": "Mỗi buổi tập phải dài từ 30 đến 120 phút.",
    "session_capacity_positive": "Sĩ số tối đa phải lớn hơn 0.",
    "session_kind_fields": "Thông tin buổi tập không hợp lệ (lớp nhóm cần tên lớp; buổi PT cần hội viên).",
    "session_trainer_no_overlap": "HLV vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "session_room_no_overlap": "Phòng vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "enrollment_member_no_overlap": "Hội viên vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "enrollment_one_active_per_member_session": "Hội viên đã ghi danh buổi này.",
    "maintenance_period_valid": "Thời gian kết thúc bảo trì phải sau thời gian bắt đầu.",
}


def translate(exc: psycopg.Error) -> BusinessError | None:
    if isinstance(exc, pg.RaiseException):
        return BusinessError(exc.diag.message_primary)
    name = exc.diag.constraint_name
    if name in CONSTRAINT_MESSAGES:
        return BusinessError(CONSTRAINT_MESSAGES[name])
    if isinstance(exc, pg.ForeignKeyViolation):
        return BusinessError("Dữ liệu tham chiếu không tồn tại.")
    if isinstance(exc, pg.DeadlockDetected | pg.SerializationFailure):
        return BusinessError("Hệ thống đang bận, vui lòng thử lại.")
    return None


@contextmanager
def business_rules():
    """Re-raise known database rule violations as BusinessError.

    Use as `with business_rules(), conn.transaction():` so the transaction rolls back first.
    """
    try:
        yield
    except psycopg.Error as exc:
        translated = translate(exc)
        if translated is None:
            raise
        raise translated from exc
```

`app/migrate.py`:
```python
from pathlib import Path

from app import db

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def migrate(conn) -> list[str]:
    """Apply pending migrations in filename order. The caller commits."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    applied = {row["name"] for row in conn.execute("SELECT name FROM schema_migrations")}
    done = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            continue
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        done.append(path.name)
    return done


if __name__ == "__main__":
    with db.connect() as connection:
        print(migrate(connection))
        connection.commit()
```

- [ ] **Step 3: Write `001_base.sql`**

`app/migrations/001_base.sql`:
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- "Today" for all business rules. Tests/seed pin it per transaction with:
--   SELECT set_config('app.today', '2026-11-04', true);
CREATE FUNCTION app_today() RETURNS date
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(NULLIF(current_setting('app.today', true), '')::date,
                    (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date)
$$;

CREATE FUNCTION fmt_vnd(amount numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT replace(to_char(amount, 'FM999,999,999,999'), ',', '.') || ' ₫'
$$;

-- '18:00–19:00 ngày 03/11/2026' (always Vietnam time, whatever the session timezone)
CREATE FUNCTION fmt_slot(p tstzrange) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT to_char(lower(p) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'HH24:MI') || '–'
        || to_char(upper(p) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'HH24:MI') || ' ngày '
        || to_char(lower(p) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'DD/MM/YYYY')
$$;

-- 'từ 08:00 06/11/2026 đến 12:00 06/11/2026' (for multi-hour / multi-day maintenance)
CREATE FUNCTION fmt_span(p tstzrange) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT 'từ ' || to_char(lower(p) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'HH24:MI DD/MM/YYYY')
        || ' đến ' || to_char(upper(p) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'HH24:MI DD/MM/YYYY')
$$;

-- Generic trigger: reject the operation with the message passed as the first trigger argument.
CREATE FUNCTION reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%', TG_ARGV[0];
END $$;
```

- [ ] **Step 4: Write test fixtures and factories**

`tests/__init__.py`: empty file.

`tests/conftest.py`:
```python
import psycopg
import pytest

from app import config, db
from app.migrate import migrate


def _split(url: str) -> tuple[str, str]:
    base, name = url.rsplit("/", 1)
    return base + "/postgres", name.split("?")[0]


@pytest.fixture(scope="session")
def database_url() -> str:
    """Fresh, fully migrated test database once per test run."""
    admin_url, name = _split(config.TEST_DATABASE_URL)
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{name}"')
    with db.connect(config.TEST_DATABASE_URL) as connection:
        migrate(connection)
        connection.commit()
    return config.TEST_DATABASE_URL


@pytest.fixture
def conn(database_url):
    """A connection whose whole test runs in one transaction that is rolled back."""
    with db.connect(database_url) as connection:
        yield connection
        connection.rollback()
```

`tests/factories.py`:
```python
"""Small helpers that build test data through the real services. Extended task by task."""
import itertools
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")
_seq = itertools.count(1)


def unique() -> int:
    return next(_seq)


def phone() -> str:
    return f"09{unique():08d}"


def at(day: date, hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=VN)


def set_today(conn, day: date) -> None:
    conn.execute("SELECT set_config('app.today', %s, true)", (day.isoformat(),))
```

- [ ] **Step 5: Write the failing tests**

`tests/test_base.py`:
```python
from datetime import date

import pytest

from app.errors import BusinessError, business_rules
from app.migrate import migrate
from tests.factories import set_today


def test_migrate_is_idempotent(conn):
    assert migrate(conn) == []


def test_app_today_can_be_pinned_per_transaction(conn):
    assert isinstance(conn.execute("SELECT app_today() AS d").fetchone()["d"], date)
    set_today(conn, date(2026, 11, 4))
    assert conn.execute("SELECT app_today() AS d").fetchone()["d"] == date(2026, 11, 4)


def test_formatting_functions(conn):
    row = conn.execute(
        "SELECT fmt_vnd(1500000) AS money,"
        " fmt_slot(tstzrange('2026-11-03 18:00+07', '2026-11-03 19:00+07')) AS slot,"
        " fmt_span(tstzrange('2026-11-06 08:00+07', '2026-11-06 12:00+07')) AS span"
    ).fetchone()
    assert row == {
        "money": "1.500.000 ₫",
        "slot": "18:00–19:00 ngày 03/11/2026",
        "span": "từ 08:00 06/11/2026 đến 12:00 06/11/2026",
    }


def test_trigger_messages_become_business_errors(conn):
    with pytest.raises(BusinessError, match="^Lỗi thử nghiệm$"):
        with business_rules(), conn.transaction():
            conn.execute("DO $$ BEGIN RAISE EXCEPTION 'Lỗi thử nghiệm'; END $$")
    # the connection is still usable after the savepoint rollback
    assert conn.execute("SELECT 1 AS one").fetchone()["one"] == 1
```

- [ ] **Step 6: Run the tests**

Run: `.venv/bin/pytest tests/test_base.py -v`
Expected: 4 passed. If you see `connection refused`, run `docker compose up -d db` and wait a few seconds.

- [ ] **Step 7: Commit**

```bash
git add .gitignore docker-compose.yml requirements*.txt pytest.ini app tests "Đặc tả sản phẩm – #9 Quản lý phòng gym & Lịch tập cá nhân.md" docs
git commit -m "chore: scaffold project, DB harness and migration runner"
```

---

### Task 2: People, staff and login accounts (F1, BR-01…BR-03)

**Files:**
- Create: `app/migrations/002_people.sql`, `app/services/__init__.py`, `app/services/people.py`, `app/services/auth.py`
- Modify: `tests/factories.py` (append)
- Test: `tests/test_people.py`

**Interfaces:**
- Consumes: `business_rules`, `BusinessError` (Task 1).
- Produces:
  - Tables `person(id, full_name, phone, email, date_of_birth)`, `member(person_id, joined_on)`, `staff(person_id, staff_type, specialty)`, `app_user(id, username, password_hash, role, staff_person_id, is_active)`; SQL `person_name(bigint) -> text`
  - `people.STAFF_TYPES = ("trainer", "technician", "receptionist")`
  - `people.normalize_phone(raw: str) -> str`, `people.normalize_email(raw: str | None) -> str | None`
  - `people.create_person(conn, *, full_name, phone, email=None, date_of_birth=None) -> int`
  - `people.make_member(conn, person_id: int) -> None`, `people.make_staff(conn, person_id: int, *, staff_type: str, specialty: str | None = None) -> None`
  - `people.create_member(conn, *, full_name, phone, email=None, date_of_birth=None) -> int`
  - `people.create_staff(conn, *, full_name, phone, staff_type, specialty=None, email=None, date_of_birth=None) -> int`
  - `people.update_person(conn, person_id, *, full_name, phone, email=None, date_of_birth=None) -> None`
  - `people.update_staff(conn, person_id, *, staff_type, specialty=None) -> None`
  - `people.get_person(conn, person_id) -> dict | None`, `people.find_by_phone(conn, phone) -> dict | None`. Row keys: `id, full_name, phone, email, date_of_birth, is_member, staff_type, specialty`
  - `people.search_people(conn, q: str = "", *, members_only: bool = False, limit: int = 50) -> list[dict]`
  - `people.list_staff(conn, staff_type: str | None = None) -> list[dict]`
  - `auth.ROLES = ("manager", "receptionist", "trainer")`
  - `auth.create_user(conn, *, username, password, role, staff_person_id=None) -> int`
  - `auth.authenticate(conn, username, password) -> dict | None` (`{"id": int}`)
  - `auth.get_user(conn, user_id) -> dict | None` (keys `id, username, role, staff_person_id, is_active, display_name`)
  - Factories: `member(conn, name="Hội viên Test") -> int`, `staff(conn, staff_type, name=None, specialty=None) -> int`, `trainer(conn, name="HLV Test") -> int`, `technician(conn, name="KTV Test") -> int`

- [ ] **Step 1: Write the failing tests**

`tests/test_people.py`:
```python
import psycopg
import pytest

from app.errors import BusinessError
from app.services import auth, people
from tests import factories as f


def test_create_member_normalises_and_is_searchable(conn):
    pid = people.create_member(conn, full_name="  Nguyễn   Văn An ", phone="0901 234 567", email="An@Example.com")
    person = people.get_person(conn, pid)
    assert person["full_name"] == "Nguyễn Văn An"
    assert person["phone"] == "0901234567"
    assert person["email"] == "an@example.com"
    assert person["is_member"] is True and person["staff_type"] is None
    for query in ("nguyen van an", "1234", "an@example"):
        assert [r["id"] for r in people.search_people(conn, query)] == [pid], query


def test_phone_is_unique_regardless_of_formatting(conn):
    people.create_member(conn, full_name="A", phone="0901234567")
    with pytest.raises(BusinessError, match="Số điện thoại đã được dùng"):
        people.create_member(conn, full_name="B", phone="+84 901 234 567")


def test_email_is_unique_case_insensitively(conn):
    people.create_member(conn, full_name="A", phone=f.phone(), email="a@gym.vn")
    with pytest.raises(BusinessError, match="Email đã được dùng"):
        people.create_member(conn, full_name="B", phone=f.phone(), email="A@GYM.VN")


@pytest.mark.parametrize("raw", ["12345", "1901234567", "09012345678", "abc", ""])
def test_invalid_phone_is_rejected(conn, raw):
    with pytest.raises(BusinessError, match="Số điện thoại không hợp lệ"):
        people.create_member(conn, full_name="X", phone=raw)


def test_staff_type_is_enforced_even_outside_the_app(conn):
    pid = people.create_person(conn, full_name="Y", phone=f.phone())
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO staff (person_id, staff_type) VALUES (%s, 'cleaner')", (pid,))
    with pytest.raises(BusinessError, match="Loại nhân viên"):
        people.make_staff(conn, pid, staff_type="cleaner")


def test_specialty_is_kept_only_for_trainers(conn):
    t = people.create_staff(conn, full_name="T", phone=f.phone(), staff_type="trainer", specialty="Yoga")
    r = people.create_staff(conn, full_name="R", phone=f.phone(), staff_type="receptionist", specialty="Yoga")
    assert people.get_person(conn, t)["specialty"] == "Yoga"
    assert people.get_person(conn, r)["specialty"] is None


def test_staff_can_become_member_without_retyping(conn):
    lan = people.create_staff(conn, full_name="Trần Thị Lan", phone=f.phone(), staff_type="trainer", specialty="Tăng cơ")
    people.make_member(conn, lan)
    person = people.get_person(conn, lan)
    assert person["is_member"] is True and person["staff_type"] == "trainer"
    assert conn.execute("SELECT count(*) AS n FROM person").fetchone()["n"] == 1
    with pytest.raises(BusinessError, match="đã là hội viên"):
        people.make_member(conn, lan)


def test_update_person_and_staff_type(conn):
    pid = f.staff(conn, "receptionist", "Hoa")
    people.update_person(conn, pid, full_name="Đỗ Thị Hoa", phone="0900000099", email=None)
    people.update_staff(conn, pid, staff_type="trainer", specialty="Pilates")
    person = people.get_person(conn, pid)
    assert (person["full_name"], person["phone"], person["staff_type"], person["specialty"]) == (
        "Đỗ Thị Hoa", "0900000099", "trainer", "Pilates")
    assert [s["id"] for s in people.list_staff(conn, "trainer")] == [pid]


def test_login_roundtrip(conn):
    tid = f.trainer(conn, "HLV Test")
    uid = auth.create_user(conn, username="HLV.Test", password="matkhau123", role="trainer", staff_person_id=tid)
    assert auth.authenticate(conn, "hlv.test", "matkhau123") == {"id": uid}
    assert auth.authenticate(conn, "hlv.test", "sai-mat-khau") is None
    assert auth.authenticate(conn, "khong-ton-tai", "matkhau123") is None
    user = auth.get_user(conn, uid)
    assert (user["role"], user["display_name"], user["staff_person_id"]) == ("trainer", "HLV Test", tid)


def test_trainer_account_must_link_to_a_trainer(conn):
    receptionist = f.staff(conn, "receptionist")
    with pytest.raises(BusinessError, match="Tài khoản HLV"):
        auth.create_user(conn, username="x", password="matkhau123", role="trainer", staff_person_id=receptionist)
    with pytest.raises(BusinessError, match="ít nhất 8"):
        auth.create_user(conn, username="y", password="ngan", role="manager")
```

Append to `tests/factories.py`:
```python
from app.services import people  # noqa: E402


def member(conn, name: str = "Hội viên Test") -> int:
    return people.create_member(conn, full_name=name, phone=phone())


def staff(conn, staff_type: str, name: str | None = None, specialty: str | None = None) -> int:
    return people.create_staff(conn, full_name=name or f"Nhân viên {unique()}", phone=phone(),
                               staff_type=staff_type, specialty=specialty)


def trainer(conn, name: str = "HLV Test") -> int:
    return staff(conn, "trainer", name, "Yoga")


def technician(conn, name: str = "KTV Test") -> int:
    return staff(conn, "technician", name)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_people.py -v`
Expected: collection error `ModuleNotFoundError: No module named 'app.services'`.

- [ ] **Step 3: Write the migration**

`app/migrations/002_people.sql`:
```sql
CREATE TABLE person (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name     text NOT NULL CONSTRAINT person_name_not_blank CHECK (btrim(full_name) <> ''),
    phone         text NOT NULL CONSTRAINT person_phone_format CHECK (phone ~ '^0[0-9]{9}$'),
    email         text CONSTRAINT person_email_lowercase CHECK (email = lower(email)),
    date_of_birth date,
    created_at    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT person_phone_key UNIQUE (phone)                       -- BR-01
);
CREATE UNIQUE INDEX person_email_key ON person (email);               -- BR-01 (NULLs allowed, lowercase enforced)

CREATE FUNCTION person_name(p_id bigint) RETURNS text
LANGUAGE sql STABLE AS $$ SELECT full_name FROM person WHERE id = p_id $$;

-- BR-02: member and staff are roles of one person.
CREATE TABLE member (
    person_id bigint PRIMARY KEY REFERENCES person (id),
    joined_on date NOT NULL DEFAULT app_today()
);

CREATE TABLE staff (
    person_id  bigint PRIMARY KEY REFERENCES person (id),
    staff_type text NOT NULL                                          -- BR-03: exactly one type
               CONSTRAINT staff_type_valid CHECK (staff_type IN ('trainer', 'technician', 'receptionist')),
    specialty  text,
    CONSTRAINT staff_specialty_only_trainer CHECK (staff_type = 'trainer' OR specialty IS NULL)
);

CREATE TABLE app_user (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username        text NOT NULL CONSTRAINT app_user_username_key UNIQUE,
    password_hash   text NOT NULL,
    role            text NOT NULL CONSTRAINT app_user_role_valid CHECK (role IN ('manager', 'receptionist', 'trainer')),
    staff_person_id bigint REFERENCES staff (person_id),
    is_active       boolean NOT NULL DEFAULT true,
    CONSTRAINT app_user_trainer_has_staff CHECK (role <> 'trainer' OR staff_person_id IS NOT NULL)
);
```

- [ ] **Step 4: Write the services**

`app/services/__init__.py`: empty file.

`app/services/people.py`:
```python
import re
from datetime import date

from app.errors import BusinessError, business_rules

STAFF_TYPES = ("trainer", "technician", "receptionist")

_COLUMNS = ("p.id, p.full_name, p.phone, p.email, p.date_of_birth,"
            " (m.person_id IS NOT NULL) AS is_member, s.staff_type, s.specialty")
_FROM = "person p LEFT JOIN member m ON m.person_id = p.id LEFT JOIN staff s ON s.person_id = p.id"


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"[\s.\-()]", "", raw or "")
    if digits.startswith("+84"):
        digits = "0" + digits[3:]
    elif digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    if not re.fullmatch(r"0\d{9}", digits):
        raise BusinessError("Số điện thoại không hợp lệ (cần 10 chữ số, bắt đầu bằng 0).")
    return digits


def normalize_email(raw: str | None) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise BusinessError("Email không hợp lệ.")
    return value


def _clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise BusinessError("Họ tên không được để trống.")
    return name


def get_person(conn, person_id: int) -> dict | None:
    return conn.execute(f"SELECT {_COLUMNS} FROM {_FROM} WHERE p.id = %s", (person_id,)).fetchone()


def find_by_phone(conn, phone: str) -> dict | None:
    return conn.execute(f"SELECT {_COLUMNS} FROM {_FROM} WHERE p.phone = %s",
                        (normalize_phone(phone),)).fetchone()


def search_people(conn, q: str = "", *, members_only: bool = False, limit: int = 50) -> list[dict]:
    sql = f"SELECT {_COLUMNS} FROM {_FROM} WHERE TRUE"
    params: list = []
    if members_only:
        sql += " AND m.person_id IS NOT NULL"
    term = (q or "").strip()
    if term:
        conditions = ["unaccent(p.full_name) ILIKE unaccent(%s)", "p.email ILIKE %s"]
        params += [f"%{term}%", f"%{term}%"]
        digits = re.sub(r"\D", "", term)
        if digits:
            conditions.append("p.phone LIKE %s")
            params.append(f"%{digits}%")
        sql += " AND (" + " OR ".join(conditions) + ")"
    sql += " ORDER BY p.full_name, p.id LIMIT %s"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def list_staff(conn, staff_type: str | None = None) -> list[dict]:
    sql = f"SELECT {_COLUMNS} FROM {_FROM} WHERE s.person_id IS NOT NULL"
    params: list = []
    if staff_type:
        sql += " AND s.staff_type = %s"
        params.append(staff_type)
    return conn.execute(sql + " ORDER BY p.full_name, p.id", params).fetchall()


def create_person(conn, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> int:
    values = (_clean_name(full_name), normalize_phone(phone), normalize_email(email), date_of_birth)
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO person (full_name, phone, email, date_of_birth) VALUES (%s, %s, %s, %s) RETURNING id",
            values).fetchone()["id"]


def make_member(conn, person_id: int) -> None:
    with business_rules(), conn.transaction():
        cur = conn.execute("INSERT INTO member (person_id) VALUES (%s) ON CONFLICT DO NOTHING", (person_id,))
        if cur.rowcount == 0:
            raise BusinessError("Người này đã là hội viên.")


def _check_staff_type(staff_type: str, specialty: str | None) -> str | None:
    if staff_type not in STAFF_TYPES:
        raise BusinessError("Loại nhân viên phải là HLV, kỹ thuật viên hoặc lễ tân.")
    specialty = (specialty or "").strip() or None
    return specialty if staff_type == "trainer" else None


def make_staff(conn, person_id: int, *, staff_type: str, specialty: str | None = None) -> None:
    specialty = _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        cur = conn.execute(
            "INSERT INTO staff (person_id, staff_type, specialty) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (person_id, staff_type, specialty))
        if cur.rowcount == 0:
            raise BusinessError("Người này đã là nhân viên.")


def create_member(conn, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> int:
    with business_rules(), conn.transaction():
        person_id = create_person(conn, full_name=full_name, phone=phone, email=email, date_of_birth=date_of_birth)
        make_member(conn, person_id)
    return person_id


def create_staff(conn, *, full_name: str, phone: str, staff_type: str, specialty: str | None = None,
                 email: str | None = None, date_of_birth: date | None = None) -> int:
    _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        person_id = create_person(conn, full_name=full_name, phone=phone, email=email, date_of_birth=date_of_birth)
        make_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
    return person_id


def update_person(conn, person_id: int, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> None:
    values = (_clean_name(full_name), normalize_phone(phone), normalize_email(email), date_of_birth, person_id)
    with business_rules(), conn.transaction():
        cur = conn.execute(
            "UPDATE person SET full_name = %s, phone = %s, email = %s, date_of_birth = %s WHERE id = %s", values)
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy người này.")


def update_staff(conn, person_id: int, *, staff_type: str, specialty: str | None = None) -> None:
    specialty = _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE staff SET staff_type = %s, specialty = %s WHERE person_id = %s",
                           (staff_type, specialty, person_id))
        if cur.rowcount == 0:
            raise BusinessError("Người này không phải nhân viên.")
```

`app/services/auth.py`:
```python
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.errors import BusinessError, business_rules

ROLES = ("manager", "receptionist", "trainer")
_hasher = PasswordHasher()


def create_user(conn, *, username: str, password: str, role: str, staff_person_id: int | None = None) -> int:
    username = (username or "").strip().lower()
    if not username:
        raise BusinessError("Tên đăng nhập không được để trống.")
    if len(password or "") < 8:
        raise BusinessError("Mật khẩu phải có ít nhất 8 ký tự.")
    if role not in ROLES:
        raise BusinessError("Vai trò không hợp lệ.")
    if role == "trainer":
        row = None
        if staff_person_id is not None:
            row = conn.execute("SELECT staff_type FROM staff WHERE person_id = %s", (staff_person_id,)).fetchone()
        if row is None or row["staff_type"] != "trainer":
            raise BusinessError("Tài khoản HLV phải gắn với một nhân viên là huấn luyện viên.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO app_user (username, password_hash, role, staff_person_id) VALUES (%s, %s, %s, %s) RETURNING id",
            (username, _hasher.hash(password), role, staff_person_id)).fetchone()["id"]


def authenticate(conn, username: str, password: str) -> dict | None:
    row = conn.execute("SELECT id, password_hash, is_active FROM app_user WHERE username = %s",
                       ((username or "").strip().lower(),)).fetchone()
    if row is None or not row["is_active"]:
        return None
    try:
        _hasher.verify(row["password_hash"], password or "")
    except (VerificationError, InvalidHashError):
        return None
    return {"id": row["id"]}


def get_user(conn, user_id: int) -> dict | None:
    return conn.execute(
        "SELECT u.id, u.username, u.role, u.staff_person_id, u.is_active,"
        " COALESCE(p.full_name, u.username) AS display_name"
        " FROM app_user u LEFT JOIN person p ON p.id = u.staff_person_id WHERE u.id = %s",
        (user_id,)).fetchone()
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_people.py tests/test_base.py -v`
Expected: all pass. The session fixture rebuilds the DB, so the new migration applies automatically.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: people, staff roles and login accounts (F1, BR-01..03)"
```

---

### Task 3: Packages, subscriptions and invoices (F2, BR-04…BR-07)

**Files:**
- Create: `app/migrations/003_billing.sql` (package, subscription, invoice, period functions. Payments are added to this file in Task 4 before anything ships, since migrations are not yet released.)
- Create: `app/services/clock.py`, `app/services/packages.py`
- Modify: `tests/factories.py` (append)
- Test: `tests/test_packages.py`

**Interfaces:**
- Consumes: `person`, `member` tables, `reject_change()`, `app_today()`, `business_rules` (Tasks 1–2).
- Produces:
  - Tables `package(id, name, price numeric(12,0), cycle_months, is_active)`, `subscription(id, member_id, package_id, start_date, status, ended_on, created_at)`, `invoice(id, subscription_id, period_index, period_start, period_end, amount, due_date, created_at)`
  - SQL: `period_start_for(date, int, int) -> date`, `period_index_at(date, int, date) -> int`, `ensure_invoice(bigint, date) -> boolean`, `generate_invoices(date) -> int`, `has_active_subscription(bigint) -> boolean`, view `subscription_current` (subscription columns + `package_name, cycle_months, price, current_period_start, current_period_end`)
  - `clock.today(conn) -> date`
  - `packages.CYCLES = (1, 3, 12)`
  - `packages.create_package(conn, *, name, price, cycle_months) -> int`
  - `packages.update_package(conn, package_id, *, name, price, is_active: bool) -> None`
  - `packages.get_package(conn, package_id) -> dict | None`, `packages.list_packages(conn, active_only=False) -> list[dict]`
  - `packages.subscribe(conn, *, member_id, package_id, start_date: date) -> int` (creates invoice for period 0)
  - `packages.pause_subscription(conn, subscription_id)`, `resume_subscription(...)`, `end_subscription(...)`, all `-> None`
  - `packages.get_subscription(conn, subscription_id) -> dict | None`, `packages.list_subscriptions(conn, member_id) -> list[dict]` (rows from `subscription_current`)
  - Factories: `package(conn, price=500000, cycle_months=1, name=None) -> int`, `subscription(conn, *, start, price=500000, cycle_months=1, member=None) -> int`

- [ ] **Step 1: Write the failing tests**

`tests/test_packages.py`:
```python
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app.errors import BusinessError
from app.services import packages
from tests import factories as f


def test_package_rules(conn):
    with pytest.raises(BusinessError, match="Giá gói phải lớn hơn 0"):
        packages.create_package(conn, name="X", price=0, cycle_months=1)
    with pytest.raises(BusinessError, match="Chu kỳ thanh toán"):
        packages.create_package(conn, name="X", price=100, cycle_months=2)
    pid = packages.create_package(conn, name="Cơ bản", price=500000, cycle_months=1)
    with pytest.raises(psycopg.errors.RaiseException, match="chu kỳ"):
        with conn.transaction():
            conn.execute("UPDATE package SET cycle_months = 3 WHERE id = %s", (pid,))


def test_subscribing_creates_exactly_the_first_invoice(conn):
    sub = f.subscription(conn, start=date(2026, 11, 4), price=500000)
    rows = conn.execute(
        "SELECT period_index, period_start, period_end, due_date, amount FROM invoice WHERE subscription_id = %s",
        (sub,)).fetchall()
    assert rows == [{"period_index": 0, "period_start": date(2026, 11, 4), "period_end": date(2026, 12, 3),
                     "due_date": date(2026, 11, 11), "amount": Decimal("500000")}]


def test_month_end_start_gives_contiguous_periods(conn):
    starts = [conn.execute("SELECT period_start_for('2026-01-31', 1, %s::int) AS d", (k,)).fetchone()["d"]
              for k in range(4)]
    assert starts == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]

    def index(start, cycle, as_of):
        return conn.execute("SELECT period_index_at(%s::date, %s::int, %s::date) AS k",
                            (start, cycle, as_of)).fetchone()["k"]

    assert index("2026-01-31", 1, "2026-02-27") == 0
    assert index("2026-01-31", 1, "2026-02-28") == 1
    assert index("2026-01-31", 1, "2026-03-30") == 1
    assert index("2026-01-31", 1, "2026-03-31") == 2
    assert index("2026-01-31", 3, "2026-04-29") == 0
    assert index("2026-01-31", 3, "2026-04-30") == 1
    assert index("2026-01-31", 12, "2026-01-01") == 0   # before start -> first period


def test_one_active_subscription_per_member(conn):
    m = f.member(conn)
    pkg = f.package(conn)
    first = packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    with pytest.raises(BusinessError, match="đã có một gói đang hiệu lực"):
        packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    packages.end_subscription(conn, first)
    packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 2))


def test_pause_resume_end_transitions(conn):
    f.set_today(conn, date(2026, 11, 4))
    sub = f.subscription(conn, start=date(2026, 11, 1))
    packages.pause_subscription(conn, sub)
    assert packages.get_subscription(conn, sub)["status"] == "paused"
    with pytest.raises(BusinessError, match="Chỉ tạm dừng"):
        packages.pause_subscription(conn, sub)
    packages.resume_subscription(conn, sub)
    packages.end_subscription(conn, sub)
    ended = packages.get_subscription(conn, sub)
    assert (ended["status"], ended["ended_on"]) == ("ended", date(2026, 11, 4))
    with pytest.raises(BusinessError):
        packages.resume_subscription(conn, sub)
    with pytest.raises(psycopg.errors.RaiseException, match="không thể mở lại"):
        with conn.transaction():
            conn.execute("UPDATE subscription SET status = 'active', ended_on = NULL WHERE id = %s", (sub,))


def test_cannot_resume_while_another_package_is_active(conn):
    m = f.member(conn)
    old = f.subscription(conn, start=date(2026, 10, 1), member=m)
    packages.pause_subscription(conn, old)
    f.subscription(conn, start=date(2026, 11, 1), member=m)
    with pytest.raises(BusinessError, match="đã có một gói đang hiệu lực"):
        packages.resume_subscription(conn, old)


def test_inactive_package_cannot_be_sold(conn):
    pkg = f.package(conn)
    packages.update_package(conn, pkg, name="Cũ", price=500000, is_active=False)
    with pytest.raises(BusinessError, match="ngừng bán"):
        packages.subscribe(conn, member_id=f.member(conn), package_id=pkg, start_date=date(2026, 11, 1))


def test_invoice_amount_is_frozen_at_creation(conn):
    m = f.member(conn)
    pkg = f.package(conn, price=500000)
    sub = packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    packages.update_package(conn, pkg, name="Cơ bản", price=600000, is_active=True)
    assert conn.execute("SELECT amount FROM invoice WHERE subscription_id = %s", (sub,)).fetchone()["amount"] == 500000
    with pytest.raises(psycopg.errors.RaiseException, match="Không được sửa hóa đơn"):
        with conn.transaction():
            conn.execute("UPDATE invoice SET amount = 1 WHERE subscription_id = %s", (sub,))
    # a hand-written INSERT cannot choose its own amount or dates
    conn.execute("INSERT INTO invoice (subscription_id, period_index, period_start, period_end, amount, due_date)"
                 " VALUES (%s, 1, '2000-01-01', '2000-01-02', 1, '2000-01-03')", (sub,))
    row = conn.execute("SELECT period_start, amount, due_date FROM invoice WHERE subscription_id = %s"
                       " AND period_index = 1", (sub,)).fetchone()
    assert row == {"period_start": date(2026, 12, 1), "amount": Decimal("600000"), "due_date": date(2026, 12, 8)}
```

Append to `tests/factories.py`:
```python
from app.services import packages as _packages  # noqa: E402


def package(conn, price=500000, cycle_months: int = 1, name: str | None = None) -> int:
    return _packages.create_package(conn, name=name or f"Gói {unique()}", price=price, cycle_months=cycle_months)


def subscription(conn, *, start: date, price=500000, cycle_months: int = 1, member: int | None = None) -> int:
    member_id = member if member is not None else globals()["member"](conn)
    return _packages.subscribe(conn, member_id=member_id, package_id=package(conn, price, cycle_months),
                               start_date=start)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_packages.py -v`
Expected: ImportError `cannot import name 'packages'`.

- [ ] **Step 3: Write the migration**

`app/migrations/003_billing.sql`:
```sql
-- ===== Packages (F2, BR-04) =====
CREATE TABLE package (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text NOT NULL CONSTRAINT package_name_key UNIQUE,
    price        numeric(12, 0) NOT NULL CONSTRAINT package_price_positive CHECK (price > 0),
    cycle_months int NOT NULL CONSTRAINT package_cycle_valid CHECK (cycle_months IN (1, 3, 12)),
    is_active    boolean NOT NULL DEFAULT true
);

-- Changing the cycle would silently re-cut every existing subscription's billing periods.
CREATE FUNCTION package_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.cycle_months <> OLD.cycle_months THEN
        RAISE EXCEPTION 'Không được đổi chu kỳ của gói đã tạo; hãy tạo gói mới.';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER package_before_update BEFORE UPDATE ON package
    FOR EACH ROW EXECUTE FUNCTION package_before_update();

-- ===== Subscriptions (F2, BR-05) =====
CREATE TABLE subscription (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    member_id  bigint NOT NULL REFERENCES member (person_id),
    package_id bigint NOT NULL REFERENCES package (id),
    start_date date NOT NULL,
    status     text NOT NULL DEFAULT 'active'
               CONSTRAINT subscription_status_valid CHECK (status IN ('active', 'paused', 'ended')),
    ended_on   date,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT subscription_ended_has_date CHECK ((status = 'ended') = (ended_on IS NOT NULL))
);
CREATE UNIQUE INDEX subscription_one_active_per_member ON subscription (member_id) WHERE status = 'active';
CREATE INDEX subscription_member_idx ON subscription (member_id);

CREATE FUNCTION subscription_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT is_active FROM package WHERE id = NEW.package_id) IS FALSE THEN
        RAISE EXCEPTION 'Gói tập này đã ngừng bán.';
    END IF;
    IF NEW.status <> 'active' THEN
        RAISE EXCEPTION 'Đăng ký gói mới phải ở trạng thái đang hiệu lực.';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER subscription_before_insert BEFORE INSERT ON subscription
    FOR EACH ROW EXECUTE FUNCTION subscription_before_insert();

CREATE FUNCTION subscription_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.member_id <> OLD.member_id OR NEW.package_id <> OLD.package_id OR NEW.start_date <> OLD.start_date THEN
        RAISE EXCEPTION 'Không được đổi hội viên, gói hoặc ngày bắt đầu của đăng ký gói.';
    END IF;
    IF OLD.status = 'ended' AND NEW.status <> 'ended' THEN
        RAISE EXCEPTION 'Đăng ký gói đã kết thúc, không thể mở lại.';
    END IF;
    IF NEW.status = 'ended' AND NEW.ended_on IS NULL THEN
        NEW.ended_on := app_today();
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER subscription_before_update BEFORE UPDATE ON subscription
    FOR EACH ROW EXECUTE FUNCTION subscription_before_update();

-- ===== Billing periods =====
-- Period k starts k*cycle months after start_date (always computed from start_date, so 31/01 -> 28/02 -> 31/03).
CREATE FUNCTION period_start_for(p_start date, p_cycle int, p_index int) RETURNS date
LANGUAGE sql IMMUTABLE AS $$
    SELECT (p_start + make_interval(months => p_index * p_cycle))::date
$$;

-- Index of the period containing p_as_of (0 when p_as_of is on/before the start).
CREATE FUNCTION period_index_at(p_start date, p_cycle int, p_as_of date) RETURNS int
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    months int;
    k int;
BEGIN
    IF p_as_of <= p_start THEN
        RETURN 0;
    END IF;
    months := (extract(year FROM p_as_of)::int - extract(year FROM p_start)::int) * 12
            + (extract(month FROM p_as_of)::int - extract(month FROM p_start)::int);
    k := months / p_cycle;
    WHILE k > 0 AND period_start_for(p_start, p_cycle, k) > p_as_of LOOP
        k := k - 1;
    END LOOP;
    RETURN k;
END $$;

-- ===== Invoices (F3, BR-06, BR-07, BR-09) =====
CREATE TABLE invoice (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id bigint NOT NULL REFERENCES subscription (id),
    period_index    int NOT NULL CHECK (period_index >= 0),
    period_start    date NOT NULL,
    period_end      date NOT NULL,
    amount          numeric(12, 0) NOT NULL CONSTRAINT invoice_amount_positive CHECK (amount > 0),
    due_date        date NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT invoice_one_per_period UNIQUE (subscription_id, period_index),   -- BR-06
    CONSTRAINT invoice_due_rule CHECK (due_date = period_start + 7)              -- BR-09
);

-- Dates and amount are always derived, never trusted from the caller (BR-07: price at creation time).
CREATE FUNCTION invoice_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    s record;
BEGIN
    SELECT sub.start_date, pk.cycle_months, pk.price INTO s
      FROM subscription sub JOIN package pk ON pk.id = sub.package_id
     WHERE sub.id = NEW.subscription_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Không tìm thấy đăng ký gói #%.', NEW.subscription_id;
    END IF;
    NEW.period_start := period_start_for(s.start_date, s.cycle_months, NEW.period_index);
    NEW.period_end   := period_start_for(s.start_date, s.cycle_months, NEW.period_index + 1) - 1;
    NEW.due_date     := NEW.period_start + 7;
    NEW.amount       := s.price;
    RETURN NEW;
END $$;
CREATE TRIGGER invoice_before_insert BEFORE INSERT ON invoice
    FOR EACH ROW EXECUTE FUNCTION invoice_before_insert();
CREATE TRIGGER invoice_no_update BEFORE UPDATE ON invoice
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không được sửa hóa đơn đã lập.');
CREATE TRIGGER invoice_no_delete BEFORE DELETE ON invoice
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không được xóa hóa đơn; hóa đơn được lưu vĩnh viễn.');

-- Create the invoice for the period containing p_as_of if missing. Returns true when one was created.
CREATE FUNCTION ensure_invoice(p_subscription_id bigint, p_as_of date) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    s record;
    inserted int;
BEGIN
    SELECT sub.start_date, pk.cycle_months INTO s
      FROM subscription sub JOIN package pk ON pk.id = sub.package_id
     WHERE sub.id = p_subscription_id;
    INSERT INTO invoice (subscription_id, period_index)
    VALUES (p_subscription_id, period_index_at(s.start_date, s.cycle_months, p_as_of))
    ON CONFLICT ON CONSTRAINT invoice_one_per_period DO NOTHING;
    GET DIAGNOSTICS inserted = ROW_COUNT;
    RETURN inserted = 1;
END $$;

-- FR-07: one call bills every active subscription for the period containing p_as_of. Re-runs are no-ops.
CREATE FUNCTION generate_invoices(p_as_of date) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    r record;
    created int := 0;
BEGIN
    FOR r IN SELECT id FROM subscription WHERE status = 'active' AND start_date <= p_as_of ORDER BY id LOOP
        IF ensure_invoice(r.id, p_as_of) THEN
            created := created + 1;
        END IF;
    END LOOP;
    RETURN created;
END $$;

-- FR-05: selling a package immediately bills its first period.
CREATE FUNCTION subscription_after_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM ensure_invoice(NEW.id, NEW.start_date);
    RETURN NULL;
END $$;
CREATE TRIGGER subscription_after_insert AFTER INSERT ON subscription
    FOR EACH ROW EXECUTE FUNCTION subscription_after_insert();

CREATE FUNCTION has_active_subscription(p_member bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM subscription
                    WHERE member_id = p_member AND status = 'active' AND start_date <= app_today())
$$;

CREATE VIEW subscription_current AS
SELECT sub.id, sub.member_id, sub.package_id, sub.start_date, sub.status, sub.ended_on, sub.created_at,
       pk.name AS package_name, pk.cycle_months, pk.price,
       period_start_for(sub.start_date, pk.cycle_months,
                        period_index_at(sub.start_date, pk.cycle_months, app_today())) AS current_period_start,
       period_start_for(sub.start_date, pk.cycle_months,
                        period_index_at(sub.start_date, pk.cycle_months, app_today()) + 1) - 1 AS current_period_end
FROM subscription sub
JOIN package pk ON pk.id = sub.package_id;
```

- [ ] **Step 4: Write the services**

`app/services/clock.py`:
```python
from datetime import date


def today(conn) -> date:
    """Business 'today' (VN time, or the app.today override used by tests and the seed)."""
    return conn.execute("SELECT app_today() AS d").fetchone()["d"]
```

`app/services/packages.py`:
```python
from datetime import date
from decimal import Decimal

from app.errors import BusinessError, business_rules

CYCLES = (1, 3, 12)


def _clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise BusinessError("Tên gói không được để trống.")
    return name


def create_package(conn, *, name: str, price, cycle_months: int) -> int:
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO package (name, price, cycle_months) VALUES (%s, %s, %s) RETURNING id",
            (_clean_name(name), Decimal(price), cycle_months)).fetchone()["id"]


def update_package(conn, package_id: int, *, name: str, price, is_active: bool) -> None:
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE package SET name = %s, price = %s, is_active = %s WHERE id = %s",
                           (_clean_name(name), Decimal(price), is_active, package_id))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy gói tập.")


def get_package(conn, package_id: int) -> dict | None:
    return conn.execute("SELECT * FROM package WHERE id = %s", (package_id,)).fetchone()


def list_packages(conn, active_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM package" + (" WHERE is_active" if active_only else "") + " ORDER BY name"
    return conn.execute(sql).fetchall()


def subscribe(conn, *, member_id: int, package_id: int, start_date: date) -> int:
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO subscription (member_id, package_id, start_date) VALUES (%s, %s, %s) RETURNING id",
            (member_id, package_id, start_date)).fetchone()["id"]


def _transition(conn, subscription_id: int, *, allowed_from: tuple[str, ...], to: str, error: str) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM subscription WHERE id = %s FOR UPDATE", (subscription_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy đăng ký gói.")
        if row["status"] not in allowed_from:
            raise BusinessError(error)
        conn.execute("UPDATE subscription SET status = %s WHERE id = %s", (to, subscription_id))


def pause_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("active",), to="paused",
                error="Chỉ tạm dừng được gói đang hiệu lực.")


def resume_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("paused",), to="active",
                error="Chỉ tiếp tục được gói đang tạm dừng.")


def end_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("active", "paused"), to="ended",
                error="Gói này đã kết thúc.")


def get_subscription(conn, subscription_id: int) -> dict | None:
    return conn.execute("SELECT * FROM subscription_current WHERE id = %s", (subscription_id,)).fetchone()


def list_subscriptions(conn, member_id: int) -> list[dict]:
    return conn.execute("SELECT * FROM subscription_current WHERE member_id = %s ORDER BY created_at DESC, id DESC",
                        (member_id,)).fetchall()
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_packages.py -v`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: packages, subscriptions and frozen-price invoices (F2, BR-04..07)"
```

---

### Task 4: Payments, invoice status, billing run, debtors (F3, BR-06, BR-08, BR-09)

**Files:**
- Modify: `app/migrations/003_billing.sql` (append the payment section below)
- Create: `app/services/billing.py`
- Modify: `tests/conftest.py` (add `committed_url`), `tests/factories.py` (append)
- Test: `tests/test_billing.py`

**Interfaces:**
- Consumes: `invoice`, `generate_invoices`, `fmt_vnd`, `reject_change` (Tasks 1, 3); `packages.*`; factories `subscription`, `member`, `package`.
- Produces:
  - Table `payment(id, invoice_id, amount, method, paid_at, recorded_by, note)`; view `invoice_status` (invoice columns + `member_id, package_id, package_name, paid_amount, remaining, status ∈ {unpaid, partial, paid, overdue}`); view `debtor(member_id, full_name, phone, amount_owed, days_overdue, overdue_invoices)`
  - `billing.PAYMENT_METHODS = ("cash", "transfer", "card")`
  - `billing.run_billing(conn, as_of: date | None = None) -> int`
  - `billing.record_payment(conn, *, invoice_id, amount, method, recorded_by=None, paid_at=None, note=None) -> int`
  - `billing.get_invoice(conn, invoice_id) -> dict | None` (invoice_status row + `full_name`)
  - `billing.list_payments(conn, invoice_id) -> list[dict]` (+ `recorded_by_name`)
  - `billing.list_invoices(conn, *, member_id=None, status=None) -> list[dict]`
  - `billing.list_debtors(conn) -> list[dict]`, `billing.count_invoices(conn) -> int`
  - Fixture `committed_url`. Factories `first_invoice(conn, subscription_id) -> int`, `pay_in_full(conn, invoice_id) -> None`, `make_eligible(conn, member_id, today) -> int` (subscribes from `today` and pays, returns subscription id), `eligible_member(conn, today, name="Hội viên Đủ ĐK") -> int`

- [ ] **Step 1: Write the failing tests**

Add to `tests/conftest.py`:
```python
@pytest.fixture
def committed_url(database_url):
    """For tests that need several connections to see committed data. Wipes all business data afterwards."""
    yield database_url
    with db.connect(database_url) as connection:
        connection.execute("TRUNCATE person, package, room RESTART IDENTITY CASCADE")
        connection.commit()
```
(`room` arrives in Task 5. Until then, use `TRUNCATE person, package RESTART IDENTITY CASCADE`, and add `room` in Task 5 Step 3.)

Append to `tests/factories.py`:
```python
from app.services import billing as _billing  # noqa: E402


def first_invoice(conn, subscription_id: int) -> int:
    return conn.execute("SELECT id FROM invoice WHERE subscription_id = %s ORDER BY period_index LIMIT 1",
                        (subscription_id,)).fetchone()["id"]


def pay_in_full(conn, invoice_id: int) -> None:
    remaining = _billing.get_invoice(conn, invoice_id)["remaining"]
    _billing.record_payment(conn, invoice_id=invoice_id, amount=remaining, method="cash")


def make_eligible(conn, member_id: int, today: date) -> int:
    sub = _packages.subscribe(conn, member_id=member_id, package_id=package(conn), start_date=today)
    pay_in_full(conn, first_invoice(conn, sub))
    return sub


def eligible_member(conn, today: date, name: str = "Hội viên Đủ ĐK") -> int:
    member_id = member(conn, name)
    make_eligible(conn, member_id, today)
    return member_id
```

`tests/test_billing.py`:
```python
import threading
import time
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app import db
from app.errors import BusinessError
from app.services import billing, packages
from tests import factories as f


def status(conn, invoice_id):
    return billing.get_invoice(conn, invoice_id)["status"]


def test_status_progression_and_payment_cap(conn):
    f.set_today(conn, date(2026, 11, 4))
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4), price=500000))
    assert status(conn, inv) == "unpaid"
    billing.record_payment(conn, invoice_id=inv, amount=200000, method="cash")
    assert status(conn, inv) == "partial"
    with pytest.raises(BusinessError, match="vượt quá số còn nợ 300.000 ₫"):
        billing.record_payment(conn, invoice_id=inv, amount=300001, method="cash")
    billing.record_payment(conn, invoice_id=inv, amount=300000, method="transfer")
    invoice = billing.get_invoice(conn, inv)
    assert (invoice["status"], invoice["paid_amount"], invoice["remaining"]) == ("paid", Decimal("500000"), 0)
    with pytest.raises(BusinessError, match="đã được thanh toán đủ"):
        billing.record_payment(conn, invoice_id=inv, amount=1, method="cash")
    assert [p["amount"] for p in billing.list_payments(conn, inv)] == [Decimal("200000"), Decimal("300000")]


def test_payment_input_validation(conn):
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4)))
    with pytest.raises(BusinessError, match="Hình thức thanh toán"):
        billing.record_payment(conn, invoice_id=inv, amount=1000, method="bitcoin")
    with pytest.raises(BusinessError, match="phải lớn hơn 0"):
        billing.record_payment(conn, invoice_id=inv, amount=0, method="cash")


def test_overdue_after_due_date_and_debtor_list(conn):
    f.set_today(conn, date(2026, 11, 4))
    m = f.member(conn, "Hoàng Thị Bình")
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4), member=m))
    f.set_today(conn, date(2026, 11, 11))            # due date itself: not overdue yet
    assert status(conn, inv) == "unpaid" and billing.list_debtors(conn) == []
    f.set_today(conn, date(2026, 11, 12))
    assert status(conn, inv) == "overdue"
    billing.record_payment(conn, invoice_id=inv, amount=100000, method="cash")
    assert status(conn, inv) == "overdue"            # partial payment does not clear the debt
    [debtor] = billing.list_debtors(conn)
    assert (debtor["member_id"], debtor["full_name"], debtor["amount_owed"], debtor["days_overdue"]) == (
        m, "Hoàng Thị Bình", Decimal("400000"), 1)
    billing.record_payment(conn, invoice_id=inv, amount=400000, method="card")
    assert status(conn, inv) == "paid" and billing.list_debtors(conn) == []


def test_billing_run_is_idempotent_and_skips_paused_periods(conn):
    f.set_today(conn, date(2026, 11, 4))
    f.subscription(conn, start=date(2026, 10, 1))
    b = f.subscription(conn, start=date(2026, 10, 1))
    assert billing.run_billing(conn, date(2026, 11, 4)) == 2
    assert billing.run_billing(conn, date(2026, 11, 4)) == 0
    total = billing.count_invoices(conn)
    assert billing.run_billing(conn, date(2026, 11, 20)) == 0 and billing.count_invoices(conn) == total
    packages.pause_subscription(conn, b)
    assert billing.run_billing(conn, date(2026, 12, 5)) == 1      # only a
    packages.resume_subscription(conn, b)
    assert billing.run_billing(conn, date(2027, 1, 5)) == 2
    periods = [r["period_index"] for r in conn.execute(
        "SELECT period_index FROM invoice WHERE subscription_id = %s ORDER BY period_index", (b,))]
    assert periods == [0, 1, 3]                                   # December (2) skipped while paused
    assert billing.run_billing(conn) == 0                         # default as_of = app_today() (04/11): nothing new


def test_invoices_and_payments_are_permanent(conn):
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4)))
    pay = billing.record_payment(conn, invoice_id=inv, amount=1000, method="cash")
    for sql, args in [("DELETE FROM invoice WHERE id = %s", (inv,)),
                      ("DELETE FROM payment WHERE id = %s", (pay,)),
                      ("UPDATE payment SET amount = 5 WHERE id = %s", (pay,))]:
        with pytest.raises(psycopg.errors.RaiseException):
            with conn.transaction():
                conn.execute(sql, args)


def test_concurrent_payments_cannot_exceed_the_invoice(committed_url):
    with db.connect(committed_url) as setup:
        f.set_today(setup, date(2026, 11, 4))
        inv = f.first_invoice(setup, f.subscription(setup, start=date(2026, 11, 4), price=500000))
        setup.commit()
    insert = "INSERT INTO payment (invoice_id, amount, method) VALUES (%s, 300000, 'cash')"
    first, second = db.connect(committed_url), db.connect(committed_url)
    try:
        first.execute(insert, (inv,))                 # holds the invoice row lock, not committed
        outcome = {}

        def pay_second():
            try:
                second.execute(insert, (inv,))
                second.commit()
                outcome["result"] = "committed"
            except psycopg.Error as exc:
                second.rollback()
                outcome["result"] = exc

        worker = threading.Thread(target=pay_second)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive(), "second payment must wait for the first transaction"
        first.commit()
        worker.join(timeout=10)
        assert isinstance(outcome["result"], psycopg.errors.RaiseException)
        assert "vượt quá" in str(outcome["result"])
    finally:
        first.close()
        second.close()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_billing.py -v`
Expected: ImportError `cannot import name 'billing'`.

- [ ] **Step 3: Append the payment section to `003_billing.sql`**

```sql
-- ===== Payments (F3, BR-08) =====
CREATE TABLE payment (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id  bigint NOT NULL REFERENCES invoice (id),
    amount      numeric(12, 0) NOT NULL CONSTRAINT payment_amount_positive CHECK (amount > 0),
    method      text NOT NULL CONSTRAINT payment_method_valid CHECK (method IN ('cash', 'transfer', 'card')),
    paid_at     timestamptz NOT NULL DEFAULT now(),
    recorded_by bigint REFERENCES app_user (id),
    note        text
);
CREATE INDEX payment_invoice_idx ON payment (invoice_id);

-- Locks the invoice row so concurrent payments are checked one after another.
CREATE FUNCTION payment_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    inv_amount numeric;
    paid numeric;
BEGIN
    SELECT amount INTO inv_amount FROM invoice WHERE id = NEW.invoice_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Không tìm thấy hóa đơn #%.', NEW.invoice_id;
    END IF;
    SELECT COALESCE(sum(amount), 0) INTO paid FROM payment WHERE invoice_id = NEW.invoice_id;
    IF paid >= inv_amount THEN
        RAISE EXCEPTION 'Hóa đơn #% đã được thanh toán đủ.', NEW.invoice_id;
    END IF;
    IF paid + NEW.amount > inv_amount THEN
        RAISE EXCEPTION 'Số tiền % vượt quá số còn nợ % của hóa đơn #%.',
            fmt_vnd(NEW.amount), fmt_vnd(inv_amount - paid), NEW.invoice_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER payment_before_insert BEFORE INSERT ON payment
    FOR EACH ROW EXECUTE FUNCTION payment_before_insert();
CREATE TRIGGER payment_no_update BEFORE UPDATE ON payment
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không được sửa khoản thanh toán đã ghi.');
CREATE TRIGGER payment_no_delete BEFORE DELETE ON payment
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không được xóa khoản thanh toán.');

-- FR-09: status is derived, so it is never stale.
CREATE VIEW invoice_status AS
SELECT i.id, i.subscription_id, i.period_index, i.period_start, i.period_end, i.amount, i.due_date, i.created_at,
       sub.member_id, sub.package_id, pk.name AS package_name,
       p.paid AS paid_amount,
       i.amount - p.paid AS remaining,
       CASE WHEN p.paid >= i.amount THEN 'paid'
            WHEN app_today() > i.due_date THEN 'overdue'
            WHEN p.paid > 0 THEN 'partial'
            ELSE 'unpaid' END AS status
FROM invoice i
JOIN subscription sub ON sub.id = i.subscription_id
JOIN package pk ON pk.id = sub.package_id
CROSS JOIN LATERAL (SELECT COALESCE(sum(amount), 0) AS paid FROM payment WHERE invoice_id = i.id) p;

-- FR-10 / BR-09
CREATE VIEW debtor AS
SELECT s.member_id, pe.full_name, pe.phone,
       sum(s.remaining) AS amount_owed,
       app_today() - min(s.due_date) AS days_overdue,
       count(*)::int AS overdue_invoices
FROM invoice_status s
JOIN person pe ON pe.id = s.member_id
WHERE s.status = 'overdue'
GROUP BY s.member_id, pe.full_name, pe.phone;
```

Update the `committed_url` fixture's TRUNCATE to `TRUNCATE person, package RESTART IDENTITY CASCADE` for now.

- [ ] **Step 4: Write the service**

`app/services/billing.py`:
```python
from datetime import date, datetime
from decimal import Decimal

from app.errors import BusinessError, business_rules

PAYMENT_METHODS = ("cash", "transfer", "card")
INVOICE_STATUSES = ("unpaid", "partial", "paid", "overdue")

_INVOICE_SELECT = ("SELECT s.*, pe.full_name FROM invoice_status s JOIN person pe ON pe.id = s.member_id")


def run_billing(conn, as_of: date | None = None) -> int:
    with business_rules(), conn.transaction():
        return conn.execute("SELECT generate_invoices(COALESCE(%s::date, app_today())) AS n", (as_of,)).fetchone()["n"]


def record_payment(conn, *, invoice_id: int, amount, method: str, recorded_by: int | None = None,
                   paid_at: datetime | None = None, note: str | None = None) -> int:
    if method not in PAYMENT_METHODS:
        raise BusinessError("Hình thức thanh toán phải là tiền mặt, chuyển khoản hoặc thẻ.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO payment (invoice_id, amount, method, recorded_by, paid_at, note)"
            " VALUES (%s, %s, %s, %s, COALESCE(%s, now()), %s) RETURNING id",
            (invoice_id, Decimal(amount), method, recorded_by, paid_at, (note or "").strip() or None),
        ).fetchone()["id"]


def get_invoice(conn, invoice_id: int) -> dict | None:
    return conn.execute(_INVOICE_SELECT + " WHERE s.id = %s", (invoice_id,)).fetchone()


def list_payments(conn, invoice_id: int) -> list[dict]:
    return conn.execute(
        "SELECT p.*, u.username AS recorded_by_name FROM payment p"
        " LEFT JOIN app_user u ON u.id = p.recorded_by WHERE p.invoice_id = %s ORDER BY p.paid_at, p.id",
        (invoice_id,)).fetchall()


def list_invoices(conn, *, member_id: int | None = None, status: str | None = None) -> list[dict]:
    sql, params = _INVOICE_SELECT + " WHERE TRUE", []
    if member_id is not None:
        sql += " AND s.member_id = %s"
        params.append(member_id)
    if status in INVOICE_STATUSES:
        sql += " AND s.status = %s"
        params.append(status)
    return conn.execute(sql + " ORDER BY s.due_date DESC, s.id DESC LIMIT 500", params).fetchall()


def list_debtors(conn) -> list[dict]:
    return conn.execute("SELECT * FROM debtor ORDER BY days_overdue DESC, amount_owed DESC").fetchall()


def count_invoices(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM invoice").fetchone()["n"]
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_billing.py tests/test_packages.py -v`
Expected: all pass, including the concurrency test.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: payments, derived invoice status, idempotent billing run, debtors (F3)"
```

---

### Task 5: Rooms, class sessions and maintenance (F4, F7, BR-10, BR-11, BR-13, BR-15…BR-17)

**Files:**
- Create: `app/migrations/004_scheduling.sql` (complete file below, including enrollment, which Task 6 exercises)
- Create: `app/services/scheduling.py` (rooms + classes + listings here; enrollment functions added in Task 6), `app/services/maintenance.py`
- Modify: `tests/conftest.py` (TRUNCATE adds `room`), `tests/factories.py` (append)
- Test: `tests/test_scheduling.py`, `tests/test_maintenance.py`

**Interfaces:**
- Consumes: `person_name`, `fmt_slot`, `fmt_span`, `fmt_vnd`, `reject_change`, `has_active_subscription`, `debtor` (Tasks 1–4).
- Produces:
  - Tables `room(id, name, capacity)`, `maintenance_ticket(id, room_id, technician_id, starts_at, ends_at, period, description, status ∈ {in_progress, done}, created_at, completed_at)`, `training_session(id, kind ∈ {class, pt}, class_name, trainer_id, room_id, starts_at, ends_at, period, max_capacity, pt_member_id, status ∈ {scheduled, cancelled}, cancelled_at, created_at)`, `enrollment(id, session_id, member_id, period, status ∈ {active, cancelled}, created_at, cancelled_at)`; view `session_view` (session columns + `trainer_name, room_name, pt_member_name, title, enrolled_count, seats_left`); SQL `describe_session(bigint) -> text`
  - `scheduling.create_room(conn, *, name, capacity) -> int`, `update_room(conn, room_id, *, name, capacity) -> None`, `get_room(conn, room_id) -> dict | None`, `list_rooms(conn) -> list[dict]`
  - `scheduling.create_class(conn, *, class_name, trainer_id, room_id, starts_at: datetime, ends_at: datetime, max_capacity: int) -> int`
  - `scheduling.cancel_session(conn, session_id) -> None`
  - `scheduling.get_session(conn, session_id) -> dict | None` (session_view row)
  - `scheduling.list_sessions(conn, *, start: datetime, end: datetime, trainer_id=None, room_id=None, include_cancelled=False) -> list[dict]`
  - `maintenance.create_ticket(conn, *, room_id, technician_id, starts_at, ends_at, description) -> int`, `complete_ticket(conn, ticket_id) -> None`, `get_ticket(conn, ticket_id) -> dict | None`, `list_tickets(conn, *, room_id=None, status=None) -> list[dict]` (+ `room_name, technician_name`)
  - Factories `room(conn, name=None, capacity=20) -> int`, `klass(conn, trainer, room, day, start, end, name="Yoga tối", capacity=10) -> int` (end ≤ start means next day)

- [ ] **Step 1: Write the failing tests**

Append to `tests/factories.py`:
```python
from datetime import timedelta  # noqa: E402

from app.services import scheduling as _scheduling  # noqa: E402


def room(conn, name: str | None = None, capacity: int = 20) -> int:
    return _scheduling.create_room(conn, name=name or f"Phòng {unique()}", capacity=capacity)


def slot(day: date, start: str, end: str) -> tuple[datetime, datetime]:
    starts, ends = at(day, start), at(day, end)
    if ends <= starts:
        ends += timedelta(days=1)
    return starts, ends


def klass(conn, trainer: int, room: int, day: date, start: str, end: str,
          name: str = "Yoga tối", capacity: int = 10) -> int:
    starts, ends = slot(day, start, end)
    return _scheduling.create_class(conn, class_name=name, trainer_id=trainer, room_id=room,
                                    starts_at=starts, ends_at=ends, max_capacity=capacity)
```

`tests/test_scheduling.py`:
```python
from datetime import date, timedelta

import psycopg
import pytest

from app.errors import BusinessError
from app.services import scheduling
from tests import factories as f

DAY = date(2026, 11, 3)


def test_back_to_back_sessions_are_allowed(conn):
    t, r = f.trainer(conn), f.room(conn)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    f.klass(conn, t, r, DAY, "19:00", "20:00")


def test_trainer_double_booking_is_rejected_with_details(conn):
    t = f.trainer(conn, "Nguyễn Văn Minh")
    f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00", name="Yoga tối")
    with pytest.raises(BusinessError) as err:
        f.klass(conn, t, f.room(conn), DAY, "18:30", "19:30", name="Pilates")
    assert str(err.value) == "HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)."


def test_room_double_booking_is_rejected_with_details(conn):
    r = f.room(conn, "Phòng Yoga")
    f.klass(conn, f.trainer(conn), r, DAY, "18:00", "19:00", name="Yoga tối")
    with pytest.raises(BusinessError) as err:
        f.klass(conn, f.trainer(conn, "Trần Thị Lan"), r, DAY, "17:30", "18:30", name="Kickboxing")
    assert str(err.value) == "Phòng Yoga đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)."


def test_cancelled_session_frees_the_slot(conn):
    t, r = f.trainer(conn), f.room(conn)
    old = f.klass(conn, t, r, DAY, "18:00", "19:00")
    scheduling.cancel_session(conn, old)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    assert scheduling.get_session(conn, old)["status"] == "cancelled"
    with pytest.raises(BusinessError, match="đã được hủy"):
        scheduling.cancel_session(conn, old)


@pytest.mark.parametrize("end,ok", [("18:29", False), ("18:30", True), ("20:00", True), ("20:01", False)])
def test_duration_must_be_30_to_120_minutes(conn, end, ok):
    t, r = f.trainer(conn), f.room(conn)
    if ok:
        f.klass(conn, t, r, DAY, "18:00", end)
    else:
        with pytest.raises(BusinessError, match="30 đến 120 phút"):
            f.klass(conn, t, r, DAY, "18:00", end)


def test_class_size_cannot_exceed_room_capacity(conn):
    r = f.room(conn, "Phòng Nhỏ", capacity=20)
    with pytest.raises(BusinessError, match=r"^Sĩ số tối đa 25 vượt sức chứa của Phòng Nhỏ \(20 người\)\.$"):
        f.klass(conn, f.trainer(conn), r, DAY, "18:00", "19:00", capacity=25)


def test_only_trainers_can_teach(conn):
    with pytest.raises(BusinessError, match="không phải huấn luyện viên"):
        f.klass(conn, f.staff(conn, "receptionist"), f.room(conn), DAY, "18:00", "19:00")


def test_scheduled_sessions_are_immutable_and_cancel_is_final(conn):
    sid = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "18:00", "19:00")
    with pytest.raises(psycopg.errors.RaiseException, match="hãy hủy và tạo buổi mới"):
        with conn.transaction():
            conn.execute("UPDATE training_session SET starts_at = starts_at + interval '1 hour' WHERE id = %s", (sid,))
    scheduling.cancel_session(conn, sid)
    with pytest.raises(psycopg.errors.RaiseException, match="không thể khôi phục"):
        with conn.transaction():
            conn.execute("UPDATE training_session SET status = 'scheduled' WHERE id = %s", (sid,))
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            conn.execute("DELETE FROM training_session WHERE id = %s", (sid,))


def test_rules_hold_for_hand_written_sql(conn):
    t, r = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    with pytest.raises(psycopg.errors.RaiseException, match="HLV Nguyễn Văn Minh đã có lịch"):
        with conn.transaction():
            conn.execute(
                "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
                " VALUES ('class', 'Lậu', %s, %s, %s, %s, 5)", (t, f.room(conn), f.at(DAY, "18:15"), f.at(DAY, "18:45")))


def test_exclusion_constraint_backstops_the_trigger(conn):
    t = f.trainer(conn)
    f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00")
    conn.execute("ALTER TABLE training_session DISABLE TRIGGER session_before_insert")   # rolled back after test
    with pytest.raises(BusinessError, match="vừa được xếp trùng giờ"):
        f.klass(conn, t, f.room(conn), DAY, "18:30", "19:30")


def test_times_are_vietnam_local_regardless_of_connection_timezone(conn):
    t = f.trainer(conn, "Nguyễn Văn Minh")
    sid = f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00")
    conn.execute("SET LOCAL timezone = 'UTC'")
    assert scheduling.get_session(conn, sid)["starts_at"].astimezone(f.VN).strftime("%H:%M") == "18:00"
    with pytest.raises(BusinessError, match="18:00–19:00 ngày 03/11/2026"):
        f.klass(conn, t, f.room(conn), DAY, "18:15", "18:45")


def test_sessions_crossing_midnight_still_conflict(conn):
    t = f.trainer(conn)
    f.klass(conn, t, f.room(conn), DAY, "23:30", "00:30")
    with pytest.raises(BusinessError, match="23:30–00:30 ngày 03/11/2026"):
        f.klass(conn, t, f.room(conn), DAY + timedelta(days=1), "00:00", "01:00")


def test_list_sessions_filters_by_week_trainer_and_room(conn):
    t1, t2, r = f.trainer(conn), f.trainer(conn), f.room(conn)
    a = f.klass(conn, t1, r, DAY, "07:00", "08:00", name="A")
    b = f.klass(conn, t2, r, DAY, "09:00", "10:00", name="B")
    f.klass(conn, t1, r, DAY + timedelta(days=7), "07:00", "08:00", name="Tuần sau")
    week = dict(start=f.at(date(2026, 11, 2), "00:00"), end=f.at(date(2026, 11, 9), "00:00"))
    assert [s["id"] for s in scheduling.list_sessions(conn, **week)] == [a, b]
    assert [s["id"] for s in scheduling.list_sessions(conn, **week, trainer_id=t2)] == [b]
    assert [s["title"] for s in scheduling.list_sessions(conn, **week, room_id=r)] == ["A", "B"]
```

`tests/test_maintenance.py`:
```python
from datetime import date

import psycopg
import pytest

from app.errors import BusinessError
from app.services import maintenance
from tests import factories as f

DAY = date(2026, 11, 3)


def ticket(conn, room, start="08:00", end="12:00", tech=None, text="Sửa điều hòa"):
    return maintenance.create_ticket(conn, room_id=room, technician_id=tech or f.technician(conn),
                                     starts_at=f.at(DAY, start), ends_at=f.at(DAY, end), description=text)


def test_open_ticket_blocks_the_room_until_completed(conn):
    r, t = f.room(conn, "Phòng Yoga"), f.trainer(conn)
    tid = ticket(conn, r)
    with pytest.raises(BusinessError) as err:
        f.klass(conn, t, r, DAY, "09:00", "10:00")
    assert str(err.value) == f"Phòng Yoga đang bảo trì từ 08:00 03/11/2026 đến 12:00 03/11/2026 (phiếu #{tid})."
    f.klass(conn, t, r, DAY, "12:00", "13:00")       # right after the window is fine
    maintenance.complete_ticket(conn, tid)
    f.klass(conn, t, r, DAY, "09:00", "10:00")


def test_ticket_cannot_cover_already_scheduled_sessions(conn):
    r = f.room(conn, "Phòng Yoga")
    f.klass(conn, f.trainer(conn), r, DAY, "10:00", "11:00", name="Yoga sáng")
    with pytest.raises(BusinessError) as err:
        ticket(conn, r)
    assert "Yoga sáng 10:00–11:00 ngày 03/11/2026" in str(err.value)
    assert "Hãy hủy các buổi này trước" in str(err.value)


def test_only_technicians_and_valid_windows(conn):
    r = f.room(conn)
    with pytest.raises(BusinessError, match="không phải kỹ thuật viên"):
        ticket(conn, r, tech=f.trainer(conn))
    with pytest.raises(BusinessError, match="kết thúc"):
        ticket(conn, r, start="12:00", end="08:00")


def test_ticket_history_is_permanent(conn):
    r = f.room(conn)
    first = ticket(conn, r, "08:00", "09:00", text="Thay gương")
    maintenance.complete_ticket(conn, first)
    second = ticket(conn, r, "10:00", "11:00", text="Lau sàn")
    with pytest.raises(BusinessError, match="đã hoàn thành"):
        maintenance.complete_ticket(conn, first)
    for sql in ("DELETE FROM maintenance_ticket WHERE id = %s",
                "UPDATE maintenance_ticket SET description = 'khác' WHERE id = %s"):
        with pytest.raises(psycopg.errors.RaiseException):
            with conn.transaction():
                conn.execute(sql, (first,))
    history = maintenance.list_tickets(conn, room_id=r)
    assert [(t["id"], t["status"]) for t in history] == [(second, "in_progress"), (first, "done")]
    assert maintenance.get_ticket(conn, first)["completed_at"] is not None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_scheduling.py tests/test_maintenance.py -v`
Expected: ImportError for `scheduling` / `maintenance`.

- [ ] **Step 3: Write `004_scheduling.sql`**

```sql
-- ===== Rooms =====
CREATE TABLE room (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name     text NOT NULL CONSTRAINT room_name_key UNIQUE,      -- e.g. 'Phòng Yoga' (messages print it as-is)
    capacity int NOT NULL CONSTRAINT room_capacity_positive CHECK (capacity > 0)
);

-- ===== Maintenance (F7) =====
CREATE TABLE maintenance_ticket (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id       bigint NOT NULL REFERENCES room (id),
    technician_id bigint NOT NULL REFERENCES staff (person_id),
    starts_at     timestamptz NOT NULL,
    ends_at       timestamptz NOT NULL,
    period        tstzrange GENERATED ALWAYS AS (tstzrange(starts_at, ends_at, '[)')) STORED,
    description   text NOT NULL CHECK (btrim(description) <> ''),
    status        text NOT NULL DEFAULT 'in_progress'
                  CONSTRAINT maintenance_status_valid CHECK (status IN ('in_progress', 'done')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    completed_at  timestamptz,
    CONSTRAINT maintenance_period_valid CHECK (ends_at > starts_at)
);
CREATE INDEX maintenance_ticket_room_idx ON maintenance_ticket (room_id, starts_at);

-- ===== Sessions (F4, F5) =====
CREATE TABLE training_session (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL CONSTRAINT session_kind_valid CHECK (kind IN ('class', 'pt')),
    class_name   text,
    trainer_id   bigint NOT NULL REFERENCES staff (person_id),
    room_id      bigint NOT NULL REFERENCES room (id),
    starts_at    timestamptz NOT NULL,
    ends_at      timestamptz NOT NULL,
    period       tstzrange GENERATED ALWAYS AS (tstzrange(starts_at, ends_at, '[)')) STORED,
    max_capacity int NOT NULL CONSTRAINT session_capacity_positive CHECK (max_capacity > 0),
    pt_member_id bigint REFERENCES member (person_id),
    status       text NOT NULL DEFAULT 'scheduled'
                 CONSTRAINT session_status_valid CHECK (status IN ('scheduled', 'cancelled')),
    cancelled_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT session_duration_valid                                              -- BR-16
        CHECK (ends_at - starts_at BETWEEN interval '30 minutes' AND interval '120 minutes'),
    CONSTRAINT session_kind_fields CHECK (
        (kind = 'class' AND class_name IS NOT NULL AND btrim(class_name) <> '' AND pt_member_id IS NULL)
        OR (kind = 'pt' AND pt_member_id IS NOT NULL AND max_capacity = 1 AND class_name IS NULL)),
    -- BR-10, BR-11, BR-17: backstops for the friendlier trigger checks (also catch races)
    CONSTRAINT session_trainer_no_overlap
        EXCLUDE USING gist (trainer_id WITH =, period WITH &&) WHERE (status = 'scheduled'),
    CONSTRAINT session_room_no_overlap
        EXCLUDE USING gist (room_id WITH =, period WITH &&) WHERE (status = 'scheduled')
);
CREATE INDEX training_session_starts_at_idx ON training_session (starts_at);

-- ===== Enrollment (F5, F6) — PT bookings get one enrollment row automatically =====
CREATE TABLE enrollment (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id   bigint NOT NULL REFERENCES training_session (id),
    member_id    bigint NOT NULL REFERENCES member (person_id),
    period       tstzrange NOT NULL,                     -- copied from the session by trigger
    status       text NOT NULL DEFAULT 'active'
                 CONSTRAINT enrollment_status_valid CHECK (status IN ('active', 'cancelled')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    cancelled_at timestamptz,
    CONSTRAINT enrollment_member_no_overlap                                         -- BR-12
        EXCLUDE USING gist (member_id WITH =, period WITH &&) WHERE (status = 'active')
);
CREATE UNIQUE INDEX enrollment_one_active_per_member_session ON enrollment (session_id, member_id)
    WHERE status = 'active';
CREATE INDEX enrollment_session_active_idx ON enrollment (session_id) WHERE status = 'active';

CREATE FUNCTION describe_session(p_id bigint) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN s.kind = 'class' THEN s.class_name ELSE 'PT với ' || pe.full_name END
    FROM training_session s LEFT JOIN person pe ON pe.id = s.pt_member_id
    WHERE s.id = p_id
$$;

-- ----- Room capacity can't drop below an upcoming class size (BR-13) -----
CREATE FUNCTION room_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.capacity < OLD.capacity AND EXISTS (
        SELECT 1 FROM training_session s
         WHERE s.room_id = NEW.id AND s.status = 'scheduled' AND s.ends_at > now()
           AND s.max_capacity > NEW.capacity) THEN
        RAISE EXCEPTION 'Không thể giảm sức chứa: % có buổi tập sắp tới với sĩ số lớn hơn %.', OLD.name, NEW.capacity;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER room_before_update BEFORE UPDATE ON room FOR EACH ROW EXECUTE FUNCTION room_before_update();

-- ----- Session insert: friendly checks for BR-10, BR-11, BR-13, BR-15 and trainer-as-member -----
-- Advisory locks: namespace 1 = room, 2 = person. They serialise the cross-table checks.
CREATE FUNCTION session_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_period tstzrange := tstzrange(NEW.starts_at, NEW.ends_at, '[)');
    v_room   record;
    c        record;
BEGIN
    PERFORM pg_advisory_xact_lock(1, NEW.room_id::int);
    PERFORM pg_advisory_xact_lock(2, NEW.trainer_id::int);

    IF (SELECT staff_type FROM staff WHERE person_id = NEW.trainer_id) IS DISTINCT FROM 'trainer' THEN
        RAISE EXCEPTION 'Nhân viên được chọn không phải huấn luyện viên.';
    END IF;
    IF NEW.status <> 'scheduled' THEN
        RAISE EXCEPTION 'Buổi tập mới phải ở trạng thái đã xếp.';
    END IF;

    SELECT name, capacity INTO v_room FROM room WHERE id = NEW.room_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Không tìm thấy phòng #%.', NEW.room_id;
    END IF;
    IF NEW.max_capacity > v_room.capacity THEN
        RAISE EXCEPTION 'Sĩ số tối đa % vượt sức chứa của % (% người).', NEW.max_capacity, v_room.name, v_room.capacity;
    END IF;

    SELECT s.id, s.period INTO c FROM training_session s
     WHERE s.trainer_id = NEW.trainer_id AND s.status = 'scheduled' AND s.period && v_period
     ORDER BY s.starts_at LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'HLV % đã có lịch % (%).', person_name(NEW.trainer_id), fmt_slot(c.period), describe_session(c.id);
    END IF;

    SELECT s.id, s.period INTO c FROM training_session s
     WHERE s.room_id = NEW.room_id AND s.status = 'scheduled' AND s.period && v_period
     ORDER BY s.starts_at LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION '% đã có lịch % (%).', v_room.name, fmt_slot(c.period), describe_session(c.id);
    END IF;

    SELECT m.id, m.period INTO c FROM maintenance_ticket m
     WHERE m.room_id = NEW.room_id AND m.status = 'in_progress' AND m.period && v_period
     ORDER BY m.starts_at LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION '% đang bảo trì % (phiếu #%).', v_room.name, fmt_span(c.period), c.id;
    END IF;

    SELECT e.session_id AS id, e.period INTO c FROM enrollment e
     WHERE e.member_id = NEW.trainer_id AND e.status = 'active' AND e.period && v_period
     ORDER BY lower(e.period) LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'HLV % đã ghi danh tập buổi % (%).', person_name(NEW.trainer_id), fmt_slot(c.period), describe_session(c.id);
    END IF;

    NEW.cancelled_at := NULL;
    RETURN NEW;
END $$;
CREATE TRIGGER session_before_insert BEFORE INSERT ON training_session
    FOR EACH ROW EXECUTE FUNCTION session_before_insert();

CREATE FUNCTION session_after_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.kind = 'pt' THEN
        INSERT INTO enrollment (session_id, member_id) VALUES (NEW.id, NEW.pt_member_id);
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER session_after_insert AFTER INSERT ON training_session
    FOR EACH ROW EXECUTE FUNCTION session_after_insert();

CREATE FUNCTION session_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.kind <> OLD.kind OR NEW.trainer_id <> OLD.trainer_id OR NEW.room_id <> OLD.room_id
       OR NEW.starts_at <> OLD.starts_at OR NEW.ends_at <> OLD.ends_at
       OR NEW.pt_member_id IS DISTINCT FROM OLD.pt_member_id
       OR NEW.class_name IS DISTINCT FROM OLD.class_name THEN
        RAISE EXCEPTION 'Không được đổi HLV, phòng, thời gian hay nội dung của buổi đã xếp; hãy hủy và tạo buổi mới.';
    END IF;
    IF OLD.status = 'cancelled' AND NEW.status <> 'cancelled' THEN
        RAISE EXCEPTION 'Buổi đã hủy không thể khôi phục; hãy tạo buổi mới.';
    END IF;
    IF NEW.max_capacity <> OLD.max_capacity THEN
        IF NEW.max_capacity > (SELECT capacity FROM room WHERE id = NEW.room_id) THEN
            RAISE EXCEPTION 'Sĩ số tối đa vượt sức chứa của phòng.';
        END IF;
        IF NEW.max_capacity < (SELECT count(*) FROM enrollment WHERE session_id = NEW.id AND status = 'active') THEN
            RAISE EXCEPTION 'Sĩ số tối đa không được nhỏ hơn số người đã ghi danh.';
        END IF;
    END IF;
    IF OLD.status = 'scheduled' AND NEW.status = 'cancelled' THEN
        NEW.cancelled_at := now();
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER session_before_update BEFORE UPDATE ON training_session
    FOR EACH ROW EXECUTE FUNCTION session_before_update();

CREATE FUNCTION session_after_cancel() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE enrollment SET status = 'cancelled' WHERE session_id = NEW.id AND status = 'active';
    RETURN NULL;
END $$;
CREATE TRIGGER session_after_cancel AFTER UPDATE OF status ON training_session
    FOR EACH ROW WHEN (OLD.status = 'scheduled' AND NEW.status = 'cancelled')
    EXECUTE FUNCTION session_after_cancel();

CREATE TRIGGER session_no_delete BEFORE DELETE ON training_session
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không xóa buổi tập; hãy hủy buổi.');

-- ----- Enrollment: BR-12, BR-13, BR-14, trainer-as-member -----
CREATE FUNCTION enrollment_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    s       training_session%ROWTYPE;
    c       record;
    v_name  text;
    v_count int;
    v_owed  numeric;
    v_days  int;
BEGIN
    PERFORM pg_advisory_xact_lock(2, NEW.member_id::int);
    SELECT * INTO s FROM training_session WHERE id = NEW.session_id FOR UPDATE;   -- serialises seat counting
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Không tìm thấy buổi tập #%.', NEW.session_id;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM member WHERE person_id = NEW.member_id) THEN
        RAISE EXCEPTION 'Người được chọn chưa là hội viên.';
    END IF;
    v_name := person_name(NEW.member_id);
    NEW.period := s.period;
    NEW.status := 'active';
    NEW.cancelled_at := NULL;

    IF s.status = 'cancelled' THEN
        RAISE EXCEPTION 'Buổi tập này đã bị hủy.';
    END IF;
    IF s.kind = 'pt' AND NEW.member_id <> s.pt_member_id THEN
        RAISE EXCEPTION 'Không thể ghi danh vào buổi PT của hội viên khác.';
    END IF;
    IF EXISTS (SELECT 1 FROM enrollment WHERE session_id = s.id AND member_id = NEW.member_id AND status = 'active') THEN
        RAISE EXCEPTION 'Hội viên % đã ghi danh buổi này.', v_name;
    END IF;
    SELECT count(*) INTO v_count FROM enrollment WHERE session_id = s.id AND status = 'active';
    IF v_count >= s.max_capacity THEN
        RAISE EXCEPTION 'Lớp % đã đủ % người.', s.class_name, s.max_capacity;
    END IF;
    IF NOT has_active_subscription(NEW.member_id) THEN
        RAISE EXCEPTION 'Hội viên % không có gói tập đang hiệu lực.', v_name;
    END IF;
    SELECT amount_owed, days_overdue INTO v_owed, v_days FROM debtor WHERE member_id = NEW.member_id;
    IF FOUND THEN
        RAISE EXCEPTION 'Hội viên % đang nợ phí % (quá hạn % ngày).', v_name, fmt_vnd(v_owed), v_days;
    END IF;
    SELECT e.session_id AS id, e.period INTO c FROM enrollment e
     WHERE e.member_id = NEW.member_id AND e.status = 'active' AND e.period && s.period
     ORDER BY lower(e.period) LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'Hội viên % đã có lịch % (%).', v_name, fmt_slot(c.period), describe_session(c.id);
    END IF;
    SELECT t.id, t.period INTO c FROM training_session t
     WHERE t.trainer_id = NEW.member_id AND t.status = 'scheduled' AND t.period && s.period AND t.id <> s.id
     ORDER BY t.starts_at LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'Hội viên % đang dạy buổi % (%).', v_name, fmt_slot(c.period), describe_session(c.id);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER enrollment_before_insert BEFORE INSERT ON enrollment
    FOR EACH ROW EXECUTE FUNCTION enrollment_before_insert();

CREATE FUNCTION enrollment_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    s training_session%ROWTYPE;
BEGIN
    IF NEW.session_id <> OLD.session_id OR NEW.member_id <> OLD.member_id OR NEW.period <> OLD.period THEN
        RAISE EXCEPTION 'Không được sửa thông tin ghi danh; hãy hủy và ghi danh lại.';
    END IF;
    IF OLD.status = 'cancelled' AND NEW.status <> 'cancelled' THEN
        RAISE EXCEPTION 'Ghi danh đã hủy không thể khôi phục; hãy ghi danh lại.';
    END IF;
    IF OLD.status = 'active' AND NEW.status = 'cancelled' THEN
        SELECT * INTO s FROM training_session WHERE id = NEW.session_id;
        IF s.kind = 'pt' AND s.status = 'scheduled' THEN
            RAISE EXCEPTION 'Đây là buổi PT; hãy hủy buổi PT thay vì hủy ghi danh.';
        END IF;
        NEW.cancelled_at := now();
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER enrollment_before_update BEFORE UPDATE ON enrollment
    FOR EACH ROW EXECUTE FUNCTION enrollment_before_update();
CREATE TRIGGER enrollment_no_delete BEFORE DELETE ON enrollment
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không xóa ghi danh; hãy hủy ghi danh.');

-- ----- Maintenance: BR-15 from the other side, technician check, history -----
CREATE FUNCTION maintenance_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_list text;
BEGIN
    PERFORM pg_advisory_xact_lock(1, NEW.room_id::int);
    IF (SELECT staff_type FROM staff WHERE person_id = NEW.technician_id) IS DISTINCT FROM 'technician' THEN
        RAISE EXCEPTION 'Nhân viên được chọn không phải kỹ thuật viên.';
    END IF;
    IF NEW.ends_at <= NEW.starts_at THEN
        RAISE EXCEPTION 'Thời gian kết thúc bảo trì phải sau thời gian bắt đầu.';
    END IF;
    NEW.status := 'in_progress';
    NEW.completed_at := NULL;
    SELECT string_agg(describe_session(s.id) || ' ' || fmt_slot(s.period), '; ' ORDER BY s.starts_at) INTO v_list
      FROM training_session s
     WHERE s.room_id = NEW.room_id AND s.status = 'scheduled'
       AND s.period && tstzrange(NEW.starts_at, NEW.ends_at, '[)');
    IF v_list IS NOT NULL THEN
        RAISE EXCEPTION '% đã có buổi tập trong thời gian bảo trì: %. Hãy hủy các buổi này trước.',
            (SELECT name FROM room WHERE id = NEW.room_id), v_list;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER maintenance_before_insert BEFORE INSERT ON maintenance_ticket
    FOR EACH ROW EXECUTE FUNCTION maintenance_before_insert();

CREATE FUNCTION maintenance_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.room_id <> OLD.room_id OR NEW.technician_id <> OLD.technician_id OR NEW.starts_at <> OLD.starts_at
       OR NEW.ends_at <> OLD.ends_at OR NEW.description <> OLD.description THEN
        RAISE EXCEPTION 'Chỉ được cập nhật trạng thái phiếu bảo trì; hãy tạo phiếu mới nếu cần.';
    END IF;
    IF OLD.status = 'done' AND NEW.status <> 'done' THEN
        RAISE EXCEPTION 'Phiếu bảo trì đã hoàn thành, không thể mở lại.';
    END IF;
    IF OLD.status = 'in_progress' AND NEW.status = 'done' THEN
        NEW.completed_at := now();
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER maintenance_before_update BEFORE UPDATE ON maintenance_ticket
    FOR EACH ROW EXECUTE FUNCTION maintenance_before_update();
CREATE TRIGGER maintenance_no_delete BEFORE DELETE ON maintenance_ticket
    FOR EACH ROW EXECUTE FUNCTION reject_change('Không được xóa phiếu bảo trì.');

-- ----- Read model -----
CREATE VIEW session_view AS
SELECT s.id, s.kind, s.class_name, s.trainer_id, s.room_id, s.starts_at, s.ends_at, s.period,
       s.max_capacity, s.pt_member_id, s.status, s.cancelled_at,
       t.full_name AS trainer_name, r.name AS room_name, m.full_name AS pt_member_name,
       CASE WHEN s.kind = 'class' THEN s.class_name ELSE 'PT với ' || m.full_name END AS title,
       e.enrolled AS enrolled_count,
       s.max_capacity - e.enrolled AS seats_left
FROM training_session s
JOIN person t ON t.id = s.trainer_id
JOIN room r ON r.id = s.room_id
LEFT JOIN person m ON m.id = s.pt_member_id
CROSS JOIN LATERAL (SELECT count(*)::int AS enrolled FROM enrollment en
                     WHERE en.session_id = s.id AND en.status = 'active') e;
```

Change the `committed_url` TRUNCATE in `tests/conftest.py` to `TRUNCATE person, package, room RESTART IDENTITY CASCADE`.

- [ ] **Step 4: Write the services**

`app/services/scheduling.py`:
```python
from datetime import datetime

from app.errors import BusinessError, business_rules


def _check_slot(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise ValueError("starts_at/ends_at must be timezone-aware")
    if ends_at <= starts_at:
        raise BusinessError("Giờ kết thúc phải sau giờ bắt đầu.")


# ----- rooms -----
def create_room(conn, *, name: str, capacity: int) -> int:
    name = " ".join((name or "").split())
    if not name:
        raise BusinessError("Tên phòng không được để trống.")
    with business_rules(), conn.transaction():
        return conn.execute("INSERT INTO room (name, capacity) VALUES (%s, %s) RETURNING id",
                            (name, capacity)).fetchone()["id"]


def update_room(conn, room_id: int, *, name: str, capacity: int) -> None:
    name = " ".join((name or "").split())
    if not name:
        raise BusinessError("Tên phòng không được để trống.")
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE room SET name = %s, capacity = %s WHERE id = %s", (name, capacity, room_id))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy phòng.")


def get_room(conn, room_id: int) -> dict | None:
    return conn.execute("SELECT * FROM room WHERE id = %s", (room_id,)).fetchone()


def list_rooms(conn) -> list[dict]:
    return conn.execute("SELECT * FROM room ORDER BY name").fetchall()


# ----- sessions -----
def create_class(conn, *, class_name: str, trainer_id: int, room_id: int, starts_at: datetime,
                 ends_at: datetime, max_capacity: int) -> int:
    _check_slot(starts_at, ends_at)
    class_name = " ".join((class_name or "").split())
    if not class_name:
        raise BusinessError("Tên lớp không được để trống.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
            " VALUES ('class', %s, %s, %s, %s, %s, %s) RETURNING id",
            (class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)).fetchone()["id"]


def cancel_session(conn, session_id: int) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM training_session WHERE id = %s FOR UPDATE", (session_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy buổi tập.")
        if row["status"] == "cancelled":
            raise BusinessError("Buổi này đã được hủy.")
        conn.execute("UPDATE training_session SET status = 'cancelled' WHERE id = %s", (session_id,))


def get_session(conn, session_id: int) -> dict | None:
    return conn.execute("SELECT * FROM session_view WHERE id = %s", (session_id,)).fetchone()


def list_sessions(conn, *, start: datetime, end: datetime, trainer_id: int | None = None,
                  room_id: int | None = None, include_cancelled: bool = False) -> list[dict]:
    sql = "SELECT * FROM session_view WHERE starts_at >= %s AND starts_at < %s"
    params: list = [start, end]
    if trainer_id is not None:
        sql += " AND trainer_id = %s"
        params.append(trainer_id)
    if room_id is not None:
        sql += " AND room_id = %s"
        params.append(room_id)
    if not include_cancelled:
        sql += " AND status = 'scheduled'"
    return conn.execute(sql + " ORDER BY starts_at, room_name", params).fetchall()
```

`app/services/maintenance.py`:
```python
from datetime import datetime

from app.errors import BusinessError, business_rules

_SELECT = ("SELECT m.*, r.name AS room_name, p.full_name AS technician_name FROM maintenance_ticket m"
           " JOIN room r ON r.id = m.room_id JOIN person p ON p.id = m.technician_id")


def create_ticket(conn, *, room_id: int, technician_id: int, starts_at: datetime, ends_at: datetime,
                  description: str) -> int:
    description = (description or "").strip()
    if not description:
        raise BusinessError("Nội dung bảo trì không được để trống.")
    if ends_at <= starts_at:
        raise BusinessError("Thời gian kết thúc bảo trì phải sau thời gian bắt đầu.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO maintenance_ticket (room_id, technician_id, starts_at, ends_at, description)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (room_id, technician_id, starts_at, ends_at, description)).fetchone()["id"]


def complete_ticket(conn, ticket_id: int) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM maintenance_ticket WHERE id = %s FOR UPDATE", (ticket_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy phiếu bảo trì.")
        if row["status"] == "done":
            raise BusinessError("Phiếu bảo trì này đã hoàn thành.")
        conn.execute("UPDATE maintenance_ticket SET status = 'done' WHERE id = %s", (ticket_id,))


def get_ticket(conn, ticket_id: int) -> dict | None:
    return conn.execute(_SELECT + " WHERE m.id = %s", (ticket_id,)).fetchone()


def list_tickets(conn, *, room_id: int | None = None, status: str | None = None) -> list[dict]:
    sql, params = _SELECT + " WHERE TRUE", []
    if room_id is not None:
        sql += " AND m.room_id = %s"
        params.append(room_id)
    if status in ("in_progress", "done"):
        sql += " AND m.status = %s"
        params.append(status)
    return conn.execute(sql + " ORDER BY m.starts_at DESC, m.id DESC", params).fetchall()
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest -v`
Expected: all tests pass (Tasks 1–5).

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: rooms, class scheduling without overlaps, maintenance tickets (F4, F7)"
```

---

### Task 6: PT booking and class enrollment (F5, F6, BR-12…BR-14)

**Files:**
- Modify: `app/services/scheduling.py` (append)
- Test: `tests/test_enrollment.py`

**Interfaces:**
- Consumes: `004_scheduling.sql` enrollment triggers (Task 5); factories `trainer, room, klass, eligible_member, make_eligible, member, subscription, set_today, at, slot` (Tasks 1–5).
- Produces:
  - `scheduling.book_pt(conn, *, member_id, trainer_id, room_id, starts_at, ends_at) -> int` (session id)
  - `scheduling.enroll(conn, *, session_id, member_id) -> int` (enrollment id)
  - `scheduling.cancel_enrollment(conn, enrollment_id) -> None`
  - `scheduling.get_enrollment(conn, enrollment_id) -> dict | None`
  - `scheduling.session_roster(conn, session_id) -> list[dict]` (keys `enrollment_id, member_id, full_name, phone, status`)
  - `scheduling.member_sessions(conn, member_id, start: datetime) -> list[dict]` (session_view rows the member is actively enrolled in, from `start`)

- [ ] **Step 1: Write the failing tests**

`tests/test_enrollment.py`:
```python
import threading
import time
from datetime import date
from types import SimpleNamespace

import psycopg
import pytest

from app import db
from app.errors import BusinessError
from app.services import billing, packages, people, scheduling
from tests import factories as f

TODAY = date(2026, 11, 2)
DAY = date(2026, 11, 3)


@pytest.fixture
def setup(conn):
    f.set_today(conn, TODAY)
    trainer = f.trainer(conn, "Nguyễn Văn Minh")
    room = f.room(conn, "Phòng Yoga", capacity=20)
    yoga = f.klass(conn, trainer, room, DAY, "18:00", "19:00", name="Yoga tối", capacity=2)
    return SimpleNamespace(trainer=trainer, room=room, yoga=yoga, pt_room=f.room(conn, "Phòng PT", capacity=2))


def pt(conn, member, trainer, room, start, end, day=DAY):
    starts, ends = f.slot(day, start, end)
    return scheduling.book_pt(conn, member_id=member, trainer_id=trainer, room_id=room, starts_at=starts, ends_at=ends)


def test_enroll_until_full_then_reject(conn, setup):
    a, b, c = (f.eligible_member(conn, TODAY, n) for n in ("A", "B", "C"))
    scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    assert scheduling.get_session(conn, setup.yoga)["seats_left"] == 1
    scheduling.enroll(conn, session_id=setup.yoga, member_id=b)
    with pytest.raises(BusinessError, match=r"^Lớp Yoga tối đã đủ 2 người\.$"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=c)


def test_cancelling_an_enrollment_frees_the_seat(conn, setup):
    a, b, c = (f.eligible_member(conn, TODAY, n) for n in ("A", "B", "C"))
    first = scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=b)
    scheduling.cancel_enrollment(conn, first)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=c)
    roster = scheduling.session_roster(conn, setup.yoga)
    assert [(r["full_name"], r["status"]) for r in roster] == [("B", "active"), ("C", "active"), ("A", "cancelled")]
    with pytest.raises(BusinessError, match="đã được hủy"):
        scheduling.cancel_enrollment(conn, first)


def test_duplicate_enrollment_is_rejected(conn, setup):
    a = f.eligible_member(conn, TODAY, "Lê Văn An")
    scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    with pytest.raises(BusinessError, match="Hội viên Lê Văn An đã ghi danh buổi này"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=a)


def test_members_without_an_active_package_are_rejected(conn, setup):
    nobody = f.member(conn, "Vũ Văn Cường")
    with pytest.raises(BusinessError, match="Hội viên Vũ Văn Cường không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=nobody)
    paused = f.eligible_member(conn, TODAY, "Tạm Dừng")
    packages.pause_subscription(conn, packages.list_subscriptions(conn, paused)[0]["id"])
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=paused)
    future = f.member(conn, "Tương Lai")
    f.subscription(conn, start=date(2026, 12, 1), member=future)
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=future)


def test_member_in_debt_is_rejected(conn, setup):
    m = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=m)       # due 08/10, never paid
    billing.run_billing(conn, TODAY)                              # November invoice, not yet due
    with pytest.raises(BusinessError, match=r"Hội viên Hoàng Thị Bình đang nợ phí 500\.000 ₫ \(quá hạn 25 ngày\)"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=m)


def test_member_cannot_be_in_two_overlapping_sessions(conn, setup):
    m = f.eligible_member(conn, TODAY, "Lê Văn An")
    scheduling.enroll(conn, session_id=setup.yoga, member_id=m)
    with pytest.raises(BusinessError, match=r"^Hội viên Lê Văn An đã có lịch 18:00–19:00 ngày 03/11/2026 \(Yoga tối\)\.$"):
        pt(conn, m, f.trainer(conn), setup.pt_room, "18:30", "19:30")


def test_pt_booking_checks_the_trainer_and_creates_the_enrollment(conn, setup):
    m = f.eligible_member(conn, TODAY, "Lê Văn An")
    with pytest.raises(BusinessError, match=r"^HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 \(Yoga tối\)\.$"):
        pt(conn, m, setup.trainer, setup.pt_room, "18:30", "19:30")
    sid = pt(conn, m, setup.trainer, setup.pt_room, "19:00", "20:00")
    session = scheduling.get_session(conn, sid)
    assert (session["kind"], session["title"], session["enrolled_count"]) == ("pt", "PT với Lê Văn An", 1)
    assert [r["member_id"] for r in scheduling.session_roster(conn, sid)] == [m]
    assert [s["id"] for s in scheduling.member_sessions(conn, m, f.at(TODAY, "00:00"))] == [sid]


def test_pt_is_refused_for_debt_or_no_package(conn, setup):
    debtor = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=debtor)
    with pytest.raises(BusinessError, match="đang nợ phí"):
        pt(conn, debtor, setup.trainer, setup.pt_room, "09:00", "10:00")
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        pt(conn, f.member(conn, "Vũ Văn Cường"), setup.trainer, setup.pt_room, "09:00", "10:00")
    day_sessions = scheduling.list_sessions(conn, start=f.at(DAY, "00:00"), end=f.at(DAY, "23:59"))
    assert [s["kind"] for s in day_sessions] == ["class"]        # rejected PT bookings left nothing behind


def test_cancelling_a_session_releases_its_members(conn, setup):
    m = f.eligible_member(conn, TODAY)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=m)
    scheduling.cancel_session(conn, setup.yoga)
    assert [r["status"] for r in scheduling.session_roster(conn, setup.yoga)] == ["cancelled"]
    pt(conn, m, f.trainer(conn), setup.pt_room, "18:00", "19:00")      # slot is free for the member again


def test_pt_enrollment_cannot_be_cancelled_alone_and_pt_is_private(conn, setup):
    m = f.eligible_member(conn, TODAY)
    sid = pt(conn, m, setup.trainer, setup.pt_room, "07:00", "08:00")
    [row] = scheduling.session_roster(conn, sid)
    with pytest.raises(BusinessError, match="hãy hủy buổi PT"):
        scheduling.cancel_enrollment(conn, row["enrollment_id"])
    with pytest.raises(BusinessError, match="buổi PT của hội viên khác"):
        scheduling.enroll(conn, session_id=sid, member_id=f.eligible_member(conn, TODAY, "Khác"))


def test_cannot_enroll_into_a_cancelled_session(conn, setup):
    scheduling.cancel_session(conn, setup.yoga)
    with pytest.raises(BusinessError, match="đã bị hủy"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=f.eligible_member(conn, TODAY))


def test_trainer_who_is_also_a_member_cannot_double_book_themselves(conn, setup):
    lan = f.trainer(conn, "Trần Thị Lan")
    people.make_member(conn, lan)
    f.make_eligible(conn, lan, TODAY)
    f.klass(conn, lan, f.room(conn), DAY, "18:30", "20:00", name="Tăng cơ")
    with pytest.raises(BusinessError, match=r"^Hội viên Trần Thị Lan đang dạy buổi 18:30–20:00 ngày 03/11/2026 \(Tăng cơ\)\.$"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=lan)
    morning = f.klass(conn, setup.trainer, setup.room, DAY, "07:00", "08:00", name="Yoga sáng")
    scheduling.enroll(conn, session_id=morning, member_id=lan)
    with pytest.raises(BusinessError, match=r"^HLV Trần Thị Lan đã ghi danh tập buổi 07:00–08:00 ngày 03/11/2026 \(Yoga sáng\)\.$"):
        f.klass(conn, lan, f.room(conn), DAY, "07:30", "08:30", name="Tăng cơ sáng")


def test_last_seat_race_admits_only_one(committed_url):
    with db.connect(committed_url) as s:
        f.set_today(s, TODAY)
        session = f.klass(s, f.trainer(s), f.room(s), DAY, "18:00", "19:00", capacity=1)
        a, b = f.eligible_member(s, TODAY, "A"), f.eligible_member(s, TODAY, "B")
        s.commit()
    insert = "INSERT INTO enrollment (session_id, member_id) VALUES (%s, %s)"
    first, second = db.connect(committed_url), db.connect(committed_url)
    try:
        f.set_today(first, TODAY)
        f.set_today(second, TODAY)
        first.execute(insert, (session, a))           # holds the session row lock
        outcome = {}

        def enroll_second():
            try:
                second.execute(insert, (session, b))
                second.commit()
                outcome["result"] = "committed"
            except psycopg.Error as exc:
                second.rollback()
                outcome["result"] = exc

        worker = threading.Thread(target=enroll_second)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive()
        first.commit()
        worker.join(timeout=10)
        assert isinstance(outcome["result"], psycopg.errors.RaiseException)
        assert "đã đủ 1 người" in str(outcome["result"])
    finally:
        first.close()
        second.close()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_enrollment.py -v`
Expected: FAIL with `AttributeError: module 'app.services.scheduling' has no attribute 'enroll'` (and `book_pt`).

- [ ] **Step 3: Append to `app/services/scheduling.py`**

```python
# ----- PT and enrollment -----
def book_pt(conn, *, member_id: int, trainer_id: int, room_id: int, starts_at: datetime, ends_at: datetime) -> int:
    """The session trigger checks trainer/room/maintenance; the auto-created enrollment checks the member."""
    _check_slot(starts_at, ends_at)
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO training_session (kind, trainer_id, room_id, starts_at, ends_at, max_capacity, pt_member_id)"
            " VALUES ('pt', %s, %s, %s, %s, 1, %s) RETURNING id",
            (trainer_id, room_id, starts_at, ends_at, member_id)).fetchone()["id"]


def enroll(conn, *, session_id: int, member_id: int) -> int:
    with business_rules(), conn.transaction():
        return conn.execute("INSERT INTO enrollment (session_id, member_id) VALUES (%s, %s) RETURNING id",
                            (session_id, member_id)).fetchone()["id"]


def cancel_enrollment(conn, enrollment_id: int) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM enrollment WHERE id = %s FOR UPDATE", (enrollment_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy ghi danh.")
        if row["status"] == "cancelled":
            raise BusinessError("Ghi danh này đã được hủy.")
        conn.execute("UPDATE enrollment SET status = 'cancelled' WHERE id = %s", (enrollment_id,))


def get_enrollment(conn, enrollment_id: int) -> dict | None:
    return conn.execute("SELECT * FROM enrollment WHERE id = %s", (enrollment_id,)).fetchone()


def session_roster(conn, session_id: int) -> list[dict]:
    return conn.execute(
        "SELECT e.id AS enrollment_id, e.member_id, p.full_name, p.phone, e.status"
        " FROM enrollment e JOIN person p ON p.id = e.member_id"
        " WHERE e.session_id = %s ORDER BY e.status, p.full_name", (session_id,)).fetchall()


def member_sessions(conn, member_id: int, start: datetime) -> list[dict]:
    return conn.execute(
        "SELECT v.* FROM session_view v JOIN enrollment e ON e.session_id = v.id"
        " WHERE e.member_id = %s AND e.status = 'active' AND v.status = 'scheduled' AND v.starts_at >= %s"
        " ORDER BY v.starts_at", (member_id, start)).fetchall()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app tests
git commit -m "feat: PT booking and class enrollment with capacity, eligibility and overlap rules (F5, F6)"
```

---

### Task 7: Reports, sample data and performance (FR-22, NFR performance)

**Files:**
- Create: `app/services/reports.py`, `app/seed.py`
- Test: `tests/test_reports.py`, `tests/test_performance.py`

**Interfaces:**
- Consumes: all services from Tasks 2–6; `subscription_current`, `session_view`, `payment`, `debtor`.
- Produces:
  - `reports.revenue_by_package_month(conn, year: int) -> list[dict]` (`month: date` (1st of month), `package_name`, `revenue: Decimal`)
  - `reports.class_fill_rates(conn, start: date, end: date) -> list[dict]` (`class_name, sessions, enrolled, capacity, fill_rate: Decimal` (percent, 1 dp)), with `end` inclusive
  - `reports.trainer_hours(conn, start: date, end: date) -> list[dict]` (`trainer_id, trainer_name, class_hours, pt_hours, total_hours`, all Decimal 1 dp)
  - `reports.busiest_slots(conn, start: date, end: date, limit: int = 5) -> list[dict]` (`weekday` 1=Mon…7=Sun, `hour`, `attendees`)
  - `reports.expiring_soon(conn, days: int = 7) -> list[dict]` (`subscription_id, member_id, full_name, phone, package_name, period_end, days_left`)
  - `reports.free_rooms(conn, starts_at: datetime, ends_at: datetime) -> list[dict]` (`id, name, capacity`)
  - `seed.SEED_PASSWORD = "matkhau123"`; `seed.seed(conn, today: date) -> dict[str, int]` with keys `hoa minh lan hung an binh cuong dung em giang pkg_basic pkg_std pkg_vip room_yoga room_weights room_pt s1 s2 s3 s4 p1 ticket_done ticket_open`. Users created: `quanly` (manager), `letan` (receptionist), `hlv.minh`, `hlv.lan` (trainers).

**Sample data (with `today = 2026-11-04`, a Wednesday; week Monday = 02/11):**

| Who | Subscription | Payments | State on 04/11 |
|---|---|---|---|
| Lê Văn An 0911000001 | Cơ bản 1 tháng (500k) from 25/10 | 500k cash 26/10 | paid |
| Hoàng Thị Bình 0911000002 | Cơ bản from 25/09 | none | 2 overdue invoices, owes 1.000.000 ₫, 33 days |
| Vũ Văn Cường 0911000003 | none | — | no package |
| Đặng Thị Dung 0911000004 | Tiêu chuẩn 3 tháng (1.350k) from 30/10 | 600k transfer 04/11 | partial |
| Trần Thị Lan (trainer, also member) | VIP 12 tháng (4.800k) from 05/10 | 4.800k card 05/10 | paid |
| Bùi Văn Em 0911000005 | Cơ bản from 03/11 | 500k cash 04/11 | paid |
| Ngô Thị Giang 0911000006 | Cơ bản from 10/10 | 500k cash 10/10 | paid, period ends 09/11 |

Sessions: S1 "Yoga sáng" Minh, Phòng Yoga, Mon 02/11 07:00–08:00, max 3 (An, Dung, Em: full). S2 "Yoga tối" Minh, Phòng Yoga, Tue 03/11 18:00–19:00, max 10 (An, Dung). S3 "Tăng cơ" Lan, Phòng Tạ, Tue 03/11 18:00–19:30, max 15 (Em). S4 "Yoga tối" Minh, Phòng Yoga, Thu 05/11 18:00–19:00, max 10 (An, Dung, Em, Lan). P1 PT An with Lan, Phòng PT, Mon 02/11 09:00–10:00. Tickets: Phòng Yoga 20/10 13:00–17:00 "Thay gương" (done), Phòng Tạ Fri 06/11 08:00–12:00 "Bảo dưỡng máy chạy bộ" (open).

**Hand-computed report values** (these are the PRD §8 "khớp với tính tay" numbers):
- Revenue 2026: 10/2026 Cơ bản 1.000.000 (An + Giang), 10/2026 VIP 4.800.000, 11/2026 Cơ bản 500.000 (Em), 11/2026 Tiêu chuẩn 600.000 (Dung).
- Fill rate 02/11–08/11: Yoga sáng 3/3 = 100.0 %, Yoga tối (2+4)/(10+10) = 30.0 %, Tăng cơ 1/15 = 6.7 %.
- Trainer hours 02/11–08/11: Minh 3.0 (class 3.0, PT 0.0), Lan 2.5 (class 1.5, PT 1.0).
- Busiest slots: Thu 18h = 4, Mon 7h = 3, Tue 18h = 3 (S2 2 + S3 1), Mon 9h = 1.
- Expiring within 7 days: only Giang, period end 09/11/2026, 5 days left.
- Free rooms Tue 03/11 18:00–19:00: Phòng PT. Free rooms Fri 06/11 09:00–10:00: Phòng PT, Phòng Yoga (Phòng Tạ is under maintenance).
- Invoices: 7 total (Bình has 2). Debtors: Bình only.

- [ ] **Step 1: Write the failing tests**

`tests/test_reports.py`:
```python
from datetime import date
from decimal import Decimal

import pytest

from app.seed import seed
from app.services import billing, reports
from tests.factories import at

TODAY = date(2026, 11, 4)
WEEK = (date(2026, 11, 2), date(2026, 11, 8))


@pytest.fixture
def sample(conn):
    return seed(conn, TODAY)


def test_seed_state(conn, sample):
    assert billing.count_invoices(conn) == 7
    [debtor] = billing.list_debtors(conn)
    assert (debtor["full_name"], debtor["amount_owed"], debtor["days_overdue"], debtor["overdue_invoices"]) == (
        "Hoàng Thị Bình", Decimal("1000000"), 33, 2)
    statuses = {r["full_name"]: r["status"] for r in billing.list_invoices(conn) if r["full_name"] != "Hoàng Thị Bình"}
    assert statuses == {"Lê Văn An": "paid", "Đặng Thị Dung": "partial", "Trần Thị Lan": "paid",
                        "Bùi Văn Em": "paid", "Ngô Thị Giang": "paid"}


def test_revenue_by_package_and_month(conn, sample):
    rows = reports.revenue_by_package_month(conn, 2026)
    assert {(r["month"], r["package_name"], r["revenue"]) for r in rows} == {
        (date(2026, 10, 1), "Cơ bản 1 tháng", Decimal("1000000")),
        (date(2026, 10, 1), "VIP 12 tháng", Decimal("4800000")),
        (date(2026, 11, 1), "Cơ bản 1 tháng", Decimal("500000")),
        (date(2026, 11, 1), "Tiêu chuẩn 3 tháng", Decimal("600000")),
    }
    assert reports.revenue_by_package_month(conn, 2025) == []


def test_class_fill_rates(conn, sample):
    rows = reports.class_fill_rates(conn, *WEEK)
    assert [(r["class_name"], r["sessions"], r["enrolled"], r["capacity"], r["fill_rate"]) for r in rows] == [
        ("Yoga sáng", 1, 3, 3, Decimal("100.0")),
        ("Yoga tối", 2, 6, 20, Decimal("30.0")),
        ("Tăng cơ", 1, 1, 15, Decimal("6.7")),
    ]


def test_trainer_hours(conn, sample):
    rows = reports.trainer_hours(conn, *WEEK)
    assert [(r["trainer_name"], r["class_hours"], r["pt_hours"], r["total_hours"]) for r in rows] == [
        ("Nguyễn Văn Minh", Decimal("3.0"), Decimal("0.0"), Decimal("3.0")),
        ("Trần Thị Lan", Decimal("1.5"), Decimal("1.0"), Decimal("2.5")),
    ]


def test_busiest_slots(conn, sample):
    rows = reports.busiest_slots(conn, *WEEK)
    assert [(r["weekday"], r["hour"], r["attendees"]) for r in rows] == [(4, 18, 4), (1, 7, 3), (2, 18, 3), (1, 9, 1)]


def test_expiring_soon(conn, sample):
    [row] = reports.expiring_soon(conn)
    assert (row["full_name"], row["period_end"], row["days_left"]) == ("Ngô Thị Giang", date(2026, 11, 9), 5)


def test_free_rooms_respects_sessions_and_maintenance(conn, sample):
    tue = [r["name"] for r in reports.free_rooms(conn, at(date(2026, 11, 3), "18:00"), at(date(2026, 11, 3), "19:00"))]
    fri = [r["name"] for r in reports.free_rooms(conn, at(date(2026, 11, 6), "09:00"), at(date(2026, 11, 6), "10:00"))]
    assert tue == ["Phòng PT"]
    assert fri == ["Phòng PT", "Phòng Yoga"]
```

`tests/test_performance.py`:
```python
import time
from datetime import date, datetime, timedelta

import pytest

from app.services import billing, reports, scheduling
from tests import factories as f


@pytest.mark.slow
def test_calendar_and_reports_under_one_second_with_a_year_of_data(conn):
    f.set_today(conn, date(2026, 1, 1))
    trainers = [f.trainer(conn, f"HLV {i}") for i in range(2)]
    rooms = [f.room(conn, f"Phòng P{i}", capacity=30) for i in range(2)]
    pkg = f.package(conn)
    conn.execute(
        "WITH p AS (INSERT INTO person (full_name, phone)"
        "           SELECT 'Hội viên ' || g, '08' || lpad(g::text, 8, '0') FROM generate_series(1, 500) g"
        "           RETURNING id)"
        " INSERT INTO member (person_id) SELECT id FROM p")
    conn.execute("INSERT INTO subscription (member_id, package_id, start_date)"
                 " SELECT person_id, %s, '2026-01-01' FROM member", (pkg,))
    conn.execute(
        "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
        " SELECT 'class', 'Lớp ' || slot, (%(t)s::bigint[])[r + 1], (%(r)s::bigint[])[r + 1],"
        "        make_timestamptz(2026, 1, 1, 6 + slot * 2, 0, 0, 'Asia/Ho_Chi_Minh') + d * interval '1 day',"
        "        make_timestamptz(2026, 1, 1, 7 + slot * 2, 0, 0, 'Asia/Ho_Chi_Minh') + d * interval '1 day', 20"
        " FROM generate_series(0, 364) d, generate_series(0, 6) slot, generate_series(0, 1) r",
        {"t": trainers, "r": rooms})
    conn.execute(
        "INSERT INTO enrollment (session_id, member_id)"
        " SELECT s.id, m.ids[((s.rn * 5 + j) %% 250) + s.half * 250 + 1]"
        " FROM (SELECT id, CASE WHEN room_id = %(r0)s THEN 0 ELSE 1 END AS half,"
        "              row_number() OVER (PARTITION BY room_id ORDER BY starts_at) - 1 AS rn"
        "       FROM training_session) s,"
        "      generate_series(0, 4) j,"
        "      (SELECT array_agg(person_id ORDER BY person_id) AS ids FROM member) m",
        {"r0": rooms[0]})
    assert conn.execute("SELECT count(*) AS n FROM training_session").fetchone()["n"] == 5110
    conn.execute("ANALYZE")
    f.set_today(conn, date(2026, 6, 15))
    week = datetime(2026, 3, 2, tzinfo=f.VN)
    year = (date(2026, 1, 1), date(2026, 12, 31))
    checks = {
        "week view": lambda: scheduling.list_sessions(conn, start=week, end=week + timedelta(days=7)),
        "trainer week": lambda: scheduling.list_sessions(conn, start=week, end=week + timedelta(days=7),
                                                         trainer_id=trainers[0]),
        "revenue": lambda: reports.revenue_by_package_month(conn, 2026),
        "fill rates": lambda: reports.class_fill_rates(conn, *year),
        "trainer hours": lambda: reports.trainer_hours(conn, *year),
        "busiest": lambda: reports.busiest_slots(conn, *year),
        "expiring": lambda: reports.expiring_soon(conn),
        "free rooms": lambda: reports.free_rooms(conn, week, week + timedelta(hours=1)),
        "debtors": lambda: billing.list_debtors(conn),
    }
    for name, run in checks.items():
        started = time.perf_counter()
        run()
        elapsed = time.perf_counter() - started
        assert elapsed < 1.0, f"{name} took {elapsed:.2f}s"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_reports.py -v`
Expected: ImportError `No module named 'app.seed'`.

- [ ] **Step 3: Write the reports service**

`app/services/reports.py`:
```python
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def _bounds(start: date, end: date) -> dict:
    """Inclusive date range -> [start 00:00, end+1 00:00) in Vietnam time."""
    return {"start": datetime.combine(start, time(), tzinfo=VN),
            "end": datetime.combine(end + timedelta(days=1), time(), tzinfo=VN)}


def revenue_by_package_month(conn, year: int) -> list[dict]:
    return conn.execute(
        "SELECT date_trunc('month', p.paid_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS month,"
        "       pk.name AS package_name, sum(p.amount) AS revenue"
        " FROM payment p JOIN invoice i ON i.id = p.invoice_id"
        " JOIN subscription s ON s.id = i.subscription_id JOIN package pk ON pk.id = s.package_id"
        " WHERE p.paid_at >= %(start)s AND p.paid_at < %(end)s"
        " GROUP BY 1, 2 ORDER BY 1, 2",
        {"start": datetime(year, 1, 1, tzinfo=VN), "end": datetime(year + 1, 1, 1, tzinfo=VN)}).fetchall()


def class_fill_rates(conn, start: date, end: date) -> list[dict]:
    return conn.execute(
        "SELECT s.class_name, count(*)::int AS sessions, sum(e.n)::int AS enrolled,"
        "       sum(s.max_capacity)::int AS capacity,"
        "       round(100.0 * sum(e.n) / sum(s.max_capacity), 1) AS fill_rate"
        " FROM training_session s"
        " CROSS JOIN LATERAL (SELECT count(*) AS n FROM enrollment"
        "                     WHERE session_id = s.id AND status = 'active') e"
        " WHERE s.kind = 'class' AND s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY s.class_name ORDER BY fill_rate DESC, s.class_name", _bounds(start, end)).fetchall()


def trainer_hours(conn, start: date, end: date) -> list[dict]:
    return conn.execute(
        "SELECT s.trainer_id, pe.full_name AS trainer_name,"
        "  round(COALESCE(sum(extract(epoch FROM s.ends_at - s.starts_at)) FILTER (WHERE s.kind = 'class'), 0) / 3600, 1)"
        "    AS class_hours,"
        "  round(COALESCE(sum(extract(epoch FROM s.ends_at - s.starts_at)) FILTER (WHERE s.kind = 'pt'), 0) / 3600, 1)"
        "    AS pt_hours,"
        "  round(sum(extract(epoch FROM s.ends_at - s.starts_at)) / 3600, 1) AS total_hours"
        " FROM training_session s JOIN person pe ON pe.id = s.trainer_id"
        " WHERE s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY s.trainer_id, pe.full_name ORDER BY total_hours DESC, pe.full_name", _bounds(start, end)).fetchall()


def busiest_slots(conn, start: date, end: date, limit: int = 5) -> list[dict]:
    params = _bounds(start, end) | {"limit": limit}
    return conn.execute(
        "SELECT extract(isodow FROM s.starts_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS weekday,"
        "       extract(hour FROM s.starts_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS hour,"
        "       count(*)::int AS attendees"
        " FROM training_session s JOIN enrollment e ON e.session_id = s.id AND e.status = 'active'"
        " WHERE s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY 1, 2 ORDER BY attendees DESC, weekday, hour LIMIT %(limit)s", params).fetchall()


def expiring_soon(conn, days: int = 7) -> list[dict]:
    return conn.execute(
        "SELECT sc.id AS subscription_id, sc.member_id, pe.full_name, pe.phone, sc.package_name,"
        "       sc.current_period_end AS period_end, sc.current_period_end - app_today() AS days_left"
        " FROM subscription_current sc JOIN person pe ON pe.id = sc.member_id"
        " WHERE sc.status = 'active' AND sc.current_period_end BETWEEN app_today() AND app_today() + %s::int"
        " ORDER BY sc.current_period_end, pe.full_name", (days,)).fetchall()


def free_rooms(conn, starts_at: datetime, ends_at: datetime) -> list[dict]:
    return conn.execute(
        "SELECT r.id, r.name, r.capacity FROM room r"
        " WHERE NOT EXISTS (SELECT 1 FROM training_session s WHERE s.room_id = r.id AND s.status = 'scheduled'"
        "                   AND s.period && tstzrange(%(s)s, %(e)s, '[)'))"
        "   AND NOT EXISTS (SELECT 1 FROM maintenance_ticket m WHERE m.room_id = r.id AND m.status = 'in_progress'"
        "                   AND m.period && tstzrange(%(s)s, %(e)s, '[)'))"
        " ORDER BY r.name", {"s": starts_at, "e": ends_at}).fetchall()
```

- [ ] **Step 4: Write the seed**

`app/seed.py`:
```python
"""Deterministic sample data, relative to `today`, so demos always look current.

Acceptance tests call seed(conn, date(2026, 11, 4)) and assert hand-computed numbers (see the plan, Task 7).
The caller owns the transaction (the CLI commits; tests roll back).
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.services import auth, billing, maintenance, packages, people, scheduling

VN = ZoneInfo("Asia/Ho_Chi_Minh")
SEED_PASSWORD = "matkhau123"


def _at(day: date, hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=VN)


def seed(conn, today: date) -> dict[str, int]:
    conn.execute("SELECT set_config('app.today', %s, true)", (today.isoformat(),))
    ids: dict[str, int] = {}
    monday = today - timedelta(days=today.weekday())

    def weekday(n: int) -> date:
        return monday + timedelta(days=n)

    def ago(n: int) -> date:
        return today - timedelta(days=n)

    # Staff and logins
    ids["hoa"] = people.create_staff(conn, full_name="Đỗ Thị Hoa", phone="0900000001", staff_type="receptionist")
    ids["minh"] = people.create_staff(conn, full_name="Nguyễn Văn Minh", phone="0900000002",
                                      staff_type="trainer", specialty="Yoga")
    ids["lan"] = people.create_staff(conn, full_name="Trần Thị Lan", phone="0900000003",
                                     staff_type="trainer", specialty="Tăng cơ")
    ids["hung"] = people.create_staff(conn, full_name="Phạm Văn Hùng", phone="0900000004", staff_type="technician")
    auth.create_user(conn, username="quanly", password=SEED_PASSWORD, role="manager")
    auth.create_user(conn, username="letan", password=SEED_PASSWORD, role="receptionist", staff_person_id=ids["hoa"])
    auth.create_user(conn, username="hlv.minh", password=SEED_PASSWORD, role="trainer", staff_person_id=ids["minh"])
    auth.create_user(conn, username="hlv.lan", password=SEED_PASSWORD, role="trainer", staff_person_id=ids["lan"])

    # Packages
    ids["pkg_basic"] = packages.create_package(conn, name="Cơ bản 1 tháng", price=500000, cycle_months=1)
    ids["pkg_std"] = packages.create_package(conn, name="Tiêu chuẩn 3 tháng", price=1350000, cycle_months=3)
    ids["pkg_vip"] = packages.create_package(conn, name="VIP 12 tháng", price=4800000, cycle_months=12)

    # Members (Lan is staff and member: FR-03)
    for key, name, phone in [("an", "Lê Văn An", "0911000001"), ("binh", "Hoàng Thị Bình", "0911000002"),
                             ("cuong", "Vũ Văn Cường", "0911000003"), ("dung", "Đặng Thị Dung", "0911000004"),
                             ("em", "Bùi Văn Em", "0911000005"), ("giang", "Ngô Thị Giang", "0911000006")]:
        ids[key] = people.create_member(conn, full_name=name, phone=phone)
    people.make_member(conn, ids["lan"])

    def sell(member: str, pkg: str, start_days_ago: int, paid=None, method="cash", paid_days_ago=0) -> None:
        sub = packages.subscribe(conn, member_id=ids[member], package_id=ids[pkg], start_date=ago(start_days_ago))
        if paid:
            invoice_id = conn.execute("SELECT id FROM invoice WHERE subscription_id = %s AND period_index = 0",
                                      (sub,)).fetchone()["id"]
            billing.record_payment(conn, invoice_id=invoice_id, amount=paid, method=method,
                                   paid_at=_at(ago(paid_days_ago), "10:00"))

    sell("an", "pkg_basic", 10, 500000, "cash", 9)
    sell("binh", "pkg_basic", 40)                               # never paid -> in debt
    sell("dung", "pkg_std", 5, 600000, "transfer", 0)           # partial
    sell("lan", "pkg_vip", 30, 4800000, "card", 30)
    sell("em", "pkg_basic", 1, 500000, "cash", 0)
    sell("giang", "pkg_basic", 25, 500000, "cash", 25)          # current period ends in 5 days
    billing.run_billing(conn, today)

    # Rooms
    ids["room_yoga"] = scheduling.create_room(conn, name="Phòng Yoga", capacity=20)
    ids["room_weights"] = scheduling.create_room(conn, name="Phòng Tạ", capacity=30)
    ids["room_pt"] = scheduling.create_room(conn, name="Phòng PT", capacity=2)

    # This week's sessions
    def klass(key, name, trainer, room, day, start, end, cap):
        ids[key] = scheduling.create_class(conn, class_name=name, trainer_id=ids[trainer], room_id=ids[room],
                                           starts_at=_at(day, start), ends_at=_at(day, end), max_capacity=cap)

    klass("s1", "Yoga sáng", "minh", "room_yoga", weekday(0), "07:00", "08:00", 3)
    klass("s2", "Yoga tối", "minh", "room_yoga", weekday(1), "18:00", "19:00", 10)
    klass("s3", "Tăng cơ", "lan", "room_weights", weekday(1), "18:00", "19:30", 15)
    klass("s4", "Yoga tối", "minh", "room_yoga", weekday(3), "18:00", "19:00", 10)
    ids["p1"] = scheduling.book_pt(conn, member_id=ids["an"], trainer_id=ids["lan"], room_id=ids["room_pt"],
                                   starts_at=_at(weekday(0), "09:00"), ends_at=_at(weekday(0), "10:00"))
    for session, members in [("s1", ["an", "dung", "em"]), ("s2", ["an", "dung"]), ("s3", ["em"]),
                             ("s4", ["an", "dung", "em", "lan"])]:
        for member in members:
            scheduling.enroll(conn, session_id=ids[session], member_id=ids[member])

    # Maintenance
    ids["ticket_done"] = maintenance.create_ticket(
        conn, room_id=ids["room_yoga"], technician_id=ids["hung"], starts_at=_at(ago(15), "13:00"),
        ends_at=_at(ago(15), "17:00"), description="Thay gương")
    maintenance.complete_ticket(conn, ids["ticket_done"])
    ids["ticket_open"] = maintenance.create_ticket(
        conn, room_id=ids["room_weights"], technician_id=ids["hung"], starts_at=_at(weekday(4), "08:00"),
        ends_at=_at(weekday(4), "12:00"), description="Bảo dưỡng máy chạy bộ")
    return ids
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_reports.py -v && .venv/bin/pytest -m slow -v`
Expected: report tests pass, and the slow test passes with every check < 1 s. The slow test takes roughly 30–60 s, mostly inserting 25k enrollments through triggers. If a check fails the timing, run `EXPLAIN ANALYZE` on its query and add the missing index to `004_scheduling.sql` before moving on.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: FR-22 reports, deterministic seed data and performance check"
```

---

### Task 8: Web foundation: app factory, login, roles, formatting, CLI

**Files:**
- Create: `app/web/__init__.py`, `app/web/main.py`, `app/web/deps.py`, `app/web/templating.py`, `app/web/formatting.py`
- Create: `app/web/routes/__init__.py`, `app/web/routes/auth.py`
- Create: `app/web/templates/base.html`, `app/web/templates/macros.html`, `app/web/templates/login.html`, `app/web/templates/error.html`, `app/web/static/app.css`
- Create: `app/cli.py`
- Modify: `tests/conftest.py` (web fixtures)
- Test: `tests/test_web_auth.py`, `tests/test_formatting.py`

**Interfaces:**
- Consumes: `auth.*`, `db.get_pool`, `BusinessError`, `seed.seed`, `billing.run_billing`, `migrate`.
- Produces:
  - `app.web.main.create_app(database_url: str | None = None) -> FastAPI`; module-level `app`
  - `deps.get_conn` (dependency yielding a connection), `deps.CurrentUser(id, username, role, staff_person_id, display_name)`, `deps.MANAGER`, `deps.DESK` (manager + receptionist), `deps.ANY` (all three roles), `deps.Forbidden`, `deps.NotAuthenticated`
  - `templating.render(request, name, context=None, status_code=200)`, `templating.redirect(url) -> RedirectResponse(303)`, `templating.flash(request, message, kind="ok"|"error")`
  - `formatting.VN`, `format_vnd(x) -> "1.500.000 ₫"`, `format_date(d) -> "dd/mm/yyyy"`, `format_time(dt) -> "HH:MM"` (VN), `format_datetime(dt)`, `label(code) -> Vietnamese label`, `WEEKDAYS` (Mon-first list), `parse_date(raw, field="Ngày") -> date` (accepts `yyyy-mm-dd` and `dd/mm/yyyy`), `parse_optional_date(raw) -> date | None`, `parse_time(raw, field="Giờ") -> time`, `local_dt(day, t) -> aware datetime`, `parse_slot(day, start, end) -> (datetime, datetime)` (end ≤ start means next day), `parse_int(raw, field) -> int`, `parse_money(raw) -> Decimal`
  - Template macros: `field(name, label, value='', type='text', required=false)`, `select(name, label, options, selected=none, required=true)` (options = list of `(value, text)`), `post_button(action, text, cls='')`
  - Fixtures: `app` (TestClient app bound to the test `conn`), `login(role) -> TestClient` (with `.staff_person_id`), `client_as(username) -> TestClient` (for seed users)
  - CLI: `python -m app.cli migrate | create-user USERNAME --role R [--staff-id N] | seed [--today YYYY-MM-DD] | billing [--as-of YYYY-MM-DD]`

- [ ] **Step 1: Write the failing tests**

`tests/test_formatting.py`:
```python
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.errors import BusinessError
from app.web import formatting as fm


def test_display_formats():
    assert fm.format_vnd(Decimal("1500000")) == "1.500.000 ₫"
    assert fm.format_vnd(0) == "0 ₫"
    assert fm.format_date(date(2026, 11, 4)) == "04/11/2026"
    utc = datetime(2026, 11, 3, 11, 0, tzinfo=timezone.utc)
    assert fm.format_time(utc) == "18:00"
    assert fm.format_date(datetime(2026, 11, 3, 18, 0, tzinfo=timezone.utc)) == "04/11/2026"   # 01:00 next day in VN
    assert fm.format_datetime(utc) == "03/11/2026 18:00"
    assert fm.label("overdue") == "Quá hạn" and fm.label("unknown") == "unknown"


def test_form_parsing():
    assert fm.parse_date("2026-11-04") == fm.parse_date("04/11/2026") == date(2026, 11, 4)
    assert fm.parse_optional_date("") is None
    assert fm.parse_time("18:30") == time(18, 30)
    start, end = fm.parse_slot("2026-11-03", "18:00", "19:00")
    assert start.utcoffset() == timedelta(hours=7) and (start.hour, end.hour) == (18, 19)
    start, end = fm.parse_slot("2026-11-03", "23:30", "00:30")
    assert end - start == timedelta(hours=1)
    assert fm.parse_money("1.500.000 ₫") == Decimal(1500000)
    assert fm.parse_int("12", "Sĩ số") == 12


@pytest.mark.parametrize("call", [
    lambda: fm.parse_date("31/02/2026"), lambda: fm.parse_time("25:00"), lambda: fm.parse_money("-500"),
    lambda: fm.parse_money("abc"), lambda: fm.parse_int("x", "Sĩ số"),
])
def test_bad_input_raises_business_error(call):
    with pytest.raises(BusinessError):
        call()
```

`tests/test_web_auth.py`:
```python
from app.services import auth


def test_unauthenticated_requests_go_to_login(app):
    from fastapi.testclient import TestClient
    resp = TestClient(app).get("/", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login"


def test_login_page_and_wrong_password(app, conn):
    from fastapi.testclient import TestClient
    auth.create_user(conn, username="ql", password="matkhau123", role="manager")
    client = TestClient(app)
    assert "Đăng nhập" in client.get("/login").text
    resp = client.post("/login", data={"username": "ql", "password": "sai"})
    assert resp.status_code == 400 and "Sai tên đăng nhập hoặc mật khẩu" in resp.text


def test_home_redirects_by_role(login):
    for role, target in [("manager", "/reports"), ("receptionist", "/members"), ("trainer", "/week")]:
        resp = login(role).get("/", follow_redirects=False)
        assert resp.headers["location"] == target, role


def test_logout_and_deactivated_users(login, conn):
    client = login("receptionist")
    client.post("/logout")
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    client = login("manager")
    conn.execute("UPDATE app_user SET is_active = false")
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"


def test_unknown_page_renders_vietnamese_404(login):
    resp = login("manager").get("/khong-co-trang-nay")
    assert resp.status_code == 404 and "Không tìm thấy" in resp.text
```

Add to `tests/conftest.py`:
```python
from fastapi.testclient import TestClient

from app.seed import SEED_PASSWORD
from app.services import auth
from tests import factories


@pytest.fixture
def app(conn):
    from app.web.deps import get_conn
    from app.web.main import create_app

    application = create_app("postgresql://unused-in-tests")
    application.dependency_overrides[get_conn] = lambda: conn
    return application


def _signed_in(app, username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    return client


@pytest.fixture
def login(app, conn):
    def _login(role: str = "manager") -> TestClient:
        staff_id = None
        if role == "trainer":
            staff_id = factories.trainer(conn, "HLV Đăng Nhập")
        elif role == "receptionist":
            staff_id = factories.staff(conn, "receptionist", "Lễ Tân Đăng Nhập")
        username = f"{role}{factories.unique()}"
        auth.create_user(conn, username=username, password="matkhau123", role=role, staff_person_id=staff_id)
        client = _signed_in(app, username, "matkhau123")
        client.staff_person_id = staff_id
        return client
    return _login


@pytest.fixture
def client_as(app):
    return lambda username: _signed_in(app, username, SEED_PASSWORD)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_formatting.py tests/test_web_auth.py -v`
Expected: ImportError `No module named 'app.web'`.

- [ ] **Step 3: Write formatting, deps, templating, main, auth routes**

`app/web/__init__.py`: empty file.

`app/web/formatting.py`:
```python
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.errors import BusinessError

VN = ZoneInfo("Asia/Ho_Chi_Minh")
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
LABELS = {
    "unpaid": "Chưa thanh toán", "partial": "Thanh toán một phần", "paid": "Đã thanh toán", "overdue": "Quá hạn",
    "active": "Đang hiệu lực", "paused": "Tạm dừng", "ended": "Đã kết thúc",
    "scheduled": "Đã xếp", "cancelled": "Đã hủy", "in_progress": "Đang làm", "done": "Hoàn thành",
    "cash": "Tiền mặt", "transfer": "Chuyển khoản", "card": "Thẻ",
    "trainer": "Huấn luyện viên", "technician": "Kỹ thuật viên", "receptionist": "Lễ tân", "manager": "Quản lý",
    "class": "Lớp nhóm", "pt": "PT 1-1",
}


def label(code) -> str:
    return LABELS.get(code, code)


def format_vnd(amount) -> str:
    if amount is None:
        return ""
    return f"{int(Decimal(amount)):,}".replace(",", ".") + " ₫"


def format_date(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.astimezone(VN).date()
    return value.strftime("%d/%m/%Y")


def format_time(value: datetime) -> str:
    return value.astimezone(VN).strftime("%H:%M") if value else ""


def format_datetime(value: datetime) -> str:
    return value.astimezone(VN).strftime("%d/%m/%Y %H:%M") if value else ""


def parse_date(raw: str, field: str = "Ngày") -> date:
    text = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise BusinessError(f"{field} không hợp lệ (dd/mm/yyyy).")


def parse_optional_date(raw: str, field: str = "Ngày") -> date | None:
    return parse_date(raw, field) if (raw or "").strip() else None


def parse_time(raw: str, field: str = "Giờ") -> time:
    try:
        return datetime.strptime((raw or "").strip(), "%H:%M").time()
    except ValueError:
        raise BusinessError(f"{field} không hợp lệ (HH:MM).") from None


def local_dt(day: date, t: time) -> datetime:
    return datetime.combine(day, t, tzinfo=VN)


def parse_slot(day: str, start: str, end: str) -> tuple[datetime, datetime]:
    d = parse_date(day)
    starts = local_dt(d, parse_time(start, "Giờ bắt đầu"))
    ends = local_dt(d, parse_time(end, "Giờ kết thúc"))
    if ends <= starts:          # e.g. 23:30–00:30 ends the next day
        ends += timedelta(days=1)
    return starts, ends


def parse_int(raw: str, field: str) -> int:
    try:
        return int((raw or "").strip())
    except ValueError:
        raise BusinessError(f"{field} phải là số nguyên.") from None


def parse_money(raw: str) -> Decimal:
    text = re.sub(r"[\s.,₫đ]|VND", "", (raw or ""), flags=re.IGNORECASE)
    if not text.isdigit():
        raise BusinessError("Số tiền không hợp lệ.")
    return Decimal(text)
```

`app/web/deps.py`:
```python
from dataclasses import dataclass

from fastapi import Depends, Request

from app import db
from app.services import auth


class NotAuthenticated(Exception):
    pass


class Forbidden(Exception):
    pass


def get_conn(request: Request):
    with db.get_pool(request.app.state.database_url).connection() as conn:
        yield conn


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    role: str
    staff_person_id: int | None
    display_name: str


def current_user(request: Request, conn=Depends(get_conn)) -> CurrentUser:
    user_id = request.session.get("user_id")
    row = auth.get_user(conn, user_id) if user_id else None
    if row is None or not row["is_active"]:
        request.session.clear()
        raise NotAuthenticated()
    user = CurrentUser(id=row["id"], username=row["username"], role=row["role"],
                       staff_person_id=row["staff_person_id"], display_name=row["display_name"])
    request.state.user = user
    return user


def require_roles(*roles: str):
    def dependency(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise Forbidden()
        return user
    return dependency


MANAGER = require_roles("manager")
DESK = require_roles("manager", "receptionist")
ANY = require_roles("manager", "receptionist", "trainer")
```

`app/web/templating.py`:
```python
from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.web import formatting


def _context(request: Request) -> dict:
    flash = request.session.pop("flash", None) if "session" in request.scope else None
    return {"current_user": getattr(request.state, "user", None), "flash": flash}


templates = Jinja2Templates(directory=Path(__file__).parent / "templates", context_processors=[_context])
templates.env.filters.update(vnd=formatting.format_vnd, dmy=formatting.format_date, hm=formatting.format_time,
                             dmyhm=formatting.format_datetime, label=formatting.label)
templates.env.globals.update(WEEKDAYS=formatting.WEEKDAYS)


def render(request: Request, name: str, context: dict | None = None, status_code: int = 200):
    return templates.TemplateResponse(request, name, context or {}, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session["flash"] = {"message": message, "kind": kind}
```

`app/web/routes/__init__.py`:
```python
from app.web.routes import auth

ALL = [auth.router]
```

`app/web/routes/auth.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request

from app.services import auth
from app.web.deps import ANY, CurrentUser, get_conn
from app.web.templating import redirect, render

router = APIRouter()
HOME = {"manager": "/reports", "receptionist": "/members", "trainer": "/week"}


@router.get("/")
def home(user: CurrentUser = Depends(ANY)):
    return redirect(HOME[user.role])


@router.get("/login")
def login_form(request: Request):
    return render(request, "login.html")


@router.post("/login")
def login_submit(request: Request, username: Annotated[str, Form()] = "", password: Annotated[str, Form()] = "",
                 conn=Depends(get_conn)):
    user = auth.authenticate(conn, username, password)
    if user is None:
        return render(request, "login.html", {"error": "Sai tên đăng nhập hoặc mật khẩu.", "username": username}, 400)
    request.session.clear()
    request.session["user_id"] = user["id"]
    return redirect("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")
```

`app/web/main.py`:
```python
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app import config
from app.web import routes
from app.web.deps import Forbidden, NotAuthenticated
from app.web.templating import redirect, render


def create_app(database_url: str | None = None) -> FastAPI:
    application = FastAPI(title="Quản lý phòng gym", docs_url=None, redoc_url=None, openapi_url=None)
    application.state.database_url = database_url or config.DATABASE_URL
    # SameSite=lax blocks cross-site form posts; internal app on a trusted network.
    application.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site="lax",
                               max_age=12 * 3600)
    application.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    for router in routes.ALL:
        application.include_router(router)

    @application.exception_handler(NotAuthenticated)
    async def _not_authenticated(request: Request, exc: NotAuthenticated):
        return redirect("/login")

    @application.exception_handler(Forbidden)
    async def _forbidden(request: Request, exc: Forbidden):
        return render(request, "error.html", {"message": "Bạn không có quyền truy cập chức năng này."}, 403)

    @application.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        messages = {404: "Không tìm thấy trang hoặc dữ liệu.", 405: "Thao tác không được hỗ trợ."}
        return render(request, "error.html", {"message": messages.get(exc.status_code, str(exc.detail))},
                      exc.status_code)

    return application


app = create_app()
```

- [ ] **Step 4: Write templates and CSS**

`app/web/templates/macros.html`:
```html
{% macro field(name, label, value='', type='text', required=false) -%}
<label>{{ label }}
  <input type="{{ type }}" name="{{ name }}" value="{{ value if value is not none else '' }}"{% if required %} required{% endif %}>
</label>
{%- endmacro %}

{% macro select(name, label, options, selected=none, required=true) -%}
<label>{{ label }}
  <select name="{{ name }}"{% if required %} required{% endif %}>
    <option value="">— Chọn —</option>
    {% for value, text in options %}
    <option value="{{ value }}"{% if selected is not none and value|string == selected|string %} selected{% endif %}>{{ text }}</option>
    {% endfor %}
  </select>
</label>
{%- endmacro %}

{% macro post_button(action, text, cls='') -%}
<form method="post" action="{{ action }}" class="inline"><button class="{{ cls }}">{{ text }}</button></form>
{%- endmacro %}
```

`app/web/templates/base.html`:
```html
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}Phòng gym{% endblock %}</title>
  <link rel="stylesheet" href="/static/app.css">
</head>
<body>
<header>
  <strong>Phòng gym</strong>
  {% if current_user %}
  <nav>
    {% if current_user.role in ('manager', 'receptionist') %}
      <a href="/members">Hội viên</a>
      <a href="/invoices">Hóa đơn</a>
      <a href="/debtors">Nợ phí</a>
      <a href="/sessions/new-pt">Đặt PT</a>
      <a href="/maintenance">Bảo trì</a>
      <a href="/rooms">Phòng</a>
      <a href="/packages">Gói tập</a>
    {% endif %}
    {% if current_user.role == 'manager' %}
      <a href="/staff">Nhân viên</a>
      <a href="/sessions/new-class">Xếp lớp</a>
      <a href="/reports">Báo cáo</a>
    {% endif %}
    <a href="/week">Lịch tuần</a>
  </nav>
  <form method="post" action="/logout" class="inline user">
    <span>{{ current_user.display_name }} ({{ current_user.role|label }})</span>
    <button>Đăng xuất</button>
  </form>
  {% endif %}
</header>
<main>
  {% if flash %}<p class="flash {{ flash.kind }}" role="status">{{ flash.message }}</p>{% endif %}
  {% if error %}<p class="error" role="alert">{{ error }}</p>{% endif %}
  {% block content %}{% endblock %}
</main>
</body>
</html>
```

`app/web/templates/login.html`:
```html
{% extends "base.html" %}
{% block title %}Đăng nhập{% endblock %}
{% block content %}
<h1>Đăng nhập</h1>
<form method="post" action="/login" class="card narrow">
  <label>Tên đăng nhập<input name="username" value="{{ username or '' }}" required autofocus></label>
  <label>Mật khẩu<input type="password" name="password" required></label>
  <button>Đăng nhập</button>
</form>
{% endblock %}
```

`app/web/templates/error.html`:
```html
{% extends "base.html" %}
{% block title %}Lỗi{% endblock %}
{% block content %}
<h1>Không thực hiện được</h1>
<p class="error">{{ message }}</p>
<p><a href="/">Về trang chủ</a></p>
{% endblock %}
```

`app/web/static/app.css`:
```css
:root { font-family: system-ui, sans-serif; color: #1f2933; background: #f5f7fa; }
body { margin: 0; }
header { display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; padding: .75rem 1.5rem; background: #102a43; color: #fff; }
header nav a { color: #d9e2ec; margin-right: .75rem; text-decoration: none; }
header .user { margin-left: auto; }
main { padding: 1.5rem; max-width: 1150px; margin: 0 auto; }
h1 { margin-top: 0; }
.card { background: #fff; border: 1px solid #d9e2ec; border-radius: 8px; padding: 1rem; margin-bottom: 1rem; }
.narrow { max-width: 360px; }
label { display: block; margin-bottom: .75rem; font-weight: 600; }
input, select, textarea { display: block; width: 100%; max-width: 420px; padding: .4rem; margin-top: .25rem; font: inherit; }
.row { display: flex; flex-wrap: wrap; gap: .75rem; align-items: end; }
.row label { margin-bottom: 0; }
button, .button { display: inline-block; padding: .45rem .9rem; border: 0; border-radius: 6px; background: #2680c2; color: #fff; cursor: pointer; text-decoration: none; font: inherit; }
button.danger { background: #c62828; }
form.inline { display: inline; }
table { width: 100%; border-collapse: collapse; background: #fff; margin-bottom: 1rem; }
th, td { text-align: left; padding: .5rem; border-bottom: 1px solid #e4e7eb; vertical-align: top; }
dl.card { display: grid; grid-template-columns: max-content 1fr; gap: .4rem 1rem; }
dt { font-weight: 600; }
dd { margin: 0; }
.flash { padding: .75rem 1rem; border-radius: 6px; background: #e3f9e5; }
.flash.error, .error { padding: .75rem 1rem; border-radius: 6px; background: #ffe3e3; color: #8a041a; }
.tag { font-size: .8rem; padding: .1rem .4rem; border-radius: 4px; background: #e4e7eb; }
.week { display: grid; grid-template-columns: repeat(7, minmax(140px, 1fr)); gap: .5rem; overflow-x: auto; }
.week .day { background: #fff; border: 1px solid #d9e2ec; border-radius: 6px; padding: .5rem; min-height: 140px; }
.week .slot { display: block; padding: .3rem; margin-top: .4rem; border-radius: 4px; background: #dceefb; color: #102a43; text-decoration: none; font-size: .85rem; }
.week .slot.pt { background: #fff3c4; }
```

- [ ] **Step 5: Write the CLI**

`app/cli.py`:
```python
import argparse
import getpass
import sys
from datetime import date

from app import db
from app.errors import BusinessError
from app.migrate import migrate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply pending SQL migrations")
    user = sub.add_parser("create-user", help="create a login account")
    user.add_argument("username")
    user.add_argument("--role", required=True, choices=["manager", "receptionist", "trainer"])
    user.add_argument("--staff-id", type=int, help="person id of the staff member (required for trainers)")
    seed_cmd = sub.add_parser("seed", help="load sample data into an empty database")
    seed_cmd.add_argument("--today", type=date.fromisoformat, default=None)
    billing_cmd = sub.add_parser("billing", help="create this period's invoices (safe to re-run)")
    billing_cmd.add_argument("--as-of", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    with db.connect() as conn:
        try:
            if args.command == "migrate":
                print("Applied:", migrate(conn) or "nothing")
            elif args.command == "create-user":
                from app.services import auth
                password = getpass.getpass("Mật khẩu: ")
                user_id = auth.create_user(conn, username=args.username, password=password, role=args.role,
                                           staff_person_id=args.staff_id)
                print(f"Created user #{user_id}")
            elif args.command == "seed":
                from app.seed import SEED_PASSWORD, seed
                from app.services import clock
                if conn.execute("SELECT count(*) AS n FROM person").fetchone()["n"]:
                    print("Database already has data; refusing to seed.", file=sys.stderr)
                    return 1
                seed(conn, args.today or clock.today(conn))
                print(f"Seeded. Logins: quanly / letan / hlv.minh / hlv.lan — password {SEED_PASSWORD}")
            elif args.command == "billing":
                from app.services import billing
                print(f"Created {billing.run_billing(conn, args.as_of)} invoice(s)")
            conn.commit()
        except BusinessError as exc:
            conn.rollback()
            print(f"Lỗi: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_formatting.py tests/test_web_auth.py -v`
Expected: all pass. `test_home_redirects_by_role` only checks the `Location` header, so the target pages can still be missing.

- [ ] **Step 7: Commit**

```bash
git add app tests
git commit -m "feat: web foundation with login, role guards, Vietnamese formatting and CLI"
```

---

### Task 9: Member and staff screens (F1)

**Files:**
- Create: `app/web/routes/members.py`, `app/web/routes/staff.py`
- Create: `app/web/templates/members/list.html`, `members/form.html`, `members/detail.html`, `staff/list.html`, `staff/form.html`
- Modify: `app/web/routes/__init__.py`
- Test: `tests/test_web_people.py`

**Interfaces:**
- Consumes: `people.*`, `packages.list_subscriptions`, `packages.list_packages`, `billing.list_invoices`, `scheduling.member_sessions`, `clock.today` (Tasks 2–7); `DESK`, `MANAGER`, `render/redirect/flash`, `parse_optional_date`, macros (Task 8).
- Produces routes:
  - `GET /members?q=` (DESK), `GET|POST /members/new`, `GET /members/{id}`, `GET|POST /members/{id}/edit`, `POST /people/{id}/make-member`
  - `GET /staff`, `GET|POST /staff/new`, `POST /people/{id}/make-staff`, `GET|POST /staff/{id}/edit` (all MANAGER)
  - `members/detail.html` shows a subscribe form posting to `/members/{id}/subscriptions` and buttons posting to `/subscriptions/{id}/pause|resume|end`. Those routes are built in Task 10.

- [ ] **Step 1: Write the failing tests**

`tests/test_web_people.py`:
```python
from app.services import people
from tests import factories as f


def test_receptionist_creates_and_finds_a_member(login, conn):
    client = login("receptionist")
    resp = client.post("/members/new", data={"full_name": "Nguyễn Văn An", "phone": "0901 234 567",
                                             "email": "", "date_of_birth": "15/05/1995"}, follow_redirects=False)
    assert resp.status_code == 303
    member_id = int(resp.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/members/{member_id}").text
    assert "Nguyễn Văn An" in page and "0901234567" in page and "15/05/1995" in page and "Đã tạo hội viên" in page
    assert "Nguyễn Văn An" in client.get("/members", params={"q": "nguyen van"}).text


def test_invalid_input_is_shown_in_the_form(login):
    resp = login("receptionist").post("/members/new", data={"full_name": "X", "phone": "123"})
    assert resp.status_code == 400 and "Số điện thoại không hợp lệ" in resp.text and 'value="X"' in resp.text


def test_existing_staff_phone_offers_to_reuse_the_person(login, conn):
    lan = people.create_staff(conn, full_name="Trần Thị Lan", phone="0900000003", staff_type="trainer")
    client = login("receptionist")
    resp = client.post("/members/new", data={"full_name": "Lan", "phone": "0900000003"})
    assert resp.status_code == 400 and f"/people/{lan}/make-member" in resp.text
    resp = client.post(f"/people/{lan}/make-member", follow_redirects=False)
    assert resp.headers["location"] == f"/members/{lan}"
    assert people.get_person(conn, lan)["is_member"] is True


def test_edit_member(login, conn):
    mid = f.member(conn, "Cũ")
    client = login("receptionist")
    resp = client.post(f"/members/{mid}/edit", data={"full_name": "Mới", "phone": "0912345678", "email": "moi@gym.vn",
                                                     "date_of_birth": ""}, follow_redirects=False)
    assert resp.status_code == 303
    assert people.get_person(conn, mid)["full_name"] == "Mới"


def test_manager_creates_staff_and_assigns_type(login, conn):
    client = login("manager")
    resp = client.post("/staff/new", data={"full_name": "Nguyễn Văn Minh", "phone": "0900000002", "email": "",
                                           "staff_type": "trainer", "specialty": "Yoga"}, follow_redirects=False)
    assert resp.status_code == 303
    [minh] = [s for s in people.list_staff(conn, "trainer") if s["full_name"] == "Nguyễn Văn Minh"]
    assert minh["specialty"] == "Yoga"
    client.post(f"/staff/{minh['id']}/edit", data={"staff_type": "technician", "specialty": ""})
    assert people.get_person(conn, minh["id"])["staff_type"] == "technician"
    assert "Nguyễn Văn Minh" in client.get("/staff").text


def test_existing_member_phone_offers_make_staff(login, conn):
    mid = f.member(conn, "Bùi Văn Em")
    phone = people.get_person(conn, mid)["phone"]
    client = login("manager")
    resp = client.post("/staff/new", data={"full_name": "Em", "phone": phone, "staff_type": "receptionist"})
    assert resp.status_code == 400 and f"/people/{mid}/make-staff" in resp.text
    client.post(f"/people/{mid}/make-staff", data={"staff_type": "receptionist", "specialty": ""})
    assert people.get_person(conn, mid)["staff_type"] == "receptionist"


def test_staff_pages_are_manager_only(login):
    assert login("receptionist").get("/staff").status_code == 403
    assert login("trainer").get("/members").status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_web_people.py -v`
Expected: FAIL. Responses are 404 because the routes don't exist.

- [ ] **Step 3: Write routes**

`app/web/routes/members.py`:
```python
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import billing, clock, packages, people, scheduling
from app.web.deps import DESK, CurrentUser, get_conn
from app.web.formatting import VN, parse_optional_date
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _member_or_404(conn, member_id: int) -> dict:
    person = people.get_person(conn, member_id)
    if person is None or not person["is_member"]:
        raise HTTPException(404)
    return person


@router.get("/members")
def member_list(request: Request, q: str = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "members/list.html", {"q": q, "rows": people.search_people(conn, q)})


@router.get("/members/new")
def member_new(request: Request, user: CurrentUser = Depends(DESK)):
    return render(request, "members/form.html", {"form": {}, "action": "/members/new", "heading": "Thêm hội viên"})


@router.post("/members/new")
def member_create(request: Request, full_name: Text = "", phone: Text = "", email: Text = "",
                  date_of_birth: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {"full_name": full_name, "phone": phone, "email": email, "date_of_birth": date_of_birth}
    ctx = {"form": form, "action": "/members/new", "heading": "Thêm hội viên"}
    try:
        existing = people.find_by_phone(conn, phone)
        if existing is not None and not existing["is_member"]:
            ctx.update(existing=existing,
                       error=f"Số điện thoại này đã thuộc về {existing['full_name']}. "
                             "Hãy đăng ký người này làm hội viên thay vì tạo hồ sơ mới.")
            return render(request, "members/form.html", ctx, 400)
        member_id = people.create_member(conn, full_name=full_name, phone=phone, email=email,
                                         date_of_birth=parse_optional_date(date_of_birth, "Ngày sinh"))
    except BusinessError as exc:
        ctx["error"] = str(exc)
        return render(request, "members/form.html", ctx, 400)
    flash(request, "Đã tạo hội viên.")
    return redirect(f"/members/{member_id}")


@router.post("/people/{person_id}/make-member")
def make_member(request: Request, person_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        people.make_member(conn, person_id)
    except BusinessError as exc:
        flash(request, str(exc), "error")
        return redirect("/members")
    flash(request, "Đã đăng ký làm hội viên, dùng lại thông tin cá nhân sẵn có.")
    return redirect(f"/members/{person_id}")


@router.get("/members/{member_id}")
def member_detail(request: Request, member_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    person = _member_or_404(conn, member_id)
    return render(request, "members/detail.html", {
        "person": person,
        "subscriptions": packages.list_subscriptions(conn, member_id),
        "invoices": billing.list_invoices(conn, member_id=member_id),
        "upcoming": scheduling.member_sessions(conn, member_id, datetime.now(VN)),
        "package_options": [(p["id"], f"{p['name']} — {p['cycle_months']} tháng")
                            for p in packages.list_packages(conn, active_only=True)],
        "today": clock.today(conn).isoformat(),
    })


@router.get("/members/{member_id}/edit")
def member_edit(request: Request, member_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    person = _member_or_404(conn, member_id)
    form = dict(person, date_of_birth=person["date_of_birth"].isoformat() if person["date_of_birth"] else "")
    return render(request, "members/form.html",
                  {"form": form, "action": f"/members/{member_id}/edit", "heading": "Sửa hội viên"})


@router.post("/members/{member_id}/edit")
def member_update(request: Request, member_id: int, full_name: Text = "", phone: Text = "", email: Text = "",
                  date_of_birth: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    _member_or_404(conn, member_id)
    form = {"full_name": full_name, "phone": phone, "email": email, "date_of_birth": date_of_birth}
    try:
        people.update_person(conn, member_id, full_name=full_name, phone=phone, email=email,
                             date_of_birth=parse_optional_date(date_of_birth, "Ngày sinh"))
    except BusinessError as exc:
        return render(request, "members/form.html", {"form": form, "action": f"/members/{member_id}/edit",
                                                     "heading": "Sửa hội viên", "error": str(exc)}, 400)
    flash(request, "Đã lưu thay đổi.")
    return redirect(f"/members/{member_id}")
```

`app/web/routes/staff.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import people
from app.web.deps import MANAGER, CurrentUser, get_conn
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
TYPE_OPTIONS = [("trainer", "Huấn luyện viên"), ("technician", "Kỹ thuật viên"), ("receptionist", "Lễ tân")]


@router.get("/staff")
def staff_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    return render(request, "staff/list.html", {"rows": people.list_staff(conn)})


@router.get("/staff/new")
def staff_new(request: Request, user: CurrentUser = Depends(MANAGER)):
    return render(request, "staff/form.html", {"form": {}, "types": TYPE_OPTIONS})


@router.post("/staff/new")
def staff_create(request: Request, full_name: Text = "", phone: Text = "", email: Text = "", staff_type: Text = "",
                 specialty: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    form = {"full_name": full_name, "phone": phone, "email": email, "staff_type": staff_type, "specialty": specialty}
    ctx = {"form": form, "types": TYPE_OPTIONS}
    try:
        existing = people.find_by_phone(conn, phone)
        if existing is not None and existing["staff_type"] is None:
            ctx.update(existing=existing,
                       error=f"Số điện thoại này đã thuộc về {existing['full_name']}. "
                             "Hãy thêm vai trò nhân viên cho người này thay vì tạo hồ sơ mới.")
            return render(request, "staff/form.html", ctx, 400)
        people.create_staff(conn, full_name=full_name, phone=phone, email=email, staff_type=staff_type,
                            specialty=specialty)
    except BusinessError as exc:
        ctx["error"] = str(exc)
        return render(request, "staff/form.html", ctx, 400)
    flash(request, "Đã tạo nhân viên.")
    return redirect("/staff")


@router.post("/people/{person_id}/make-staff")
def make_staff(request: Request, person_id: int, staff_type: Text = "", specialty: Text = "",
               conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        people.make_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
        flash(request, "Đã thêm vai trò nhân viên, dùng lại thông tin cá nhân sẵn có.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/staff")


@router.get("/staff/{person_id}/edit")
def staff_edit(request: Request, person_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    person = people.get_person(conn, person_id)
    if person is None or person["staff_type"] is None:
        raise HTTPException(404)
    return render(request, "staff/form.html", {"form": person, "types": TYPE_OPTIONS, "editing": True})


@router.post("/staff/{person_id}/edit")
def staff_update(request: Request, person_id: int, staff_type: Text = "", specialty: Text = "",
                 conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        people.update_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
        flash(request, "Đã cập nhật loại nhân viên.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/staff")
```

`app/web/routes/__init__.py`:
```python
from app.web.routes import auth, members, staff

ALL = [auth.router, members.router, staff.router]
```

- [ ] **Step 4: Write templates**

`app/web/templates/members/list.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Hội viên{% endblock %}
{% block content %}
<h1>Hội viên</h1>
<form method="get" action="/members" class="row card">
  <label>Tìm theo tên, số điện thoại hoặc email<input name="q" value="{{ q }}"></label>
  <button>Tìm</button>
  <a class="button" href="/members/new">+ Hội viên mới</a>
</form>
<table>
  <thead><tr><th>Họ tên</th><th>Điện thoại</th><th>Email</th><th>Vai trò</th><th></th></tr></thead>
  <tbody>
  {% for p in rows %}
    <tr>
      <td>{% if p.is_member %}<a href="/members/{{ p.id }}">{{ p.full_name }}</a>{% else %}{{ p.full_name }}{% endif %}</td>
      <td>{{ p.phone }}</td>
      <td>{{ p.email or '' }}</td>
      <td>{% if p.is_member %}Hội viên{% endif %}{% if p.is_member and p.staff_type %}, {% endif %}{% if p.staff_type %}{{ p.staff_type|label }}{% endif %}</td>
      <td>{% if not p.is_member %}{{ m.post_button('/people/' ~ p.id ~ '/make-member', 'Đăng ký làm hội viên') }}{% endif %}</td>
    </tr>
  {% else %}
    <tr><td colspan="5">Không tìm thấy ai.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/members/form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}{{ heading }}{% endblock %}
{% block content %}
<h1>{{ heading }}</h1>
{% if existing %}
<div class="card">
  <p>Đã có hồ sơ: <strong>{{ existing.full_name }}</strong> ({{ existing.phone }}).</p>
  {{ m.post_button('/people/' ~ existing.id ~ '/make-member', 'Đăng ký ' ~ existing.full_name ~ ' làm hội viên') }}
</div>
{% endif %}
<form method="post" action="{{ action }}" class="card">
  {{ m.field('full_name', 'Họ tên', form.full_name, required=true) }}
  {{ m.field('phone', 'Số điện thoại', form.phone, required=true) }}
  {{ m.field('email', 'Email', form.email) }}
  {{ m.field('date_of_birth', 'Ngày sinh', form.date_of_birth, type='date') }}
  <button>Lưu</button>
</form>
{% endblock %}
```

`app/web/templates/members/detail.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}{{ person.full_name }}{% endblock %}
{% block content %}
<h1>{{ person.full_name }}</h1>
<dl class="card">
  <dt>Điện thoại</dt><dd>{{ person.phone }}</dd>
  <dt>Email</dt><dd>{{ person.email or '—' }}</dd>
  <dt>Ngày sinh</dt><dd>{{ person.date_of_birth|dmy or '—' }}</dd>
  {% if person.staff_type %}<dt>Nhân viên</dt><dd>{{ person.staff_type|label }}</dd>{% endif %}
</dl>
<p><a href="/members/{{ person.id }}/edit">Sửa thông tin</a></p>

<h2>Gói tập</h2>
<table>
  <thead><tr><th>Gói</th><th>Bắt đầu</th><th>Kỳ hiện tại</th><th>Trạng thái</th><th></th></tr></thead>
  <tbody>
  {% for s in subscriptions %}
    <tr>
      <td>{{ s.package_name }}</td>
      <td>{{ s.start_date|dmy }}</td>
      <td>{% if s.status != 'ended' %}{{ s.current_period_start|dmy }} – {{ s.current_period_end|dmy }}{% endif %}</td>
      <td>{{ s.status|label }}{% if s.ended_on %} ({{ s.ended_on|dmy }}){% endif %}</td>
      <td>
        {% if s.status == 'active' %}{{ m.post_button('/subscriptions/' ~ s.id ~ '/pause', 'Tạm dừng') }}{% endif %}
        {% if s.status == 'paused' %}{{ m.post_button('/subscriptions/' ~ s.id ~ '/resume', 'Tiếp tục') }}{% endif %}
        {% if s.status != 'ended' %}{{ m.post_button('/subscriptions/' ~ s.id ~ '/end', 'Kết thúc', 'danger') }}{% endif %}
      </td>
    </tr>
  {% else %}
    <tr><td colspan="5">Chưa có gói tập.</td></tr>
  {% endfor %}
  </tbody>
</table>
<form method="post" action="/members/{{ person.id }}/subscriptions" class="row card">
  {{ m.select('package_id', 'Bán gói', package_options) }}
  {{ m.field('start_date', 'Ngày bắt đầu', today, type='date', required=true) }}
  <button>Đăng ký gói</button>
</form>

<h2>Hóa đơn</h2>
<table>
  <thead><tr><th>#</th><th>Kỳ</th><th>Số tiền</th><th>Đã trả</th><th>Hạn</th><th>Trạng thái</th></tr></thead>
  <tbody>
  {% for i in invoices %}
    <tr>
      <td><a href="/invoices/{{ i.id }}">{{ i.id }}</a></td>
      <td>{{ i.period_start|dmy }} – {{ i.period_end|dmy }}</td>
      <td>{{ i.amount|vnd }}</td>
      <td>{{ i.paid_amount|vnd }}</td>
      <td>{{ i.due_date|dmy }}</td>
      <td>{{ i.status|label }}</td>
    </tr>
  {% else %}
    <tr><td colspan="6">Chưa có hóa đơn.</td></tr>
  {% endfor %}
  </tbody>
</table>

<h2>Lịch sắp tới</h2>
<ul>
  {% for s in upcoming %}
  <li><a href="/sessions/{{ s.id }}">{{ s.starts_at|dmy }} {{ s.starts_at|hm }}–{{ s.ends_at|hm }} · {{ s.title }}</a> · {{ s.trainer_name }} · {{ s.room_name }}</li>
  {% else %}
  <li>Không có lịch.</li>
  {% endfor %}
</ul>
{% endblock %}
```

`app/web/templates/staff/list.html`:
```html
{% extends "base.html" %}
{% block title %}Nhân viên{% endblock %}
{% block content %}
<h1>Nhân viên</h1>
<p><a class="button" href="/staff/new">+ Nhân viên mới</a></p>
<table>
  <thead><tr><th>Họ tên</th><th>Điện thoại</th><th>Loại</th><th>Chuyên môn</th><th>Hội viên?</th><th></th></tr></thead>
  <tbody>
  {% for s in rows %}
    <tr>
      <td>{{ s.full_name }}</td><td>{{ s.phone }}</td><td>{{ s.staff_type|label }}</td>
      <td>{{ s.specialty or '' }}</td><td>{{ 'Có' if s.is_member else '' }}</td>
      <td><a href="/staff/{{ s.id }}/edit">Đổi loại</a></td>
    </tr>
  {% else %}
    <tr><td colspan="6">Chưa có nhân viên.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/staff/form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Nhân viên{% endblock %}
{% block content %}
{% if editing %}
<h1>Đổi loại nhân viên: {{ form.full_name }}</h1>
<form method="post" action="/staff/{{ form.id }}/edit" class="card">
  {{ m.select('staff_type', 'Loại nhân viên', types, form.staff_type) }}
  {{ m.field('specialty', 'Chuyên môn (chỉ cho HLV)', form.specialty) }}
  <button>Lưu</button>
</form>
{% else %}
<h1>Thêm nhân viên</h1>
{% if existing %}
<form method="post" action="/people/{{ existing.id }}/make-staff" class="card">
  <p>Đã có hồ sơ: <strong>{{ existing.full_name }}</strong> ({{ existing.phone }}).</p>
  <input type="hidden" name="staff_type" value="{{ form.staff_type }}">
  <input type="hidden" name="specialty" value="{{ form.specialty }}">
  <button>Thêm vai trò {{ form.staff_type|label }} cho {{ existing.full_name }}</button>
</form>
{% endif %}
<form method="post" action="/staff/new" class="card">
  {{ m.field('full_name', 'Họ tên', form.full_name, required=true) }}
  {{ m.field('phone', 'Số điện thoại', form.phone, required=true) }}
  {{ m.field('email', 'Email', form.email) }}
  {{ m.select('staff_type', 'Loại nhân viên', types, form.staff_type) }}
  {{ m.field('specialty', 'Chuyên môn (chỉ cho HLV)', form.specialty) }}
  <button>Lưu</button>
</form>
{% endif %}
{% endblock %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_web_people.py -v`
Expected: all pass. The subscribe form on the member page posts to a route that arrives in Task 10. These tests don't submit it.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: member and staff screens with person reuse (F1)"
```

---

### Task 10: Package, subscription and billing screens (F2, F3)

**Files:**
- Create: `app/web/routes/packages.py`, `app/web/routes/billing.py`
- Create: `app/web/templates/packages/list.html`, `packages/form.html`, `invoices/list.html`, `invoices/detail.html`, `debtors.html`
- Modify: `app/web/routes/__init__.py`
- Test: `tests/test_web_billing.py`

**Interfaces:**
- Consumes: `packages.*`, `billing.*`, `parse_money`, `parse_int`, `parse_date` (Tasks 3, 4, 8).
- Produces routes:
  - `GET /packages` (DESK), `GET|POST /packages/new` (MANAGER), `GET|POST /packages/{id}/edit` (MANAGER)
  - `POST /members/{id}/subscriptions` (DESK; fields `package_id`, `start_date`), `POST /subscriptions/{id}/{action}` with action ∈ {pause, resume, end} (DESK)
  - `GET /invoices?status=` (DESK), `GET /invoices/{id}` (DESK), `POST /invoices/{id}/payments` (DESK; fields `amount`, `method`, `note`), `POST /billing/run` (MANAGER), `GET /debtors` (DESK)

- [ ] **Step 1: Write the failing tests**

`tests/test_web_billing.py`:
```python
from datetime import date

from app.services import billing, packages
from tests import factories as f


def test_manager_manages_packages_receptionist_cannot(login, conn):
    manager = login("manager")
    resp = manager.post("/packages/new", data={"name": "Cơ bản", "price": "500.000", "cycle_months": "1"},
                        follow_redirects=False)
    assert resp.status_code == 303
    [pkg] = packages.list_packages(conn)
    assert pkg["price"] == 500000
    bad = manager.post("/packages/new", data={"name": "Lỗi", "price": "0", "cycle_months": "1"})
    assert bad.status_code == 400 and "Giá gói phải lớn hơn 0" in bad.text
    desk = login("receptionist")
    assert "500.000 ₫" in desk.get("/packages").text
    assert desk.get("/packages/new").status_code == 403
    assert desk.post(f"/packages/{pkg['id']}/edit", data={"name": "X", "price": "1", "is_active": "on"}).status_code == 403


def test_sell_package_then_collect_payments(login, conn):
    f.set_today(conn, date(2026, 11, 4))
    member = f.member(conn, "Vũ Văn Cường")
    pkg = f.package(conn, price=500000)
    client = login("receptionist")
    page = client.post(f"/members/{member}/subscriptions", data={"package_id": str(pkg), "start_date": "2026-11-04"}).text
    assert "Đã đăng ký gói" in page and "Chưa thanh toán" in page
    [invoice] = billing.list_invoices(conn, member_id=member)
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "200.000", "method": "cash", "note": ""}).text
    assert "Đã ghi nhận thanh toán" in page and "Thanh toán một phần" in page
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "400000", "method": "card"}).text
    assert "vượt quá số còn nợ 300.000 ₫" in page
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "300000", "method": "transfer"}).text
    assert "Đã thanh toán" in page and "Chuyển khoản" in page


def test_subscription_actions(login, conn):
    f.set_today(conn, date(2026, 11, 4))
    member = f.member(conn)
    sub = f.subscription(conn, start=date(2026, 11, 1), member=member)
    client = login("receptionist")
    assert "Tạm dừng" in client.post(f"/subscriptions/{sub}/pause").text
    assert packages.get_subscription(conn, sub)["status"] == "paused"
    client.post(f"/subscriptions/{sub}/resume")
    client.post(f"/subscriptions/{sub}/end")
    assert packages.get_subscription(conn, sub)["status"] == "ended"
    assert "Chỉ tiếp tục" in client.post(f"/subscriptions/{sub}/resume").text


def test_billing_run_and_debtors(login, conn):
    f.set_today(conn, date(2026, 11, 20))
    member = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=member)
    manager = login("manager")
    assert "Đã lập 1 hóa đơn mới" in manager.post("/billing/run").text
    assert "Đã lập 0 hóa đơn mới" in manager.post("/billing/run").text
    debtors = manager.get("/debtors").text
    # October invoice (due 08/10) + November invoice (due 08/11), both unpaid on 20/11: 1.000.000 ₫, 43 days
    assert "Hoàng Thị Bình" in debtors and "1.000.000 ₫" in debtors and "<td>43</td>" in debtors
    assert "Quá hạn" in manager.get("/invoices", params={"status": "overdue"}).text
    assert login("receptionist").post("/billing/run").status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_web_billing.py -v`
Expected: FAIL with 404s.

- [ ] **Step 3: Write routes**

`app/web/routes/packages.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import packages
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_date, parse_int, parse_money
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
CYCLE_OPTIONS = [(1, "1 tháng"), (3, "3 tháng"), (12, "12 tháng")]


@router.get("/packages")
def package_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "packages/list.html", {"rows": packages.list_packages(conn)})


@router.get("/packages/new")
def package_new(request: Request, user: CurrentUser = Depends(MANAGER)):
    return render(request, "packages/form.html", {"form": {"is_active": True}, "cycles": CYCLE_OPTIONS})


@router.post("/packages/new")
def package_create(request: Request, name: Text = "", price: Text = "", cycle_months: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    form = {"name": name, "price": price, "cycle_months": cycle_months, "is_active": True}
    try:
        packages.create_package(conn, name=name, price=parse_money(price),
                                cycle_months=parse_int(cycle_months, "Chu kỳ"))
    except BusinessError as exc:
        return render(request, "packages/form.html", {"form": form, "cycles": CYCLE_OPTIONS, "error": str(exc)}, 400)
    flash(request, "Đã tạo gói tập.")
    return redirect("/packages")


@router.get("/packages/{package_id}/edit")
def package_edit(request: Request, package_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    pkg = packages.get_package(conn, package_id)
    if pkg is None:
        raise HTTPException(404)
    return render(request, "packages/form.html", {"form": dict(pkg, price=int(pkg["price"])), "cycles": CYCLE_OPTIONS})


@router.post("/packages/{package_id}/edit")
def package_update(request: Request, package_id: int, name: Text = "", price: Text = "", is_active: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        packages.update_package(conn, package_id, name=name, price=parse_money(price), is_active=is_active == "on")
    except BusinessError as exc:
        flash(request, str(exc), "error")
        return redirect(f"/packages/{package_id}/edit")
    flash(request, "Đã lưu gói tập. Hóa đơn đã lập giữ nguyên số tiền cũ.")
    return redirect("/packages")


@router.post("/members/{member_id}/subscriptions")
def subscribe(request: Request, member_id: int, package_id: Text = "", start_date: Text = "",
              conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        packages.subscribe(conn, member_id=member_id, package_id=parse_int(package_id, "Gói tập"),
                           start_date=parse_date(start_date, "Ngày bắt đầu"))
        flash(request, "Đã đăng ký gói và lập hóa đơn kỳ đầu.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/members/{member_id}")


@router.post("/subscriptions/{subscription_id}/{action}")
def subscription_action(request: Request, subscription_id: int, action: str, conn=Depends(get_conn),
                        user: CurrentUser = Depends(DESK)):
    handlers = {"pause": (packages.pause_subscription, "Đã tạm dừng gói."),
                "resume": (packages.resume_subscription, "Đã tiếp tục gói."),
                "end": (packages.end_subscription, "Đã kết thúc gói.")}
    sub = packages.get_subscription(conn, subscription_id)
    if sub is None or action not in handlers:
        raise HTTPException(404)
    handler, message = handlers[action]
    try:
        handler(conn, subscription_id)
        flash(request, message)
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/members/{sub['member_id']}")
```

`app/web/routes/billing.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import billing
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_money
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
METHOD_OPTIONS = [("cash", "Tiền mặt"), ("transfer", "Chuyển khoản"), ("card", "Thẻ")]
STATUS_OPTIONS = [("unpaid", "Chưa thanh toán"), ("partial", "Thanh toán một phần"),
                  ("paid", "Đã thanh toán"), ("overdue", "Quá hạn")]


@router.get("/invoices")
def invoice_list(request: Request, status: str = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "invoices/list.html", {"rows": billing.list_invoices(conn, status=status or None),
                                                  "status": status, "statuses": STATUS_OPTIONS})


@router.get("/invoices/{invoice_id}")
def invoice_detail(request: Request, invoice_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    invoice = billing.get_invoice(conn, invoice_id)
    if invoice is None:
        raise HTTPException(404)
    return render(request, "invoices/detail.html", {"invoice": invoice, "methods": METHOD_OPTIONS,
                                                    "payments": billing.list_payments(conn, invoice_id)})


@router.post("/invoices/{invoice_id}/payments")
def record_payment(request: Request, invoice_id: int, amount: Text = "", method: Text = "", note: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        billing.record_payment(conn, invoice_id=invoice_id, amount=parse_money(amount), method=method,
                               recorded_by=user.id, note=note)
        flash(request, "Đã ghi nhận thanh toán.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/billing/run")
def run_billing(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    created = billing.run_billing(conn)
    flash(request, f"Đã lập {created} hóa đơn mới.")
    return redirect("/invoices")


@router.get("/debtors")
def debtors(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "debtors.html", {"rows": billing.list_debtors(conn)})
```

`app/web/routes/__init__.py`:
```python
from app.web.routes import auth, billing, members, packages, staff

ALL = [auth.router, members.router, staff.router, packages.router, billing.router]
```

- [ ] **Step 4: Write templates**

`app/web/templates/packages/list.html`:
```html
{% extends "base.html" %}
{% block title %}Gói tập{% endblock %}
{% block content %}
<h1>Gói tập</h1>
{% if current_user.role == 'manager' %}<p><a class="button" href="/packages/new">+ Gói mới</a></p>{% endif %}
<table>
  <thead><tr><th>Tên</th><th>Giá</th><th>Chu kỳ</th><th>Đang bán</th><th></th></tr></thead>
  <tbody>
  {% for p in rows %}
    <tr>
      <td>{{ p.name }}</td><td>{{ p.price|vnd }}</td><td>{{ p.cycle_months }} tháng</td>
      <td>{{ 'Có' if p.is_active else 'Ngừng bán' }}</td>
      <td>{% if current_user.role == 'manager' %}<a href="/packages/{{ p.id }}/edit">Sửa</a>{% endif %}</td>
    </tr>
  {% else %}
    <tr><td colspan="5">Chưa có gói tập.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/packages/form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Gói tập{% endblock %}
{% block content %}
{% if form.id %}
<h1>Sửa gói: {{ form.name }}</h1>
<form method="post" action="/packages/{{ form.id }}/edit" class="card">
  {{ m.field('name', 'Tên gói', form.name, required=true) }}
  {{ m.field('price', 'Giá (VND)', form.price, required=true) }}
  <p>Chu kỳ: {{ form.cycle_months }} tháng (không đổi được; hãy tạo gói mới nếu cần).</p>
  <label><input type="checkbox" name="is_active" {% if form.is_active %}checked{% endif %} style="display:inline;width:auto"> Đang bán</label>
  <button>Lưu</button>
</form>
{% else %}
<h1>Thêm gói tập</h1>
<form method="post" action="/packages/new" class="card">
  {{ m.field('name', 'Tên gói', form.name, required=true) }}
  {{ m.field('price', 'Giá (VND)', form.price, required=true) }}
  {{ m.select('cycle_months', 'Chu kỳ thanh toán', cycles, form.cycle_months) }}
  <button>Lưu</button>
</form>
{% endif %}
{% endblock %}
```

`app/web/templates/invoices/list.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Hóa đơn{% endblock %}
{% block content %}
<h1>Hóa đơn</h1>
<form method="get" action="/invoices" class="row card">
  {{ m.select('status', 'Trạng thái', statuses, status, required=false) }}
  <button>Lọc</button>
</form>
{% if current_user.role == 'manager' %}
<form method="post" action="/billing/run" class="card">
  <p>Lập hóa đơn kỳ mới cho mọi gói đang hiệu lực đến hạn. Chạy lại nhiều lần không tạo hóa đơn trùng.</p>
  <button>Lập hóa đơn kỳ mới</button>
</form>
{% endif %}
<table>
  <thead><tr><th>#</th><th>Hội viên</th><th>Gói</th><th>Kỳ</th><th>Số tiền</th><th>Còn nợ</th><th>Hạn</th><th>Trạng thái</th></tr></thead>
  <tbody>
  {% for i in rows %}
    <tr>
      <td><a href="/invoices/{{ i.id }}">{{ i.id }}</a></td>
      <td><a href="/members/{{ i.member_id }}">{{ i.full_name }}</a></td>
      <td>{{ i.package_name }}</td>
      <td>{{ i.period_start|dmy }} – {{ i.period_end|dmy }}</td>
      <td>{{ i.amount|vnd }}</td><td>{{ i.remaining|vnd }}</td><td>{{ i.due_date|dmy }}</td>
      <td>{{ i.status|label }}</td>
    </tr>
  {% else %}
    <tr><td colspan="8">Không có hóa đơn.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/invoices/detail.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Hóa đơn #{{ invoice.id }}{% endblock %}
{% block content %}
<h1>Hóa đơn #{{ invoice.id }} — {{ invoice.status|label }}</h1>
<dl class="card">
  <dt>Hội viên</dt><dd><a href="/members/{{ invoice.member_id }}">{{ invoice.full_name }}</a></dd>
  <dt>Gói</dt><dd>{{ invoice.package_name }}</dd>
  <dt>Kỳ</dt><dd>{{ invoice.period_start|dmy }} – {{ invoice.period_end|dmy }}</dd>
  <dt>Hạn thanh toán</dt><dd>{{ invoice.due_date|dmy }}</dd>
  <dt>Số tiền</dt><dd>{{ invoice.amount|vnd }}</dd>
  <dt>Đã trả</dt><dd>{{ invoice.paid_amount|vnd }}</dd>
  <dt>Còn nợ</dt><dd>{{ invoice.remaining|vnd }}</dd>
</dl>
<h2>Các lần thanh toán</h2>
<table>
  <thead><tr><th>Thời gian</th><th>Số tiền</th><th>Hình thức</th><th>Người ghi</th><th>Ghi chú</th></tr></thead>
  <tbody>
  {% for p in payments %}
    <tr><td>{{ p.paid_at|dmyhm }}</td><td>{{ p.amount|vnd }}</td><td>{{ p.method|label }}</td>
        <td>{{ p.recorded_by_name or '' }}</td><td>{{ p.note or '' }}</td></tr>
  {% else %}
    <tr><td colspan="5">Chưa có thanh toán.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% if invoice.remaining > 0 %}
<form method="post" action="/invoices/{{ invoice.id }}/payments" class="row card">
  {{ m.field('amount', 'Số tiền', invoice.remaining|int, required=true) }}
  {{ m.select('method', 'Hình thức', methods, 'cash') }}
  {{ m.field('note', 'Ghi chú') }}
  <button>Ghi nhận thanh toán</button>
</form>
{% endif %}
{% endblock %}
```

`app/web/templates/debtors.html`:
```html
{% extends "base.html" %}
{% block title %}Nợ phí{% endblock %}
{% block content %}
<h1>Hội viên nợ phí</h1>
<table>
  <thead><tr><th>Hội viên</th><th>Điện thoại</th><th>Số tiền còn nợ</th><th>Số ngày quá hạn</th><th>Số hóa đơn</th></tr></thead>
  <tbody>
  {% for d in rows %}
    <tr><td><a href="/members/{{ d.member_id }}">{{ d.full_name }}</a></td><td>{{ d.phone }}</td>
        <td>{{ d.amount_owed|vnd }}</td><td>{{ d.days_overdue }}</td><td>{{ d.overdue_invoices }}</td></tr>
  {% else %}
    <tr><td colspan="5">Không có hội viên nợ phí.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_web_billing.py tests/test_web_people.py -v`
Expected: all pass. Make sure the debtors assertion uses `"43"`.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: package, subscription, invoice, payment and debtor screens (F2, F3)"
```

---

### Task 11: Rooms, class scheduling, session detail and maintenance screens (F4, F7)

**Files:**
- Create: `app/web/routes/rooms.py`, `app/web/routes/sessions.py`, `app/web/routes/maintenance.py`
- Create: `app/web/templates/rooms/list.html`, `rooms/detail.html`, `sessions/class_form.html`, `sessions/detail.html`, `maintenance/list.html`, `maintenance/form.html`
- Modify: `app/web/routes/__init__.py`
- Test: `tests/test_web_scheduling.py`

**Interfaces:**
- Consumes: `scheduling.*` (incl. `session_roster`), `maintenance.*`, `people.list_staff`, `parse_slot`, `parse_int`, `local_dt`, `parse_date`, `parse_time` (Tasks 5, 6, 8).
- Produces routes:
  - `GET /rooms` (DESK), `POST /rooms` (MANAGER), `GET /rooms/{id}` (DESK; shows maintenance history FR-20), `POST /rooms/{id}/edit` (MANAGER)
  - `GET /sessions/new-class` (MANAGER), `POST /sessions/classes` (MANAGER; fields `class_name, trainer_id, room_id, day, start, end, max_capacity`)
  - `GET /sessions/{id}` (ANY; trainers only for their own sessions), `POST /sessions/{id}/cancel` (DESK)
  - `GET /maintenance?room_id=` (DESK), `GET|POST /maintenance/new` (DESK; fields `room_id, technician_id, start_day, start_time, end_day, end_time, description`), `POST /maintenance/{id}/complete` (DESK)
  - In `sessions.py`, the routes `/sessions/new-class` and `/sessions/new-pt` (Task 12) **must be declared before** `/sessions/{session_id}`. Otherwise FastAPI tries `new-class` as an int and returns 422.

- [ ] **Step 1: Write the failing tests**

`tests/test_web_scheduling.py`:
```python
from datetime import date

from app.services import maintenance, scheduling
from tests import factories as f

DAY = "2026-11-03"


def class_form(trainer, room, start="18:00", end="19:00", name="Yoga tối", capacity="10", day=DAY):
    return {"class_name": name, "trainer_id": str(trainer), "room_id": str(room), "day": day,
            "start": start, "end": end, "max_capacity": capacity}


def test_manager_creates_room_and_class(login, conn):
    client = login("manager")
    assert client.post("/rooms", data={"name": "Phòng Yoga", "capacity": "20"}, follow_redirects=False).status_code == 303
    [room] = scheduling.list_rooms(conn)
    trainer = f.trainer(conn, "Nguyễn Văn Minh")
    assert "Nguyễn Văn Minh" in client.get("/sessions/new-class").text
    resp = client.post("/sessions/classes", data=class_form(trainer, room["id"]), follow_redirects=False)
    assert resp.status_code == 303
    page = client.get(resp.headers["location"]).text
    assert "Yoga tối" in page and "18:00–19:00" in page and "03/11/2026" in page and "còn 10 chỗ" in page


def test_conflicts_are_explained_and_cancel_frees_the_slot(login, conn):
    trainer, room = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn, "Phòng Yoga")
    client = login("manager")
    first = client.post("/sessions/classes", data=class_form(trainer, room), follow_redirects=False)
    session_id = int(first.headers["location"].rsplit("/", 1)[1])
    resp = client.post("/sessions/classes", data=class_form(f.trainer(conn), room, "18:30", "19:30", "Pilates"))
    assert resp.status_code == 400
    assert "Phòng Yoga đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)." in resp.text
    assert 'value="Pilates"' in resp.text                       # form keeps what was typed
    client.post(f"/sessions/{session_id}/cancel")
    again = client.post("/sessions/classes", data=class_form(f.trainer(conn), room, "18:30", "19:30", "Pilates"),
                        follow_redirects=False)
    assert again.status_code == 303


def test_bad_time_input_is_rejected_politely(login, conn):
    resp = login("manager").post("/sessions/classes", data=class_form(f.trainer(conn), f.room(conn), "18:00", "18:10"))
    assert resp.status_code == 400 and "30 đến 120 phút" in resp.text
    resp = login("manager").post("/sessions/classes", data=class_form(f.trainer(conn), f.room(conn), "25:00", "26:00"))
    assert resp.status_code == 400 and "Giờ bắt đầu không hợp lệ" in resp.text


def test_maintenance_flow_and_room_history(login, conn):
    room, tech = f.room(conn, "Phòng Tạ"), f.technician(conn, "Phạm Văn Hùng")
    desk = login("receptionist")
    resp = desk.post("/maintenance/new", data={"room_id": str(room), "technician_id": str(tech),
                                               "start_day": DAY, "start_time": "08:00", "end_day": DAY,
                                               "end_time": "12:00", "description": "Bảo dưỡng máy"},
                     follow_redirects=False)
    assert resp.status_code == 303
    [ticket] = maintenance.list_tickets(conn, room_id=room)
    blocked = login("manager").post("/sessions/classes", data=class_form(f.trainer(conn), room, "09:00", "10:00"))
    assert "Phòng Tạ đang bảo trì từ 08:00 03/11/2026 đến 12:00 03/11/2026" in blocked.text
    desk.post(f"/maintenance/{ticket['id']}/complete")
    history = desk.get(f"/rooms/{room}").text
    assert "Bảo dưỡng máy" in history and "Hoàn thành" in history and "Phạm Văn Hùng" in history


def test_trainer_sees_only_own_session_and_no_money(login, conn):
    client = login("trainer")
    own = f.klass(conn, client.staff_person_id, f.room(conn), date(2026, 11, 3), "07:00", "08:00", name="Yoga sáng")
    other = f.klass(conn, f.trainer(conn), f.room(conn), date(2026, 11, 3), "07:00", "08:00", name="Tăng cơ")
    page = client.get(f"/sessions/{own}")
    assert page.status_code == 200 and "Yoga sáng" in page.text and "₫" not in page.text and "Hủy buổi" not in page.text
    assert client.get(f"/sessions/{other}").status_code == 403
    assert client.get("/rooms").status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_web_scheduling.py -v`
Expected: FAIL with 404s.

- [ ] **Step 3: Write routes**

`app/web/routes/rooms.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import maintenance, scheduling
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_int
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


@router.get("/rooms")
def room_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "rooms/list.html", {"rows": scheduling.list_rooms(conn)})


@router.post("/rooms")
def room_create(request: Request, name: Text = "", capacity: Text = "", conn=Depends(get_conn),
                user: CurrentUser = Depends(MANAGER)):
    try:
        scheduling.create_room(conn, name=name, capacity=parse_int(capacity, "Sức chứa"))
        flash(request, "Đã tạo phòng.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/rooms")


@router.get("/rooms/{room_id}")
def room_detail(request: Request, room_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    room = scheduling.get_room(conn, room_id)
    if room is None:
        raise HTTPException(404)
    return render(request, "rooms/detail.html", {"room": room, "tickets": maintenance.list_tickets(conn, room_id=room_id)})


@router.post("/rooms/{room_id}/edit")
def room_update(request: Request, room_id: int, name: Text = "", capacity: Text = "", conn=Depends(get_conn),
                user: CurrentUser = Depends(MANAGER)):
    try:
        scheduling.update_room(conn, room_id, name=name, capacity=parse_int(capacity, "Sức chứa"))
        flash(request, "Đã lưu phòng.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/rooms/{room_id}")
```

`app/web/routes/sessions.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import people, scheduling
from app.web.deps import ANY, DESK, MANAGER, CurrentUser, Forbidden, get_conn
from app.web.formatting import parse_int, parse_slot
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _choices(conn) -> dict:
    return {"trainers": [(t["id"], t["full_name"]) for t in people.list_staff(conn, "trainer")],
            "rooms": [(r["id"], f"{r['name']} ({r['capacity']} người)") for r in scheduling.list_rooms(conn)]}


# --- declared before /sessions/{session_id} on purpose ---
@router.get("/sessions/new-class")
def class_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    return render(request, "sessions/class_form.html", {"form": {}, **_choices(conn)})


@router.post("/sessions/classes")
def class_create(request: Request, class_name: Text = "", trainer_id: Text = "", room_id: Text = "", day: Text = "",
                 start: Text = "", end: Text = "", max_capacity: Text = "", conn=Depends(get_conn),
                 user: CurrentUser = Depends(MANAGER)):
    form = {"class_name": class_name, "trainer_id": trainer_id, "room_id": room_id, "day": day, "start": start,
            "end": end, "max_capacity": max_capacity}
    try:
        starts, ends = parse_slot(day, start, end)
        session_id = scheduling.create_class(
            conn, class_name=class_name, trainer_id=parse_int(trainer_id, "HLV"), room_id=parse_int(room_id, "Phòng"),
            starts_at=starts, ends_at=ends, max_capacity=parse_int(max_capacity, "Sĩ số tối đa"))
    except BusinessError as exc:
        return render(request, "sessions/class_form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã xếp lớp.")
    return redirect(f"/sessions/{session_id}")


@router.get("/sessions/{session_id}")
def session_detail(request: Request, session_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(ANY)):
    session = scheduling.get_session(conn, session_id)
    if session is None:
        raise HTTPException(404)
    if user.role == "trainer" and session["trainer_id"] != user.staff_person_id:
        raise Forbidden()
    return render(request, "sessions/detail.html", {
        "s": session, "roster": scheduling.session_roster(conn, session_id),
        "can_manage": user.role in ("manager", "receptionist")})


@router.post("/sessions/{session_id}/cancel")
def session_cancel(request: Request, session_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        scheduling.cancel_session(conn, session_id)
        flash(request, "Đã hủy buổi; khung giờ đã được giải phóng.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{session_id}")
```

`app/web/routes/maintenance.py`:
```python
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request

from app.errors import BusinessError
from app.services import maintenance, people, scheduling
from app.web.deps import DESK, CurrentUser, get_conn
from app.web.formatting import local_dt, parse_date, parse_int, parse_time
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _choices(conn) -> dict:
    return {"rooms": [(r["id"], r["name"]) for r in scheduling.list_rooms(conn)],
            "technicians": [(t["id"], t["full_name"]) for t in people.list_staff(conn, "technician")]}


@router.get("/maintenance")
def ticket_list(request: Request, room_id: str = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    selected = int(room_id) if room_id.isdigit() else None
    return render(request, "maintenance/list.html", {"rows": maintenance.list_tickets(conn, room_id=selected),
                                                     "room_id": selected, **_choices(conn)})


@router.get("/maintenance/new")
def ticket_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "maintenance/form.html", {"form": {}, **_choices(conn)})


@router.post("/maintenance/new")
def ticket_create(request: Request, room_id: Text = "", technician_id: Text = "", start_day: Text = "",
                  start_time: Text = "", end_day: Text = "", end_time: Text = "", description: Text = "",
                  conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {"room_id": room_id, "technician_id": technician_id, "start_day": start_day, "start_time": start_time,
            "end_day": end_day, "end_time": end_time, "description": description}
    try:
        maintenance.create_ticket(
            conn, room_id=parse_int(room_id, "Phòng"), technician_id=parse_int(technician_id, "Kỹ thuật viên"),
            starts_at=local_dt(parse_date(start_day, "Ngày bắt đầu"), parse_time(start_time, "Giờ bắt đầu")),
            ends_at=local_dt(parse_date(end_day, "Ngày kết thúc"), parse_time(end_time, "Giờ kết thúc")),
            description=description)
    except BusinessError as exc:
        return render(request, "maintenance/form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã tạo phiếu bảo trì.")
    return redirect("/maintenance")


@router.post("/maintenance/{ticket_id}/complete")
def ticket_complete(request: Request, ticket_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        maintenance.complete_ticket(conn, ticket_id)
        flash(request, "Đã đánh dấu hoàn thành.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/maintenance")
```

`app/web/routes/__init__.py`:
```python
from app.web.routes import auth, billing, maintenance, members, packages, rooms, sessions, staff

ALL = [auth.router, members.router, staff.router, packages.router, billing.router,
       rooms.router, sessions.router, maintenance.router]
```

- [ ] **Step 4: Write templates**

`app/web/templates/rooms/list.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Phòng tập{% endblock %}
{% block content %}
<h1>Phòng tập</h1>
<table>
  <thead><tr><th>Tên</th><th>Sức chứa</th></tr></thead>
  <tbody>
  {% for r in rows %}
    <tr><td><a href="/rooms/{{ r.id }}">{{ r.name }}</a></td><td>{{ r.capacity }} người</td></tr>
  {% else %}
    <tr><td colspan="2">Chưa có phòng.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% if current_user.role == 'manager' %}
<form method="post" action="/rooms" class="row card">
  {{ m.field('name', 'Tên phòng (ví dụ: Phòng Yoga)', required=true) }}
  {{ m.field('capacity', 'Sức chứa', type='number', required=true) }}
  <button>Thêm phòng</button>
</form>
{% endif %}
{% endblock %}
```

`app/web/templates/rooms/detail.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}{{ room.name }}{% endblock %}
{% block content %}
<h1>{{ room.name }} — {{ room.capacity }} người</h1>
{% if current_user.role == 'manager' %}
<form method="post" action="/rooms/{{ room.id }}/edit" class="row card">
  {{ m.field('name', 'Tên phòng', room.name, required=true) }}
  {{ m.field('capacity', 'Sức chứa', room.capacity, type='number', required=true) }}
  <button>Lưu</button>
</form>
{% endif %}
<h2>Lịch sử bảo trì</h2>
<table>
  <thead><tr><th>#</th><th>Thời gian</th><th>Kỹ thuật viên</th><th>Nội dung</th><th>Trạng thái</th></tr></thead>
  <tbody>
  {% for t in tickets %}
    <tr><td>{{ t.id }}</td><td>{{ t.starts_at|dmyhm }} – {{ t.ends_at|dmyhm }}</td><td>{{ t.technician_name }}</td>
        <td>{{ t.description }}</td><td>{{ t.status|label }}{% if t.completed_at %} ({{ t.completed_at|dmyhm }}){% endif %}</td></tr>
  {% else %}
    <tr><td colspan="5">Chưa có phiếu bảo trì.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/sessions/class_form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Xếp lớp{% endblock %}
{% block content %}
<h1>Xếp buổi lớp nhóm</h1>
<form method="post" action="/sessions/classes" class="card">
  {{ m.field('class_name', 'Tên lớp', form.class_name, required=true) }}
  {{ m.select('trainer_id', 'Huấn luyện viên', trainers, form.trainer_id) }}
  {{ m.select('room_id', 'Phòng', rooms, form.room_id) }}
  <div class="row">
    {{ m.field('day', 'Ngày', form.day, type='date', required=true) }}
    {{ m.field('start', 'Bắt đầu', form.start, type='time', required=true) }}
    {{ m.field('end', 'Kết thúc', form.end, type='time', required=true) }}
  </div>
  {{ m.field('max_capacity', 'Sĩ số tối đa', form.max_capacity, type='number', required=true) }}
  <button>Xếp lớp</button>
</form>
{% endblock %}
```

`app/web/templates/sessions/detail.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}{{ s.title }}{% endblock %}
{% block content %}
<h1>{{ s.title }}{% if s.status == 'cancelled' %} <span class="tag">Đã hủy</span>{% endif %}</h1>
<dl class="card">
  <dt>Loại</dt><dd>{{ s.kind|label }}</dd>
  <dt>Thời gian</dt><dd>{{ s.starts_at|hm }}–{{ s.ends_at|hm }} ngày {{ s.starts_at|dmy }}</dd>
  <dt>Huấn luyện viên</dt><dd>{{ s.trainer_name }}</dd>
  <dt>Phòng</dt><dd>{{ s.room_name }}</dd>
  {% if s.kind == 'class' %}<dt>Sĩ số</dt><dd>{{ s.enrolled_count }}/{{ s.max_capacity }} — còn {{ s.seats_left }} chỗ</dd>{% endif %}
</dl>
{% if can_manage and s.status == 'scheduled' %}
  {{ m.post_button('/sessions/' ~ s.id ~ '/cancel', 'Hủy buổi', 'danger') }}
{% endif %}
<h2>Danh sách học viên</h2>
<table>
  <thead><tr><th>Họ tên</th><th>Điện thoại</th><th>Trạng thái</th><th></th></tr></thead>
  <tbody>
  {% for r in roster %}
    <tr>
      <td>{{ r.full_name }}</td><td>{{ r.phone }}</td><td>{{ r.status|label }}</td>
      <td>{% if can_manage and s.kind == 'class' and r.status == 'active' and s.status == 'scheduled' %}
        {{ m.post_button('/enrollments/' ~ r.enrollment_id ~ '/cancel', 'Hủy ghi danh') }}{% endif %}</td>
    </tr>
  {% else %}
    <tr><td colspan="4">Chưa có học viên.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% if can_manage and s.kind == 'class' and s.status == 'scheduled' %}
<form method="post" action="/sessions/{{ s.id }}/enrollments" class="row card">
  {{ m.field('member_phone', 'Số điện thoại hội viên', required=true) }}
  <button>Ghi danh</button>
</form>
{% endif %}
{% endblock %}
```

`app/web/templates/maintenance/list.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Bảo trì{% endblock %}
{% block content %}
<h1>Phiếu bảo trì</h1>
<form method="get" action="/maintenance" class="row card">
  {{ m.select('room_id', 'Phòng', rooms, room_id, required=false) }}
  <button>Lọc</button>
  <a class="button" href="/maintenance/new">+ Phiếu mới</a>
</form>
<table>
  <thead><tr><th>#</th><th>Phòng</th><th>Thời gian</th><th>Kỹ thuật viên</th><th>Nội dung</th><th>Trạng thái</th><th></th></tr></thead>
  <tbody>
  {% for t in rows %}
    <tr>
      <td>{{ t.id }}</td><td><a href="/rooms/{{ t.room_id }}">{{ t.room_name }}</a></td>
      <td>{{ t.starts_at|dmyhm }} – {{ t.ends_at|dmyhm }}</td><td>{{ t.technician_name }}</td>
      <td>{{ t.description }}</td><td>{{ t.status|label }}</td>
      <td>{% if t.status == 'in_progress' %}{{ m.post_button('/maintenance/' ~ t.id ~ '/complete', 'Hoàn thành') }}{% endif %}</td>
    </tr>
  {% else %}
    <tr><td colspan="7">Chưa có phiếu bảo trì.</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endblock %}
```

`app/web/templates/maintenance/form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Phiếu bảo trì mới{% endblock %}
{% block content %}
<h1>Phiếu bảo trì mới</h1>
<form method="post" action="/maintenance/new" class="card">
  {{ m.select('room_id', 'Phòng', rooms, form.room_id) }}
  {{ m.select('technician_id', 'Kỹ thuật viên', technicians, form.technician_id) }}
  <div class="row">
    {{ m.field('start_day', 'Từ ngày', form.start_day, type='date', required=true) }}
    {{ m.field('start_time', 'Giờ', form.start_time, type='time', required=true) }}
    {{ m.field('end_day', 'Đến ngày', form.end_day, type='date', required=true) }}
    {{ m.field('end_time', 'Giờ', form.end_time, type='time', required=true) }}
  </div>
  <label>Nội dung<textarea name="description" required>{{ form.description or '' }}</textarea></label>
  <button>Tạo phiếu</button>
</form>
{% endblock %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_web_scheduling.py -v`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: room, class scheduling, session detail and maintenance screens (F4, F7)"
```

---

### Task 12: PT booking and enrollment screens (F5, F6)

**Files:**
- Modify: `app/web/routes/sessions.py` (add PT form **above** `/sessions/{session_id}`, and add enrollment routes)
- Create: `app/web/templates/sessions/pt_form.html`
- Test: `tests/test_web_booking.py`

**Interfaces:**
- Consumes: `scheduling.book_pt`, `enroll`, `cancel_enrollment`, `get_enrollment`; `people.find_by_phone`; `_choices`, `parse_slot`, `parse_int` (Tasks 6, 8, 11).
- Produces routes: `GET /sessions/new-pt` (DESK), `POST /sessions/pt` (DESK; fields `member_phone, trainer_id, room_id, day, start, end`), `POST /sessions/{id}/enrollments` (DESK; field `member_phone`), `POST /enrollments/{id}/cancel` (DESK)

- [ ] **Step 1: Write the failing tests**

`tests/test_web_booking.py`:
```python
from datetime import date

from app.services import people, scheduling
from tests import factories as f

TODAY = date(2026, 11, 2)
DAY = date(2026, 11, 3)


def phone_of(conn, person_id):
    return people.get_person(conn, person_id)["phone"]


def pt_form(conn, member, trainer, room, start, end):
    return {"member_phone": phone_of(conn, member), "trainer_id": str(trainer), "room_id": str(room),
            "day": DAY.isoformat(), "start": start, "end": end}


def test_book_pt_and_trainer_conflict(login, conn):
    f.set_today(conn, TODAY)
    minh, pt_room = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn, "Phòng PT", 2)
    f.klass(conn, minh, f.room(conn), DAY, "18:00", "19:00", name="Yoga tối")
    an = f.eligible_member(conn, TODAY, "Lê Văn An")
    client = login("receptionist")
    assert "Đặt buổi PT" in client.get("/sessions/new-pt").text
    resp = client.post("/sessions/pt", data=pt_form(conn, an, minh, pt_room, "18:30", "19:30"))
    assert resp.status_code == 400
    assert "HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)." in resp.text
    ok = client.post("/sessions/pt", data=pt_form(conn, an, minh, pt_room, "19:00", "20:00"), follow_redirects=False)
    assert ok.status_code == 303
    assert "PT với Lê Văn An" in client.get(ok.headers["location"]).text


def test_pt_requires_a_known_member(login, conn):
    resp = login("receptionist").post("/sessions/pt", data={
        "member_phone": "0999999999", "trainer_id": str(f.trainer(conn)), "room_id": str(f.room(conn)),
        "day": DAY.isoformat(), "start": "07:00", "end": "08:00"})
    assert resp.status_code == 400 and "Không tìm thấy hội viên" in resp.text


def test_enroll_by_phone_until_full_and_unenroll(login, conn):
    f.set_today(conn, TODAY)
    session = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "07:00", "08:00", name="Yoga sáng", capacity=1)
    a, b = f.eligible_member(conn, TODAY, "A"), f.eligible_member(conn, TODAY, "B")
    client = login("receptionist")
    page = client.post(f"/sessions/{session}/enrollments", data={"member_phone": phone_of(conn, a)}).text
    assert "Đã ghi danh" in page and "còn 0 chỗ" in page
    page = client.post(f"/sessions/{session}/enrollments", data={"member_phone": phone_of(conn, b)}).text
    assert "Lớp Yoga sáng đã đủ 1 người." in page
    [row] = [r for r in scheduling.session_roster(conn, session) if r["status"] == "active"]
    page = client.post(f"/enrollments/{row['enrollment_id']}/cancel").text
    assert "Đã hủy ghi danh" in page and "còn 1 chỗ" in page


def test_enrollment_rejects_member_without_package(login, conn):
    f.set_today(conn, TODAY)
    session = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "07:00", "08:00")
    nobody = f.member(conn, "Vũ Văn Cường")
    page = login("receptionist").post(f"/sessions/{session}/enrollments",
                                      data={"member_phone": phone_of(conn, nobody)}).text
    assert "Hội viên Vũ Văn Cường không có gói tập đang hiệu lực." in page
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_web_booking.py -v`
Expected: FAIL. `/sessions/new-pt` returns 422 because it hits `{session_id}`, and the other routes return 404.

- [ ] **Step 3: Add routes to `app/web/routes/sessions.py`**

Insert this block **directly after `class_create` and before `session_detail`**:
```python
def _member_by_phone(conn, raw: str) -> dict:
    person = people.find_by_phone(conn, raw)
    if person is None or not person["is_member"]:
        raise BusinessError("Không tìm thấy hội viên với số điện thoại này.")
    return person


@router.get("/sessions/new-pt")
def pt_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "sessions/pt_form.html", {"form": {}, **_choices(conn)})


@router.post("/sessions/pt")
def pt_create(request: Request, member_phone: Text = "", trainer_id: Text = "", room_id: Text = "", day: Text = "",
              start: Text = "", end: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {"member_phone": member_phone, "trainer_id": trainer_id, "room_id": room_id, "day": day,
            "start": start, "end": end}
    try:
        member = _member_by_phone(conn, member_phone)
        starts, ends = parse_slot(day, start, end)
        session_id = scheduling.book_pt(conn, member_id=member["id"], trainer_id=parse_int(trainer_id, "HLV"),
                                        room_id=parse_int(room_id, "Phòng"), starts_at=starts, ends_at=ends)
    except BusinessError as exc:
        return render(request, "sessions/pt_form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã đặt buổi PT.")
    return redirect(f"/sessions/{session_id}")
```

Append at the end of the file:
```python
@router.post("/sessions/{session_id}/enrollments")
def enroll(request: Request, session_id: int, member_phone: Text = "", conn=Depends(get_conn),
           user: CurrentUser = Depends(DESK)):
    try:
        member = _member_by_phone(conn, member_phone)
        scheduling.enroll(conn, session_id=session_id, member_id=member["id"])
        flash(request, f"Đã ghi danh {member['full_name']}.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{session_id}")


@router.post("/enrollments/{enrollment_id}/cancel")
def unenroll(request: Request, enrollment_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    enrollment = scheduling.get_enrollment(conn, enrollment_id)
    if enrollment is None:
        raise HTTPException(404)
    try:
        scheduling.cancel_enrollment(conn, enrollment_id)
        flash(request, "Đã hủy ghi danh.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{enrollment['session_id']}")
```

- [ ] **Step 4: Write the template**

`app/web/templates/sessions/pt_form.html`:
```html
{% extends "base.html" %}
{% import "macros.html" as m %}
{% block title %}Đặt PT{% endblock %}
{% block content %}
<h1>Đặt buổi PT 1-1</h1>
<form method="post" action="/sessions/pt" class="card">
  {{ m.field('member_phone', 'Số điện thoại hội viên', form.member_phone, required=true) }}
  {{ m.select('trainer_id', 'Huấn luyện viên', trainers, form.trainer_id) }}
  {{ m.select('room_id', 'Phòng', rooms, form.room_id) }}
  <div class="row">
    {{ m.field('day', 'Ngày', form.day, type='date', required=true) }}
    {{ m.field('start', 'Bắt đầu', form.start, type='time', required=true) }}
    {{ m.field('end', 'Kết thúc', form.end, type='time', required=true) }}
  </div>
  <button>Đặt buổi PT</button>
</form>
{% endblock %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_web_booking.py tests/test_web_scheduling.py -v`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: PT booking and class enrollment screens (F5, F6)"
```

---

### Task 13: Weekly calendar, reports screen and permission matrix (F8, NFR roles)

**Files:**
- Create: `app/web/routes/week.py`, `app/web/routes/reports.py`
- Create: `app/web/templates/week.html`, `app/web/templates/reports.html`
- Modify: `app/web/routes/__init__.py`
- Test: `tests/test_web_week_reports.py`, `tests/test_web_permissions.py`

**Interfaces:**
- Consumes: `scheduling.list_sessions`, `list_rooms`; `people.list_staff`; `reports.*`; `clock.today`; `parse_date`, `parse_time`, `local_dt`, `VN`, `WEEKDAYS` (Tasks 5–8).
- Produces routes: `GET /week?week=YYYY-MM-DD&trainer_id=&room_id=` (ANY. Trainers are forced to their own `staff_person_id` and the filters are ignored), `GET /reports?year=&start=&end=&free_day=&free_start=&free_end=` (MANAGER)

- [ ] **Step 1: Write the failing tests**

`tests/test_web_week_reports.py`:
```python
from datetime import date

from app.seed import seed

TODAY = date(2026, 11, 4)


def test_week_view_filters_by_trainer_and_room(login, conn):
    ids = seed(conn, TODAY)
    client = login("manager")
    page = client.get("/week", params={"week": "2026-11-04"}).text
    assert "02/11/2026" in page and "08/11/2026" in page
    assert "Yoga sáng" in page and "Tăng cơ" in page and "PT với Lê Văn An" in page
    by_trainer = client.get("/week", params={"week": "2026-11-02", "trainer_id": ids["lan"]}).text
    assert "Tăng cơ" in by_trainer and "Yoga sáng" not in by_trainer
    by_room = client.get("/week", params={"week": "2026-11-02", "room_id": ids["room_yoga"]}).text
    assert "Yoga tối" in by_room and "Tăng cơ" not in by_room
    assert "Yoga sáng" not in client.get("/week", params={"week": "2026-11-09"}).text


def test_trainer_week_is_forced_to_self(client_as, conn):
    ids = seed(conn, TODAY)
    page = client_as("hlv.minh").get("/week", params={"week": "2026-11-02", "trainer_id": ids["lan"]}).text
    assert "Yoga sáng" in page and "Tăng cơ" not in page


def test_reports_page_shows_hand_computed_numbers(client_as, conn):
    seed(conn, TODAY)
    page = client_as("quanly").get("/reports", params={
        "year": "2026", "start": "2026-11-02", "end": "2026-11-08",
        "free_day": "2026-11-03", "free_start": "18:00", "free_end": "19:00"}).text
    for expected in ["1.000.000 ₫", "4.800.000 ₫", "600.000 ₫", "100.0%", "30.0%", "6.7%",
                     "Nguyễn Văn Minh", "3.0", "2.5", "Thứ Năm", "18:00", "Ngô Thị Giang", "09/11/2026", "Phòng PT"]:
        assert expected in page, expected
    assert "Phòng Tạ" not in page.split("Phòng trống")[1]


def test_reports_tolerate_bad_input(client_as, conn):
    seed(conn, TODAY)
    resp = client_as("quanly").get("/reports", params={"start": "31/02/2026"})
    assert resp.status_code == 200 and "không hợp lệ" in resp.text
```

`tests/test_web_permissions.py`:
```python
import pytest

CASES = [
    # trainers: own schedule only, never money
    ("trainer", "GET", "/week", 200),
    ("trainer", "GET", "/members", 403),
    ("trainer", "GET", "/invoices", 403),
    ("trainer", "GET", "/debtors", 403),
    ("trainer", "GET", "/packages", 403),
    ("trainer", "GET", "/reports", 403),
    ("trainer", "GET", "/maintenance", 403),
    ("trainer", "GET", "/sessions/new-pt", 403),
    # receptionists: daily operations, no price changes, no setup
    ("receptionist", "GET", "/members", 200),
    ("receptionist", "GET", "/invoices", 200),
    ("receptionist", "GET", "/sessions/new-pt", 200),
    ("receptionist", "GET", "/maintenance/new", 200),
    ("receptionist", "GET", "/week", 200),
    ("receptionist", "GET", "/packages/new", 403),
    ("receptionist", "POST", "/packages/1/edit", 403),
    ("receptionist", "GET", "/staff", 403),
    ("receptionist", "POST", "/rooms", 403),
    ("receptionist", "GET", "/sessions/new-class", 403),
    ("receptionist", "POST", "/billing/run", 403),
    ("receptionist", "GET", "/reports", 403),
    # managers: everything
    ("manager", "GET", "/reports", 200),
    ("manager", "GET", "/staff", 200),
    ("manager", "GET", "/packages/new", 200),
    ("manager", "GET", "/sessions/new-class", 200),
    ("manager", "GET", "/invoices", 200),
]


@pytest.mark.parametrize("role,method,path,expected", CASES)
def test_role_matrix(login, role, method, path, expected):
    resp = login(role).request(method, path, follow_redirects=False)
    assert resp.status_code == expected, resp.text[:300]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_web_week_reports.py tests/test_web_permissions.py -v`
Expected: FAIL. `/week` and `/reports` return 404.

- [ ] **Step 3: Write routes**

`app/web/routes/week.py`:
```python
from datetime import time, timedelta

from fastapi import APIRouter, Depends, Request

from app.errors import BusinessError
from app.services import clock, people, scheduling
from app.web.deps import ANY, CurrentUser, get_conn
from app.web.formatting import VN, WEEKDAYS, local_dt, parse_date
from app.web.templating import render

router = APIRouter()


@router.get("/week")
def week_view(request: Request, week: str = "", trainer_id: str = "", room_id: str = "",
              conn=Depends(get_conn), user: CurrentUser = Depends(ANY)):
    try:
        anchor = parse_date(week) if week else clock.today(conn)
    except BusinessError:
        anchor = clock.today(conn)
    monday = anchor - timedelta(days=anchor.weekday())
    if user.role == "trainer":
        t_id, r_id = user.staff_person_id, None
    else:
        t_id = int(trainer_id) if trainer_id.isdigit() else None
        r_id = int(room_id) if room_id.isdigit() else None
    sessions = scheduling.list_sessions(conn, start=local_dt(monday, time()),
                                        end=local_dt(monday + timedelta(days=7), time()), trainer_id=t_id, room_id=r_id)
    days = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        days.append({"date": day, "name": WEEKDAYS[offset],
                     "sessions": [s for s in sessions if s["starts_at"].astimezone(VN).date() == day]})
    filter_qs = "".join(f"&{k}={v}" for k, v in (("trainer_id", t_id), ("room_id", r_id))
                        if v is not None and user.role != "trainer")
    return render(request, "week.html", {
        "days": days, "monday": monday, "sunday": monday + timedelta(days=6),
        "prev_week": (monday - timedelta(days=7)).isoformat(), "next_week": (monday + timedelta(days=7)).isoformat(),
        "trainer_id": t_id, "room_id": r_id, "filter_qs": filter_qs,
        "trainers": None if user.role == "trainer" else people.list_staff(conn, "trainer"),
        "rooms": None if user.role == "trainer" else scheduling.list_rooms(conn),
    })
```

`app/web/routes/reports.py`:
```python
from datetime import timedelta

from fastapi import APIRouter, Depends, Request

from app.errors import BusinessError
from app.services import clock, reports
from app.web.deps import MANAGER, CurrentUser, get_conn
from app.web.formatting import local_dt, parse_date, parse_int, parse_time
from app.web.templating import render

router = APIRouter()


@router.get("/reports")
def reports_page(request: Request, year: str = "", start: str = "", end: str = "", free_day: str = "",
                 free_start: str = "", free_end: str = "", conn=Depends(get_conn),
                 user: CurrentUser = Depends(MANAGER)):
    today = clock.today(conn)
    default_start = today - timedelta(days=today.weekday())
    ctx: dict = {"free_day": free_day, "free_start": free_start, "free_end": free_end, "free": None}
    try:
        y = parse_int(year, "Năm") if year else today.year
        s = parse_date(start, "Từ ngày") if start else default_start
        e = parse_date(end, "Đến ngày") if end else s + timedelta(days=6)
    except BusinessError as exc:
        ctx["error"] = str(exc)
        y, s, e = today.year, default_start, default_start + timedelta(days=6)
    if e < s:
        s, e = e, s
    ctx.update(year=y, start=s, end=e,
               revenue=reports.revenue_by_package_month(conn, y),
               fill=reports.class_fill_rates(conn, s, e),
               hours=reports.trainer_hours(conn, s, e),
               busiest=reports.busiest_slots(conn, s, e),
               expiring=reports.expiring_soon(conn))
    if free_day and free_start and free_end:
        try:
            d = parse_date(free_day)
            ctx["free"] = reports.free_rooms(conn, local_dt(d, parse_time(free_start, "Giờ bắt đầu")),
                                             local_dt(d, parse_time(free_end, "Giờ kết thúc")))
        except BusinessError as exc:
            ctx["error"] = str(exc)
    return render(request, "reports.html", ctx)
```

`app/web/routes/__init__.py`:
```python
from app.web.routes import auth, billing, maintenance, members, packages, reports, rooms, sessions, staff, week

ALL = [auth.router, members.router, staff.router, packages.router, billing.router,
       rooms.router, sessions.router, maintenance.router, week.router, reports.router]
```

- [ ] **Step 4: Write templates**

`app/web/templates/week.html`:
```html
{% extends "base.html" %}
{% block title %}Lịch tuần{% endblock %}
{% block content %}
<h1>Lịch tuần {{ monday|dmy }} – {{ sunday|dmy }}</h1>
<form method="get" action="/week" class="row card">
  <input type="hidden" name="week" value="{{ monday.isoformat() }}">
  {% if trainers is not none %}
  <label>Huấn luyện viên
    <select name="trainer_id"><option value="">Tất cả</option>
      {% for t in trainers %}<option value="{{ t.id }}"{% if t.id == trainer_id %} selected{% endif %}>{{ t.full_name }}</option>{% endfor %}
    </select>
  </label>
  <label>Phòng
    <select name="room_id"><option value="">Tất cả</option>
      {% for r in rooms %}<option value="{{ r.id }}"{% if r.id == room_id %} selected{% endif %}>{{ r.name }}</option>{% endfor %}
    </select>
  </label>
  <button>Lọc</button>
  {% endif %}
  <a class="button" href="/week?week={{ prev_week }}{{ filter_qs }}">← Tuần trước</a>
  <a class="button" href="/week?week={{ next_week }}{{ filter_qs }}">Tuần sau →</a>
</form>
<div class="week">
  {% for day in days %}
  <div class="day">
    <strong>{{ day.name }}</strong><br><small>{{ day.date|dmy }}</small>
    {% for s in day.sessions %}
    <a class="slot {{ s.kind }}" href="/sessions/{{ s.id }}">
      {{ s.starts_at|hm }}–{{ s.ends_at|hm }}<br>{{ s.title }}<br>
      <small>{{ s.trainer_name }} · {{ s.room_name }}{% if s.kind == 'class' %} · {{ s.enrolled_count }}/{{ s.max_capacity }}{% endif %}</small>
    </a>
    {% endfor %}
  </div>
  {% endfor %}
</div>
{% endblock %}
```

`app/web/templates/reports.html`:
```html
{% extends "base.html" %}
{% block title %}Báo cáo{% endblock %}
{% block content %}
<h1>Báo cáo</h1>
<form method="get" action="/reports" class="row card">
  <label>Năm (doanh thu)<input type="number" name="year" value="{{ year }}"></label>
  <label>Từ ngày<input type="date" name="start" value="{{ start.isoformat() }}"></label>
  <label>Đến ngày<input type="date" name="end" value="{{ end.isoformat() }}"></label>
  <button>Xem</button>
</form>

<h2>Doanh thu theo gói theo tháng — {{ year }}</h2>
<table>
  <thead><tr><th>Tháng</th><th>Gói</th><th>Doanh thu</th></tr></thead>
  <tbody>
  {% for r in revenue %}<tr><td>{{ r.month.strftime('%m/%Y') }}</td><td>{{ r.package_name }}</td><td>{{ r.revenue|vnd }}</td></tr>
  {% else %}<tr><td colspan="3">Chưa có doanh thu.</td></tr>{% endfor %}
  </tbody>
</table>

<h2>Tỷ lệ lấp đầy lớp ({{ start|dmy }} – {{ end|dmy }})</h2>
<table>
  <thead><tr><th>Lớp</th><th>Số buổi</th><th>Ghi danh / Sĩ số</th><th>Tỷ lệ</th></tr></thead>
  <tbody>
  {% for r in fill %}<tr><td>{{ r.class_name }}</td><td>{{ r.sessions }}</td><td>{{ r.enrolled }}/{{ r.capacity }}</td><td>{{ r.fill_rate }}%</td></tr>
  {% else %}<tr><td colspan="4">Không có lớp.</td></tr>{% endfor %}
  </tbody>
</table>

<h2>Giờ dạy của HLV</h2>
<table>
  <thead><tr><th>HLV</th><th>Lớp nhóm (giờ)</th><th>PT (giờ)</th><th>Tổng (giờ)</th></tr></thead>
  <tbody>
  {% for r in hours %}<tr><td>{{ r.trainer_name }}</td><td>{{ r.class_hours }}</td><td>{{ r.pt_hours }}</td><td>{{ r.total_hours }}</td></tr>
  {% else %}<tr><td colspan="4">Không có buổi dạy.</td></tr>{% endfor %}
  </tbody>
</table>

<h2>Khung giờ đông nhất</h2>
<table>
  <thead><tr><th>Thứ</th><th>Khung giờ</th><th>Lượt tham gia</th></tr></thead>
  <tbody>
  {% for r in busiest %}<tr><td>{{ WEEKDAYS[r.weekday - 1] }}</td><td>{{ '%02d:00'|format(r.hour) }}</td><td>{{ r.attendees }}</td></tr>
  {% else %}<tr><td colspan="3">Chưa có dữ liệu.</td></tr>{% endfor %}
  </tbody>
</table>

<h2>Hội viên sắp hết gói (7 ngày tới)</h2>
<table>
  <thead><tr><th>Hội viên</th><th>Điện thoại</th><th>Gói</th><th>Hết kỳ</th><th>Còn</th></tr></thead>
  <tbody>
  {% for r in expiring %}<tr><td><a href="/members/{{ r.member_id }}">{{ r.full_name }}</a></td><td>{{ r.phone }}</td>
      <td>{{ r.package_name }}</td><td>{{ r.period_end|dmy }}</td><td>{{ r.days_left }} ngày</td></tr>
  {% else %}<tr><td colspan="5">Không có.</td></tr>{% endfor %}
  </tbody>
</table>

<h2>Phòng trống</h2>
<form method="get" action="/reports" class="row card">
  <input type="hidden" name="year" value="{{ year }}">
  <input type="hidden" name="start" value="{{ start.isoformat() }}">
  <input type="hidden" name="end" value="{{ end.isoformat() }}">
  <label>Ngày<input type="date" name="free_day" value="{{ free_day }}" required></label>
  <label>Từ<input type="time" name="free_start" value="{{ free_start }}" required></label>
  <label>Đến<input type="time" name="free_end" value="{{ free_end }}" required></label>
  <button>Tìm phòng trống</button>
</form>
{% if free is not none %}
<ul>{% for r in free %}<li>{{ r.name }} ({{ r.capacity }} người)</li>{% else %}<li>Không có phòng trống.</li>{% endfor %}</ul>
{% endif %}
{% endblock %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_web_week_reports.py tests/test_web_permissions.py tests/test_web_auth.py -v`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add app tests
git commit -m "feat: weekly calendar, reports screen and role permission matrix (F8)"
```

---

### Task 14: Acceptance scenarios (PRD §8) and README

**Files:**
- Create: `tests/test_acceptance.py`, `README.md`

**Interfaces:**
- Consumes: everything. Seed ids from `seed.seed(conn, date(2026, 11, 4))`. Fixtures `app`, `client_as`, `conn`.
- Produces: an executable copy of PRD §8 and run instructions.

- [ ] **Step 1: Write the acceptance tests**

`tests/test_acceptance.py`:
```python
"""PRD §8 'Tiêu chí chấp nhận', end-to-end through HTTP on the sample data (today = 04/11/2026)."""
from datetime import date

import pytest

from app.seed import seed
from app.services import billing
from tests.factories import set_today

TODAY = date(2026, 11, 4)


@pytest.fixture
def ids(conn):
    return seed(conn, TODAY)


def test_pt_for_trainer_already_teaching_is_rejected(client_as, ids):
    resp = client_as("letan").post("/sessions/pt", data={
        "member_phone": "0911000006", "trainer_id": ids["minh"], "room_id": ids["room_pt"],
        "day": "2026-11-03", "start": "18:30", "end": "19:30"})
    assert resp.status_code == 400
    assert "HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)." in resp.text


def test_class_in_busy_room_rejected_then_succeeds_after_cancel(client_as, ids):
    manager = client_as("quanly")
    form = {"class_name": "Kickboxing", "trainer_id": ids["lan"], "room_id": ids["room_yoga"],
            "day": "2026-11-05", "start": "18:00", "end": "19:00", "max_capacity": "10"}
    resp = manager.post("/sessions/classes", data=form)
    assert resp.status_code == 400
    assert "Phòng Yoga đã có lịch 18:00–19:00 ngày 05/11/2026 (Yoga tối)." in resp.text
    manager.post(f"/sessions/{ids['s4']}/cancel")
    assert manager.post("/sessions/classes", data=form, follow_redirects=False).status_code == 303


def test_enrolling_one_more_than_capacity_is_rejected(client_as, ids):
    page = client_as("letan").post(f"/sessions/{ids['s1']}/enrollments", data={"member_phone": "0900000003"}).text
    assert "Lớp Yoga sáng đã đủ 3 người." in page


def test_member_in_debt_or_without_package_cannot_book_pt(client_as, ids):
    desk = client_as("letan")
    slot = {"trainer_id": ids["minh"], "room_id": ids["room_pt"], "day": "2026-11-06", "start": "10:00", "end": "11:00"}
    debt = desk.post("/sessions/pt", data={"member_phone": "0911000002", **slot})
    assert debt.status_code == 400
    assert "Hội viên Hoàng Thị Bình đang nợ phí 1.000.000 ₫ (quá hạn 33 ngày)." in debt.text
    none = desk.post("/sessions/pt", data={"member_phone": "0911000003", **slot})
    assert "Hội viên Vũ Văn Cường không có gói tập đang hiệu lực." in none.text


def test_class_in_room_under_maintenance_is_rejected(client_as, ids):
    desk = client_as("letan")
    created = desk.post("/maintenance/new", data={
        "room_id": ids["room_yoga"], "technician_id": ids["hung"], "start_day": "2026-11-07", "start_time": "08:00",
        "end_day": "2026-11-07", "end_time": "10:00", "description": "Sửa điều hòa"}, follow_redirects=False)
    assert created.status_code == 303
    resp = client_as("quanly").post("/sessions/classes", data={
        "class_name": "Yoga cuối tuần", "trainer_id": ids["minh"], "room_id": ids["room_yoga"],
        "day": "2026-11-07", "start": "08:30", "end": "09:30", "max_capacity": "10"})
    assert resp.status_code == 400
    assert "Phòng Yoga đang bảo trì từ 08:00 07/11/2026 đến 10:00 07/11/2026" in resp.text


def test_running_billing_twice_does_not_duplicate(client_as, conn, ids):
    set_today(conn, date(2026, 11, 25))
    manager = client_as("quanly")
    assert billing.count_invoices(conn) == 7
    assert "Đã lập 3 hóa đơn mới" in manager.post("/billing/run").text      # An, Bình, Giang
    assert billing.count_invoices(conn) == 10
    assert "Đã lập 0 hóa đơn mới" in manager.post("/billing/run").text
    assert billing.count_invoices(conn) == 10


def test_paying_in_two_parts_and_overpaying(client_as, conn, ids):
    desk = client_as("letan")
    desk.post(f"/members/{ids['cuong']}/subscriptions", data={"package_id": ids["pkg_basic"], "start_date": "2026-11-04"})
    [invoice] = billing.list_invoices(conn, member_id=ids["cuong"])
    inv = invoice["id"]
    desk.post(f"/invoices/{inv}/payments", data={"amount": "200000", "method": "cash"})
    assert billing.get_invoice(conn, inv)["status"] == "partial"
    over = desk.post(f"/invoices/{inv}/payments", data={"amount": "400000", "method": "cash"}).text
    assert "vượt quá số còn nợ 300.000 ₫" in over
    desk.post(f"/invoices/{inv}/payments", data={"amount": "300000", "method": "transfer"})
    assert billing.get_invoice(conn, inv)["status"] == "paid"


def test_price_change_keeps_old_invoice_amounts(client_as, conn, ids):
    resp = client_as("quanly").post(f"/packages/{ids['pkg_basic']}/edit",
                                    data={"name": "Cơ bản 1 tháng", "price": "600.000", "is_active": "on"},
                                    follow_redirects=False)
    assert resp.status_code == 303
    [an_invoice] = billing.list_invoices(conn, member_id=ids["an"])
    assert an_invoice["amount"] == 500000
    client_as("letan").post(f"/members/{ids['cuong']}/subscriptions",
                            data={"package_id": ids["pkg_basic"], "start_date": "2026-11-04"})
    [new_invoice] = billing.list_invoices(conn, member_id=ids["cuong"])
    assert new_invoice["amount"] == 600000


def test_trainer_sees_own_schedule_but_no_invoices(client_as, ids):
    minh = client_as("hlv.minh")
    week = minh.get("/week", params={"week": "2026-11-02"}).text
    assert "Yoga sáng" in week and "Yoga tối" in week and "Tăng cơ" not in week
    assert minh.get("/invoices").status_code == 403
    assert minh.get("/members").status_code == 403
    assert minh.get(f"/sessions/{ids['s3']}").status_code == 403
    roster = minh.get(f"/sessions/{ids['s1']}").text
    assert "Lê Văn An" in roster and "₫" not in roster


def test_reports_match_hand_calculation(client_as, ids):
    page = client_as("quanly").get("/reports", params={"year": "2026", "start": "2026-11-02", "end": "2026-11-08"}).text
    for expected in ["1.000.000 ₫", "4.800.000 ₫", "500.000 ₫", "600.000 ₫",
                     "100.0%", "30.0%", "6.7%", "3.0", "2.5", "Ngô Thị Giang", "5 ngày"]:
        assert expected in page, expected
```

- [ ] **Step 2: Run the acceptance tests**

Run: `.venv/bin/pytest tests/test_acceptance.py -v`
Expected: 10 passed. If one fails, the scenario describes a real defect: fix the owning task's code, not the test. The only exception is a test whose arithmetic you have re-derived by hand and found wrong.

- [ ] **Step 3: Write the README**

`README.md`:
````markdown
# Quản lý phòng gym & Lịch tập cá nhân

Single-site gym MVP: members, packages, recurring invoices, class/PT scheduling with zero double-booking,
room maintenance and reports. Spec: `Đặc tả sản phẩm – #9 Quản lý phòng gym & Lịch tập cá nhân.md`.
Implementation plan and design decisions: `docs/superpowers/plans/2026-11-30-gym-management.md`.

## Run locally

```bash
docker compose up -d db
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli seed            # sample data; logins quanly / letan / hlv.minh / hlv.lan, password matkhau123
.venv/bin/uvicorn app.web.main:app --reload
```

Open http://localhost:8000. For a real deployment set `SECRET_KEY` and `DATABASE_URL`, skip `seed`, and create accounts with
`python -m app.cli create-user <username> --role manager|receptionist|trainer [--staff-id <person id>]`.

Billing: managers press "Lập hóa đơn kỳ mới" on the Hóa đơn page, or schedule `python -m app.cli billing` daily.
Re-running never creates duplicates.

## Tests

```bash
.venv/bin/pytest            # everything except the 1-year performance test
.venv/bin/pytest -m slow    # ~500 members / ~5,000 sessions, asserts every report < 1 s
```

Tests use a separate `gym_test` database (recreated each run) and roll back after each test.

## Where the rules live

Every business rule in PRD §6 is enforced in PostgreSQL (`app/migrations/*.sql`) so it holds for any client:
no-overlap rules are `EXCLUDE USING gist` constraints; capacity, eligibility, maintenance and payment caps are
triggers that raise Vietnamese messages shown directly in the UI.
````

- [ ] **Step 4: Full verification**

Run: `.venv/bin/pytest -v && .venv/bin/pytest -m slow -v`
Expected: everything passes.

Then smoke-test the real app against the dev database:
```bash
.venv/bin/python -m app.cli migrate && .venv/bin/python -m app.cli seed
.venv/bin/uvicorn app.web.main:app --port 8000 &
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/login     # expect 200
kill %1
```

- [ ] **Step 5: Commit**

```bash
git add tests/test_acceptance.py README.md
git commit -m "test: PRD acceptance scenarios end-to-end; add README"
```

---

## Requirement → Task traceability

| PRD item | Task(s) |
|---|---|
| FR-01, FR-02, FR-03, BR-01…03 | 2, 9 |
| FR-04…FR-06, BR-04, BR-05 | 3, 10 |
| FR-07…FR-10, BR-06…BR-09 | 3, 4, 10 |
| FR-11…FR-13, BR-10, BR-11, BR-16, BR-17 | 5, 11 |
| FR-14, FR-15, BR-12, BR-14 | 6, 12 |
| FR-16, FR-17, BR-13 | 6, 12 |
| FR-18…FR-20, BR-15 | 5, 11 |
| FR-21 | 13 |
| FR-22 | 7, 13 |
| NFR integrity outside UI | 2–6 (direct-SQL tests) |
| NFR roles | 8, 13 (permission matrix) |
| NFR history / no delete | 3, 4, 5 |
| NFR Vietnamese errors | 1 (`errors.py`), 5, 6 |
| NFR performance | 7 (`-m slow`) |
| NFR locale (dd/mm/yyyy, VND, VN time) | 1, 8 |
| §8 acceptance criteria | 14 |
