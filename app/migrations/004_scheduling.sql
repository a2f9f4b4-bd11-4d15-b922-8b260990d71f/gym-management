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
    CONSTRAINT session_pt_not_self CHECK (pt_member_id IS NULL OR pt_member_id <> trainer_id),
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
    PERFORM pg_advisory_xact_lock(1, NEW.id::int);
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
        PERFORM pg_advisory_xact_lock(1, NEW.room_id::int);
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
     WHERE t.trainer_id = NEW.member_id AND t.status = 'scheduled' AND t.period && s.period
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

-- ----- Staff type changes must not orphan sessions, trainer logins or open tickets -----
CREATE FUNCTION staff_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_sessions int;
    v_tickets  int;
    v_blockers text[] := '{}';
BEGIN
    IF NEW.staff_type = OLD.staff_type THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(2, NEW.person_id::int);
    IF OLD.staff_type = 'trainer' THEN
        SELECT count(*) INTO v_sessions FROM training_session
         WHERE trainer_id = OLD.person_id AND status = 'scheduled'
           AND starts_at >= (app_today()::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh');
        IF v_sessions > 0 THEN
            v_blockers := v_blockers || format('còn %s buổi dạy sắp tới', v_sessions);
        END IF;
        IF EXISTS (SELECT 1 FROM app_user WHERE staff_person_id = OLD.person_id AND role = 'trainer') THEN
            v_blockers := v_blockers || 'tài khoản HLV đang liên kết'::text;
        END IF;
    END IF;
    IF OLD.staff_type = 'technician' THEN
        SELECT count(*) INTO v_tickets FROM maintenance_ticket
         WHERE technician_id = OLD.person_id AND status = 'in_progress';
        IF v_tickets > 0 THEN
            v_blockers := v_blockers || format('%s phiếu bảo trì đang mở', v_tickets);
        END IF;
    END IF;
    IF cardinality(v_blockers) > 0 THEN
        RAISE EXCEPTION 'Không thể đổi loại nhân viên của %: %.',
            person_name(OLD.person_id), array_to_string(v_blockers, ', ');
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER staff_before_update BEFORE UPDATE ON staff
    FOR EACH ROW EXECUTE FUNCTION staff_before_update();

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
