import json

import pytest

from app.services.agent import detect_safety_flags, is_pure_greeting


def test_greeting_matcher_does_not_hijack_medicine_names():
    # Pure greetings match
    assert is_pure_greeting("Hi") is True
    assert is_pure_greeting("hello!") is True
    assert is_pure_greeting("হ্যালো") is True
    assert is_pure_greeting("Assalamu Alaikum") is True

    # v1 bug regressions — words containing "hi" MUST NEVER trigger greeting!
    assert is_pure_greeting("What is Histacin used for?") is False
    assert is_pure_greeting("Side effects of Antihistamine") is False
    assert is_pure_greeting("Thiamine 100 mg dosage") is False
    assert is_pure_greeting("Which gastric medicine is cheapest?") is False


def test_emergency_safety_flag_detection():
    assert "EMERGENCY_CARDIAC_RESPIRATORY" in detect_safety_flags(
        "I have severe chest pain and difficulty breathing"
    )
    assert "EMERGENCY_OVERDOSE" in detect_safety_flags(
        "I accidentally took too many paracetamol tablets"
    )
    assert "EMERGENCY_CARDIAC_RESPIRATORY" in detect_safety_flags("আমার বুকে ব্যথা এবং শ্বাসকষ্ট হচ্ছে")
    assert detect_safety_flags("What is the price of Sergel 20 mg?") == []


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events = []
    for block in raw_text.split("\n\n"):
        if not block.strip():
            continue
        ev = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev, json.loads("\n".join(data_lines))))
    return events


@pytest.mark.asyncio
async def test_live_sse_streaming_rag_medicine_cards_feedback_and_regen(auth_client):
    client, _user, _pw, _csrf = auth_client

    # 1. Stream a real medicine query (Dual Response off for deterministic speed, then verify cards & citations!)
    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "query": "What is the generic name and price of Sergel 20 mg?",
            "model": "auto",
            "dual_response": False,
            "language": "en",
        },
        timeout=45.0,
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    ev_names = [e[0] for e in events]
    assert "session" in ev_names
    assert "retrieval" in ev_names
    assert "rag_delta" in ev_names
    assert "done" in ev_names

    session_ev = next(d for name, d in events if name == "session")
    retrieval_ev = next(d for name, d in events if name == "retrieval")
    done_ev = next(d for name, d in events if name == "done")
    full_text = "".join(d.get("delta", "") for name, d in events if name == "rag_delta")

    assert len(retrieval_ev["medicine_cards"]) >= 1
    assert any("sergel" in c["name"].lower() for c in retrieval_ev["medicine_cards"])
    assert len(retrieval_ev["citations"]) >= 1
    assert "esomeprazole" in full_text.lower()

    # 2. Submit persisted thumbs-up feedback
    msg_id = done_ev["message_id"]
    fb = await client.post(
        f"/api/v1/chat/messages/{msg_id}/feedback",
        json={"rating": "up", "comment": "Accurate BDT price"},
    )
    assert fb.status_code == 200

    # 3. Verify persisted session detail includes medicine_cards + feedback!
    detail = (await client.get(f"/api/v1/sessions/{session_ev['session_id']}")).json()
    assistant_msgs = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert assistant_msgs[0]["user_feedback"] == "up"
    assert len(assistant_msgs[0]["medicine_cards"]) >= 1

    # 4. Multi-turn memory follow-up ("What are its side effects?" without repeating Sergel!)
    followup = await client.post(
        "/api/v1/chat/stream",
        json={
            "query": "What are its common side effects?",
            "session_id": session_ev["session_id"],
            "model": "auto",
            "dual_response": False,
            "language": "en",
        },
        timeout=45.0,
    )
    assert followup.status_code == 200
    fu_events = _parse_sse(followup.text)
    fu_retrieval = next(d for name, d in fu_events if name == "retrieval")
    fu_cards = fu_retrieval["medicine_cards"]
    assert len(fu_cards) >= 1
    assert all(
        "sergel" in c["name"].lower() or "esomeprazole" in c["generic_name"].lower()
        for c in fu_cards
    ), f"Unexpected off-topic cards on follow-up: {[c['name'] for c in fu_cards]}"
    fu_text = "".join(d.get("delta", "") for name, d in fu_events if name == "rag_delta")
    assert len(fu_text) > 30
    assert any(
        kw in fu_text.lower()
        for kw in ("headache", "diarrhea", "diarrhoea", "nausea", "esomeprazole", "abdominal", "side effect")
    )

    # 5. Persisted Regenerate (creates version_index=2 under same branch_group_id)
    regen = await client.post(
        "/api/v1/chat/regenerate",
        json={
            "message_id": msg_id,
            "model": "auto",
            "dual_response": False,
            "language": "en",
        },
        timeout=45.0,
    )
    assert regen.status_code == 200
    regen_events = _parse_sse(regen.text)
    regen_done = next(d for name, d in regen_events if name == "done")
    assert regen_done["version_index"] == 2
    assert regen_done["branch_group_id"] == done_ev["branch_group_id"]

    # 6. Persisted User Message Edit (creates sibling user branch v2 + fresh AI answer)
    edit_resp = await client.post(
        "/api/v1/chat/edit",
        json={
            "message_id": session_ev["user_message_id"],
            "content": "What is the generic name and price of Napa Extra?",
            "model": "auto",
            "dual_response": False,
            "language": "en",
        },
        timeout=45.0,
    )
    assert edit_resp.status_code == 200
    edit_events = _parse_sse(edit_resp.text)
    edit_sess = next(d for name, d in edit_events if name == "session")
    edit_done = next(d for name, d in edit_events if name == "done")
    edit_text = "".join(d.get("delta", "") for name, d in edit_events if name == "rag_delta")
    assert edit_sess["user_version_index"] == 2
    assert edit_sess["user_branch_group_id"] == session_ev["user_branch_group_id"]
    assert edit_done["parent_id"] == edit_sess["user_message_id"]
    assert "paracetamol" in edit_text.lower()

    # 7. Verify pure greeting streams immediately without LLM failure
    greet_resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "query": "Hello!",
            "session_id": session_ev["session_id"],
            "model": "auto",
            "dual_response": False,
        },
        timeout=15.0,
    )
    assert greet_resp.status_code == 200
    greet_events = _parse_sse(greet_resp.text)
    assert any(name == "done" and d["provider_name"] == "System" for name, d in greet_events)
