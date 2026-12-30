import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_root_redirects_to_frontend_and_head_ok(client: AsyncClient):
    from app.core.config import get_settings

    head_resp = await client.head("/")
    assert head_resp.status_code == 200

    get_resp = await client.get("/", follow_redirects=False)
    assert get_resp.status_code == 302
    assert get_resp.headers.get("location") == get_settings().frontend_url


@pytest.mark.asyncio
async def test_health_reports_full_medex_catalog(client: AsyncClient):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["redis"] == "connected"
    assert body["langfuse"] == "connected"
    assert body["catalog"]["brands"] == 25481
    assert body["catalog"]["generics"] == 1950
    assert body["catalog"]["manufacturers"] == 288
    assert body["catalog"]["clinical_chunks"] == 14040
    assert body["catalog"]["embedded_chunks"] == 14040


@pytest.mark.asyncio
async def test_exact_and_fuzzy_brand_search(client: AsyncClient):
    # Exact brand + strength search
    resp = await client.get("/api/v1/medicines/search", params={"q": "Sergel 20 mg"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    assert any("sergel" in item["name"].lower() for item in data["items"])
    assert any("esomeprazole" in item["generic_name"].lower() for item in data["items"])

    # Typo-tolerant pg_trgm fuzzy search ("Sargel" -> "Sergel")
    fuzzy = await client.get("/api/v1/medicines/search", params={"q": "Sargel"})
    assert fuzzy.status_code == 200
    assert any("sergel" in item["name"].lower() for item in fuzzy.json()["items"])


@pytest.mark.asyncio
async def test_alternate_brands_sorted_by_lowest_price(client: AsyncClient):
    resp = await client.get(
        "/api/v1/medicines/alternates",
        params={"query": "Sergel", "dosage_form": "Capsule", "sort_by": "price_asc", "limit": 10},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["generic_name"] == "Esomeprazole"
    assert data["total_found"] >= 5
    prices = [item["unit_price_bdt"] for item in data["items"] if item["unit_price_bdt"] is not None]
    assert len(prices) >= 3
    assert prices == sorted(prices)


@pytest.mark.asyncio
async def test_generic_monograph_and_drug_interactions(client: AsyncClient):
    mono = await client.get("/api/v1/medicines/generics/Paracetamol")
    assert mono.status_code == 200
    m = mono.json()
    assert m["name"] == "Paracetamol"
    assert m["brand_count"] > 50
    assert len(m["indications"]) > 20

    inter = await client.post(
        "/api/v1/medicines/interactions",
        json={"medicines": ["Aspirin", "Warfarin"]},
    )
    assert inter.status_code == 200
    res = inter.json()
    assert len(res["resolved_medicines"]) == 2
    assert len(res["general_monograph_notes"]) == 2
