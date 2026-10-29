from sqlalchemy import select

from app.db.models import Organization, OrganizationMember, User, Workspace, WorkspaceMember
from app.db.session import SessionLocal
from tests.conftest import signup


async def test_signup_creates_user_org_and_workspace(client):
    me = await signup(client)
    assert me["user"]["email"] == "sara@store.com"
    assert me["organizations"][0]["name"] == "Sara's organization"
    assert me["organizations"][0]["role"] == "owner"
    assert me["workspaces"][0]["name"] == "My workspace"
    assert me["workspaces"][0]["organization_id"] == me["organizations"][0]["id"]

    async with SessionLocal() as db:
        user = await db.scalar(select(User))
        assert user.password_hash != "correct-horse"
        assert (await db.scalar(select(OrganizationMember))).user_id == user.id
        assert (await db.scalar(select(WorkspaceMember))).role == "owner"
        assert len((await db.scalars(select(Organization))).all()) == 1
        assert len((await db.scalars(select(Workspace))).all()) == 1

    r = await client.get("/api/me")  # session cookie set by signup
    assert r.status_code == 200 and r.json()["user"]["name"] == "Sara Khan"


async def test_signup_validation(client):
    base = {"name": "A", "email": "a@b.com", "password": "longenough", "confirm_password": "longenough"}
    assert (await client.post("/api/auth/signup", json={**base, "confirm_password": "different1"})).status_code == 422
    assert (
        await client.post("/api/auth/signup", json={**base, "password": "short", "confirm_password": "short"})
    ).status_code == 422
    assert (await client.post("/api/auth/signup", json={**base, "email": "not-an-email"})).status_code == 422
    assert (await client.post("/api/auth/signup", json={**base, "name": "  "})).status_code == 422


async def test_duplicate_email_is_rejected_case_insensitively(client):
    await signup(client)
    client.cookies.clear()
    r = await client.post(
        "/api/auth/signup",
        json={"name": "X", "email": "SARA@store.com", "password": "correct-horse", "confirm_password": "correct-horse"},
    )
    assert r.status_code == 409


async def test_login_logout(client):
    await signup(client)
    await client.post("/api/auth/logout")
    assert (await client.get("/api/me")).status_code == 401

    bad = await client.post("/api/auth/login", json={"email": "sara@store.com", "password": "wrong-password"})
    assert bad.status_code == 401
    ok = await client.post("/api/auth/login", json={"email": "Sara@Store.com", "password": "correct-horse"})
    assert ok.status_code == 200
    assert (await client.get("/api/me")).status_code == 200
