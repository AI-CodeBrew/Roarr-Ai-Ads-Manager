from tests.conftest import signup

PW = "teammate-pass-1"


async def _login(client, email: str, password: str = PW):
    await client.post("/api/auth/logout")
    return await client.post("/api/auth/login", json={"email": email, "password": password})


async def _owner(client):
    await client.post("/api/auth/logout")
    r = await client.post("/api/auth/login", json={"email": "sara@store.com", "password": "correct-horse"})
    assert r.status_code == 200


async def test_admin_adds_and_manages_teammates(client):
    me = await signup(client)
    ws = me["workspaces"][0]["id"]
    assert me["workspaces"][0]["permissions"]["integrations"] == "write"
    base = f"/api/workspaces/{ws}/members"

    r = await client.post(
        base, json={"name": " Ali  Raza ", "email": "Ali@Store.com", "password": PW, "role": "viewer"}
    )
    assert r.status_code == 201, r.text
    ali = r.json()
    assert (ali["name"], ali["email"], ali["role"], ali["active"], ali["managed"]) == (
        "Ali Raza", "ali@store.com", "viewer", True, True,
    )  # fmt: skip
    assert ali["can_manage"] and ali["permissions"]["chat"] == "read" and ali["permissions"]["approvals"] == "none"

    # Bad input: short password, duplicate email, an unknown access level.
    assert (await client.post(base, json={"name": "x", "email": "x@store.com", "password": "short"})).status_code == 422
    assert (await client.post(base, json={"name": "x", "email": "ali@store.com", "password": PW})).status_code == 409
    bad = {"name": "x", "email": "x@store.com", "password": PW, "permissions": {"chat": "admin"}}
    assert (await client.post(base, json=bad)).status_code == 422

    members = (await client.get(base)).json()
    assert [(m["name"], m["role"], m["can_manage"]) for m in members] == [
        ("Sara Khan", "owner", False),
        ("Ali Raza", "viewer", True),
    ]

    # The viewer signs in with their own login: reads, but can't write, approve or manage.
    r = await _login(client, "ali@store.com")
    assert r.status_code == 200 and r.json()["workspaces"][0]["permissions"]["chat"] == "read"
    assert (await client.get(f"/api/workspaces/{ws}/conversations")).status_code == 200
    assert (await client.post(f"/api/workspaces/{ws}/conversations", json={})).status_code == 403
    assert (await client.get(f"/api/workspaces/{ws}/connectors")).status_code == 200
    assert (await client.put(f"/api/workspaces/{ws}/connectors/shopify", json={})).status_code == 403
    assert (await client.put(f"/api/workspaces/{ws}/memory/agents", json={"content": "x"})).status_code == 403
    assert (await client.post(base, json={"name": "y", "email": "y@store.com", "password": PW})).status_code == 403
    assert (await client.patch(f"{base}/{me['user']['id']}", json={"role": "viewer"})).status_code == 403
    assert (await client.delete(f"{base}/{me['user']['id']}")).status_code == 403

    # Custom access: chat fully open, integrations and usage closed.
    await _owner(client)
    custom = {"chat": "write", "approvals": "none", "integrations": "none", "knowledge": "read", "usage": "none"}
    r = await client.patch(f"{base}/{ali['id']}", json={"role": "member", "permissions": custom})
    assert r.status_code == 200 and r.json()["custom"] and r.json()["permissions"] == custom
    await _login(client, "ali@store.com")
    assert (await client.post(f"/api/workspaces/{ws}/conversations", json={})).status_code == 201
    assert (await client.get(f"/api/workspaces/{ws}/connectors")).status_code == 403
    assert (await client.get(f"/api/workspaces/{ws}/usage")).status_code == 403
    assert (await client.get(f"/api/workspaces/{ws}/memory")).status_code == 200

    # Back to a plain role clears the custom access.
    await _owner(client)
    r = await client.patch(f"{base}/{ali['id']}", json={"role": "member"})
    assert not r.json()["custom"] and r.json()["permissions"]["integrations"] == "read"
    assert (await client.patch(f"{base}/{me['user']['id']}", json={"role": "viewer"})).status_code == 400  # yourself


