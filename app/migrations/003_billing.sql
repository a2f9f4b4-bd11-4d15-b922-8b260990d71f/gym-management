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

-- FR-07: one call bills every active subscription for every period elapsed since its last invoice, up to the
-- period containing p_as_of (a missed run never skips a period). Paused periods stay unbilled because resuming
-- bills the current period at once (subscription_after_resume), so the next run continues after it.
-- Re-runs are no-ops; ON CONFLICT keeps concurrent runs safe. Returns the number of invoices created.
CREATE FUNCTION generate_invoices(p_as_of date) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    r record;
    created int := 0;
    inserted int;
BEGIN
    FOR r IN SELECT sub.id, sub.start_date, pk.cycle_months,
                    COALESCE((SELECT max(i.period_index) + 1 FROM invoice i WHERE i.subscription_id = sub.id), 0)
                        AS next_index
               FROM subscription sub JOIN package pk ON pk.id = sub.package_id
              WHERE sub.status = 'active' AND sub.start_date <= p_as_of
              ORDER BY sub.id LOOP
        INSERT INTO invoice (subscription_id, period_index)
        SELECT r.id, k FROM generate_series(r.next_index, period_index_at(r.start_date, r.cycle_months, p_as_of)) k
        ORDER BY k
        ON CONFLICT ON CONSTRAINT invoice_one_per_period DO NOTHING;
        GET DIAGNOSTICS inserted = ROW_COUNT;
        created := created + inserted;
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

-- Resuming bills the current period immediately; the periods spent paused are never billed.
CREATE FUNCTION subscription_after_resume() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM ensure_invoice(NEW.id, app_today());
    RETURN NULL;
END $$;
CREATE TRIGGER subscription_after_resume AFTER UPDATE OF status ON subscription
    FOR EACH ROW WHEN (OLD.status = 'paused' AND NEW.status = 'active')
    EXECUTE FUNCTION subscription_after_resume();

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
