from app.web.routes import auth, billing, members, packages, staff

ALL = [auth.router, members.router, staff.router, packages.router, billing.router]