async def test_password_reset_deactivate_and_remove(client):
    me = await signup(client)
    base = f"/api/workspaces/{me['workspaces'][0]['id']}/members"
    ali = (await client.post(base, json={"name": "Ali", "email": "ali@store.com", "password": PW})).json()

    # Reset: the old password stops working, the new one works.
    assert (await client.post(f"{base}/{ali['id']}/password", json={"password": "short"})).status_code == 422
    assert (await client.post(f"{base}/{ali['id']}/password", json={"password": "brand-new-pass"})).status_code == 204
    assert (await _login(client, "ali@store.com")).status_code == 401
    assert (await _login(client, "ali@store.com", "brand-new-pass")).status_code == 200

    # They can change it themselves, with the current one.
    r = await client.post("/api/me/password", json={"current_password": "wrong", "new_password": "another-pass-2"})
    assert r.status_code == 403
    r = await client.post("/api/me/password", json={"current_password": "brand-new-pass", "new_password": PW})
    assert r.status_code == 204 and (await client.get("/api/me")).status_code == 200

    # Deactivate: signed out at once and can't sign in; reactivate restores it.
    ali_cookies = dict(client.cookies)
    await _owner(client)
    r = await client.patch(f"{base}/{ali['id']}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    owner_cookies = dict(client.cookies)
    client.cookies.clear()
    client.cookies.update(ali_cookies)
    assert (await client.get("/api/me")).status_code == 401
    r = await _login(client, "ali@store.com")
    assert r.status_code == 403 and "deactivated" in r.json()["detail"]
    client.cookies.clear()
    client.cookies.update(owner_cookies)
    assert (await client.patch(f"{base}/{ali['id']}", json={"active": True})).json()["active"] is True
    assert (await _login(client, "ali@store.com")).status_code == 200

    # Remove: the account this organization created is deleted with it.
    await _owner(client)
    assert (await client.delete(f"{base}/{ali['id']}")).status_code == 204
    assert [m["role"] for m in (await client.get(base)).json()] == ["owner"]
    assert (await _login(client, "ali@store.com")).status_code == 401
    await _owner(client)
    assert (await client.post(base, json={"name": "Ali", "email": "ali@store.com", "password": PW})).status_code == 201


async def test_admins_and_owner_rules(client):
    me = await signup(client)
    base = f"/api/workspaces/{me['workspaces'][0]['id']}/members"
    admin = (
        await client.post(base, json={"name": "Admin", "email": "admin@store.com", "password": PW, "role": "admin"})
    ).json()  # noqa: E501
    editor = (await client.post(base, json={"name": "Ed", "email": "ed@store.com", "password": PW})).json()
    assert admin["permissions"]["integrations"] == "write" and editor["role"] == "member"

    await _login(client, "admin@store.com")
    # An admin manages editors and viewers, but not the owner or other admins, and can't mint admins.
    assert (await client.patch(f"{base}/{editor['id']}", json={"role": "viewer"})).status_code == 200
    assert (await client.patch(f"{base}/{editor['id']}", json={"role": "admin"})).status_code == 403
    assert (
        await client.post(base, json={"name": "a", "email": "a@store.com", "password": PW, "role": "admin"})
    ).status_code == 403  # noqa: E501
    assert (await client.delete(f"{base}/{me['user']['id']}")).status_code == 403
    assert (
        await client.post(f"{base}/{me['user']['id']}/password", json={"password": "hijack-pass-1"})
    ).status_code == 403  # noqa: E501
    listed = {m["email"]: m for m in (await client.get(base)).json()}
    assert not listed["sara@store.com"]["can_manage"] and listed["ed@store.com"]["can_manage"]

    # Someone with their own sign-up can't be added by email, so their password is never in play.
    await client.post("/api/auth/logout")
    await signup(client, email="omar@other.com", name="Omar")
    await _owner(client)
    assert (
        await client.post(base, json={"name": "Omar", "email": "omar@other.com", "password": PW})
    ).status_code == 409
