import pytest


@pytest.mark.asyncio
async def test_directory_filters_pagination_and_brand_detail(client):
    # 1. Filters endpoint
    f_resp = await client.get("/api/v1/medicines/filters")
    assert f_resp.status_code == 200
    f_data = f_resp.json()
    assert "Allopathic" in f_data["types"]
    assert len(f_data["dosage_forms"]) >= 10
    assert len(f_data["manufacturers"]) >= 20

    # 2. Directory search + pagination + price sort
    d_resp = await client.get(
        "/api/v1/medicines/directory",
        params={"q": "Sergel", "sort_by": "unit_price", "sort_dir": "asc", "page": 1, "page_size": 10},
    )
    assert d_resp.status_code == 200
    d_data = d_resp.json()
    assert d_data["total"] >= 1
    assert len(d_data["items"]) >= 1
    brand_id = d_data["items"][0]["id"]

    # 2b. Deterministic non-overlapping page boundary & out-of-range page clamping
    p1 = (
        await client.get(
            "/api/v1/medicines/directory",
            params={"sort_by": "unit_price", "sort_dir": "asc", "page": 1, "page_size": 10},
        )
    ).json()
    p2 = (
        await client.get(
            "/api/v1/medicines/directory",
            params={"sort_by": "unit_price", "sort_dir": "asc", "page": 2, "page_size": 10},
        )
    ).json()
    p1_ids = {item["id"] for item in p1["items"]}
    p2_ids = {item["id"] for item in p2["items"]}
    assert len(p1_ids) == 10 and len(p2_ids) == 10
    assert p1_ids.isdisjoint(p2_ids)

    clamped = (
        await client.get(
            "/api/v1/medicines/directory",
            params={"q": "Sergel", "page": 500, "page_size": 10},
        )
    ).json()
    assert clamped["page"] == clamped["total_pages"]
    assert len(clamped["items"]) >= 1

    # 3. Full 29-field brand detail monograph
    b_resp = await client.get(f"/api/v1/medicines/brands/{brand_id}")
    assert b_resp.status_code == 200
    b_data = b_resp.json()
    assert b_data["id"] == brand_id
    assert "esomeprazole" in b_data["generic_name"].lower()
    assert len(b_data["indications"]) > 20
    assert len(b_data["alternate_brands"]) >= 1
    assert "distribution" in b_data["rating_summary"]


@pytest.mark.asyncio
async def test_half_star_reviews_crud_and_live_rating_aggregation(auth_client):
    client, _user, _pw, _csrf = auth_client

    # Grab a real brand from directory
    d_resp = await client.get("/api/v1/medicines/directory", params={"q": "Napa", "page_size": 5})
    assert d_resp.status_code == 200
    brand_id = d_resp.json()["items"][0]["id"]

    # 1. Invalid non-0.5 step rating rejected (422)
    bad_resp = await client.post(
        f"/api/v1/reviews/brand/{brand_id}",
        json={"rating": 3.3, "comment": "Invalid fractional rating"},
    )
    assert bad_resp.status_code == 422

    # 2. Create 4.5 half-star review
    c_resp = await client.post(
        f"/api/v1/reviews/brand/{brand_id}",
        json={"rating": 4.5, "comment": "Very effective for fever and affordable in Bangladesh."},
    )
    assert c_resp.status_code == 201, c_resp.text
    created = c_resp.json()
    assert created["rating"] == 4.5
    assert created["is_owner"] is True
    review_id = created["id"]

    # 3. Duplicate review blocked (409)
    dup_resp = await client.post(
        f"/api/v1/reviews/brand/{brand_id}",
        json={"rating": 5.0, "comment": "Second duplicate review"},
    )
    assert dup_resp.status_code == 409

    # 4. Appears in /reviews/me and brand detail rating summary
    me_resp = await client.get("/api/v1/reviews/me")
    assert me_resp.status_code == 200
    assert any(r["id"] == review_id and r["rating"] == 4.5 for r in me_resp.json())

    detail_resp = await client.get(f"/api/v1/medicines/brands/{brand_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["rating_summary"]["review_count"] >= 1
    assert detail["my_review"]["id"] == review_id

    # 5. Update to 3.5 half-star
    u_resp = await client.patch(
        f"/api/v1/reviews/{review_id}",
        json={"rating": 3.5, "comment": "Updated review note after second course."},
    )
    assert u_resp.status_code == 200
    assert u_resp.json()["rating"] == 3.5

    # 6. Delete review and confirm gone
    del_resp = await client.delete(f"/api/v1/reviews/{review_id}")
    assert del_resp.status_code == 200
    me_after = await client.get("/api/v1/reviews/me")
    assert all(r["id"] != review_id for r in me_after.json())
