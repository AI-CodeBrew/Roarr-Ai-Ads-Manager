from tests.conftest import signup


async def test_profile_org_and_workspaces(client):
    me = await signup(client)
    org_id = me["organizations"][0]["id"]
    ws_id = me["workspaces"][0]["id"]

    r = await client.patch("/api/me", json={"name": "  Sara   K  "})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Sara K"

    org = (await client.get(f"/api/organizations/{org_id}")).json()
    assert org["role"] == "owner" and [w["id"] for w in org["workspaces"]] == [ws_id]
    assert org["workspaces"][0]["member_count"] == 1 and org["workspaces"][0]["role"] == "owner"

    assert (await client.patch(f"/api/organizations/{org_id}", json={"name": "Glow Co"})).json()["name"] == "Glow Co"
    assert (await client.patch(f"/api/organizations/{org_id}", json={"name": "   "})).status_code == 422

    new = await client.post(f"/api/organizations/{org_id}/workspaces", json={"name": "UK store"})
    assert new.status_code == 201 and new.json()["role"] == "owner"
    me = (await client.get("/api/me")).json()
    assert [w["name"] for w in me["workspaces"]] == ["My workspace", "UK store"]

    renamed = await client.patch(f"/api/workspaces/{new.json()['id']}", json={"name": "UK"})
    assert renamed.json()["name"] == "UK"

    members = (await client.get(f"/api/workspaces/{ws_id}/members")).json()
    assert [(m["name"], m["role"]) for m in members] == [("Sara K", "owner")]

    # Someone else can't see or change any of it.
    await client.post("/api/auth/logout")
    await signup(client, email="other@store.com", name="Omar")
    assert (await client.get(f"/api/organizations/{org_id}")).status_code == 404
    assert (await client.post(f"/api/organizations/{org_id}/workspaces", json={"name": "x"})).status_code == 404
    assert (await client.patch(f"/api/workspaces/{ws_id}", json={"name": "x"})).status_code == 404
    assert (await client.get(f"/api/workspaces/{ws_id}/members")).status_code == 404


async def test_memory_files(client):
    ws_id = (await signup(client))["workspaces"][0]["id"]
    files = (await client.get(f"/api/workspaces/{ws_id}/memory")).json()
    assert [(f["name"], f["exists"]) for f in files] == [("agents", False), ("store-profile", False)]

    r = await client.put(f"/api/workspaces/{ws_id}/memory/store-profile", json={"content": "# Store profile\n"})
    assert r.status_code == 200 and r.json()["exists"]
    files = {f["name"]: f for f in (await client.get(f"/api/workspaces/{ws_id}/memory")).json()}
    assert files["store-profile"]["content"] == "# Store profile\n" and files["store-profile"]["modified_at"]
    assert files["store-profile"]["path"] == "/memories/store-profile.md"

    # Saved where the agent reads it (its /memories/ route).
    from app.runtime import get_runtime

    item = await get_runtime().store.aget(("workspaces", ws_id, "memories"), "/store-profile.md")
    assert item is not None and item.value["content"] == "# Store profile\n"

    # Emptying a file deletes it; unknown names are rejected.
    await client.put(f"/api/workspaces/{ws_id}/memory/store-profile", json={"content": "  "})
    assert not {f["name"]: f for f in (await client.get(f"/api/workspaces/{ws_id}/memory")).json()}["store-profile"][
        "exists"
    ]
    assert (await client.put(f"/api/workspaces/{ws_id}/memory/secrets", json={"content": "x"})).status_code == 422


async def test_conversation_list_marks_running(client):
    ws_id = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws_id}/conversations", json={})).json()
    rows = (await client.get(f"/api/workspaces/{ws_id}/conversations")).json()
    assert rows[0]["id"] == conv["id"] and rows[0]["running"] is False
