from app.web.routes import auth, members, staff

ALL = [auth.router, members.router, staff.router]
