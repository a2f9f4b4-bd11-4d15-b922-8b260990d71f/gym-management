import os
import secrets

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://gym:gym@localhost:5432/gym")
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://gym:gym@localhost:5432/gym_test")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32)
TZ = "Asia/Ho_Chi_Minh"
