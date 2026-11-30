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
