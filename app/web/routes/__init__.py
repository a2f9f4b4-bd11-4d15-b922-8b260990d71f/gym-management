from app.web.routes import auth, billing, maintenance, members, packages, reports, rooms, sessions, staff, week

ALL = [auth.router, members.router, staff.router, packages.router, billing.router,
       rooms.router, sessions.router, maintenance.router, week.router, reports.router]
