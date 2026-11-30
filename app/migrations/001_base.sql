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
