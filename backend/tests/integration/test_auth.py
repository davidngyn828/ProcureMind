async def login(client, email="requester@example.com", password="pw-requester"):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def test_login_then_me_returns_role(client, users):
    assert (await login(client)).status_code == 200
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["role"] == "requester"
    assert me["email"] == "requester@example.com"


async def test_wrong_password_401(client, users):
    assert (await login(client, password="nope")).status_code == 401
    assert (await login(client, email="ghost@example.com")).status_code == 401


async def test_me_without_session_401(client, users):
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_post_without_csrf_header_403(client, users):
    await login(client)
    assert (await client.post("/api/v1/auth/logout")).status_code == 403
    headers = {"X-CSRF-Token": client.cookies["csrf"]}
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_require_role_rejects_other_role_403(app, requester_client):
    from fastapi import Depends

    from app.auth.deps import require_role

    @app.get("/api/v1/approvers-only")
    async def approvers_only(user=Depends(require_role("approver"))):
        return {}

    assert (await requester_client.get("/api/v1/approvers-only")).status_code == 403


async def test_session_cookie_is_httponly_samesite(client, users):
    response = await login(client)
    session = next(c for c in response.headers.get_list("set-cookie") if c.startswith("session="))
    assert "httponly" in session.lower()
    assert "samesite=lax" in session.lower()


async def test_seed_creates_both_users_once(db_session, settings):
    from sqlalchemy import select

    from app.db.models import User
    from app.seed import seed

    for _ in range(2):
        await seed(db_session, requester_password="a-password", approver_password="b-password")
    rows = (await db_session.scalars(select(User).order_by(User.email))).all()
    assert [(u.email, u.role) for u in rows] == [
        ("approver@example.com", "approver"),
        ("requester@example.com", "requester"),
    ]
    assert "a-password" not in rows[1].password_hash
