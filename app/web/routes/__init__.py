from app.web.routes import auth, billing, maintenance, members, packages, rooms, sessions, staff

ALL = [auth.router, members.router, staff.router, packages.router, billing.router,
       rooms.router, sessions.router, maintenance.router]
