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

-- A trainer login must belong to a trainer (the reverse direction is guarded by staff_before_update in 004).
CREATE FUNCTION app_user_before_write() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.role = 'trainer' AND (SELECT staff_type FROM staff WHERE person_id = NEW.staff_person_id)
                                IS DISTINCT FROM 'trainer' THEN
        RAISE EXCEPTION 'Tài khoản HLV phải gắn với một nhân viên là huấn luyện viên.';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER app_user_before_write BEFORE INSERT OR UPDATE ON app_user
    FOR EACH ROW EXECUTE FUNCTION app_user_before_write();
