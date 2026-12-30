import pytest


@pytest.mark.asyncio
async def test_session_crud_pin_share_revoke_and_export(auth_client):
    client, _user, _pw, _csrf = auth_client

    # Create two sessions
    s1 = (await client.post("/api/v1/sessions", json={"title": "First Consult"})).json()
    s2 = (await client.post("/api/v1/sessions", json={"title": "Second Consult"})).json()

    # Rename s1
    renamed = await client.patch(f"/api/v1/sessions/{s1['id']}/rename", json={"title": "Sergel Price Check"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Sergel Price Check"

    # Pin s1 -> should appear first in list
    pinned = await client.post(f"/api/v1/sessions/{s1['id']}/pin")
    assert pinned.status_code == 200
    assert pinned.json()["is_pinned"] is True

    listing = (await client.get("/api/v1/sessions")).json()
    assert listing[0]["id"] == s1["id"]

    # Share s1 -> publicly readable without cookies!
    shared = (await client.post(f"/api/v1/sessions/{s1['id']}/share")).json()
    share_id = shared["share_id"]
    assert share_id

    pub = await client.get(f"/api/v1/sessions/public/{share_id}")
    assert pub.status_code == 200
    assert pub.json()["title"] == "Sergel Price Check"

    # Listed in shared links
    links = (await client.get("/api/v1/sessions/shared-links")).json()
    assert any(item["share_id"] == share_id for item in links)

    # Revoke share link -> public view now returns 404
    rev = await client.delete(f"/api/v1/sessions/{s1['id']}/share")
    assert rev.status_code == 200
    pub_after = await client.get(f"/api/v1/sessions/public/{share_id}")
    assert pub_after.status_code == 404

    # Real JSON data export
    exp = await client.get("/api/v1/sessions/export")
    assert exp.status_code == 200
    assert exp.json()["session_count"] >= 2

    # Delete s2
    dl = await client.delete(f"/api/v1/sessions/{s2['id']}")
    assert dl.status_code == 200
