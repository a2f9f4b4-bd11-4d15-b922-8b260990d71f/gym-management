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
    billing_cmd = sub.add_parser("billing", help="bill every period elapsed since each subscription's last invoice (safe to re-run)")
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
