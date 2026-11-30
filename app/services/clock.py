from datetime import date


def today(conn) -> date:
    """Business 'today' (VN time, or the app.today override used by tests and the seed)."""
    return conn.execute("SELECT app_today() AS d").fetchone()["d"]
