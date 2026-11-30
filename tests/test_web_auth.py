from app.services import auth


def test_unauthenticated_requests_go_to_login(app):
    from fastapi.testclient import TestClient
    resp = TestClient(app).get("/", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login"


def test_login_page_and_wrong_password(app, conn):
    from fastapi.testclient import TestClient
    auth.create_user(conn, username="ql", password="matkhau123", role="manager")
    client = TestClient(app)
    assert "Đăng nhập" in client.get("/login").text
    resp = client.post("/login", data={"username": "ql", "password": "sai"})
    assert resp.status_code == 400 and "Sai tên đăng nhập hoặc mật khẩu" in resp.text


def test_home_redirects_by_role(login):
    for role, target in [("manager", "/reports"), ("receptionist", "/members"), ("trainer", "/week")]:
        resp = login(role).get("/", follow_redirects=False)
        assert resp.headers["location"] == target, role


def test_logout_and_deactivated_users(login, conn):
    client = login("receptionist")
    client.post("/logout")
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    client = login("manager")
    conn.execute("UPDATE app_user SET is_active = false")
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"


def test_unknown_page_renders_vietnamese_404(login):
    resp = login("manager").get("/khong-co-trang-nay")
    assert resp.status_code == 404 and "Không tìm thấy" in resp.text


def test_bad_path_parameter_renders_vietnamese_422(login):
    resp = login("manager").get("/members/abc")
    assert resp.status_code == 422 and "Dữ liệu gửi lên không hợp lệ." in resp.text
