import pytest

CASES = [
    # trainers: own schedule only, never money
    ("trainer", "GET", "/week", 200),
    ("trainer", "GET", "/members", 403),
    ("trainer", "GET", "/invoices", 403),
    ("trainer", "GET", "/debtors", 403),
    ("trainer", "GET", "/packages", 403),
    ("trainer", "GET", "/reports", 403),
    ("trainer", "GET", "/maintenance", 403),
    ("trainer", "GET", "/sessions/new-pt", 403),
    # receptionists: daily operations, no price changes, no setup
    ("receptionist", "GET", "/members", 200),
    ("receptionist", "GET", "/invoices", 200),
    ("receptionist", "GET", "/sessions/new-pt", 200),
    ("receptionist", "GET", "/maintenance/new", 200),
    ("receptionist", "GET", "/week", 200),
    ("receptionist", "GET", "/packages/new", 403),
    ("receptionist", "POST", "/packages/1/edit", 403),
    ("receptionist", "GET", "/staff", 403),
    ("receptionist", "POST", "/rooms", 403),
    ("receptionist", "GET", "/sessions/new-class", 403),
    ("receptionist", "POST", "/billing/run", 403),
    ("receptionist", "GET", "/reports", 403),
    # managers: everything
    ("manager", "GET", "/reports", 200),
    ("manager", "GET", "/staff", 200),
    ("manager", "GET", "/packages/new", 200),
    ("manager", "GET", "/sessions/new-class", 200),
    ("manager", "GET", "/invoices", 200),
]


@pytest.mark.parametrize("role,method,path,expected", CASES)
def test_role_matrix(login, role, method, path, expected):
    resp = login(role).request(method, path, follow_redirects=False)
    assert resp.status_code == expected, resp.text[:300]
