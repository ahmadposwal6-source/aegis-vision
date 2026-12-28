"""Migration 0041: assistant actions that a person approves (user story F-10.2) and policy documents (F-10.3)."""

# ruff: noqa: F811  (imported fixtures are used as test parameters)

from typing import Any

from httpx import AsyncClient

from tests.integration.test_alerts import new_alert, ok, site  # noqa: F401  (site is a fixture)
from tests.integration.test_assistant import answer, ask
from tests.integration.test_ownership_and_deletion import headers, one, ucp  # noqa: F401

API = "/api/v1"
POLICY = b"Visitors must wear a badge at all times.\n\nIn a fire, guards open gate four and call the fire brigade."


async def new_case(client: AsyncClient, site: dict[str, Any]) -> dict[str, Any]:
    case: dict[str, Any] = await ok(
        client, site["a"], "POST", "/incidents", {"title": "Lobby case", "priority": "HIGH"}
    )
    return case


async def decide(client: AsyncClient, user: dict[str, Any], proposal: str, what: str, **body: Any):  # type: ignore[no-untyped-def]
    return await client.post(f"{API}/assistant/proposals/{proposal}/{what}", json=body, headers=headers(user))


def status_of(owner_query, case: dict[str, Any]) -> str:
    status: str = one(owner_query, "SELECT status FROM incidents WHERE id = %(i)s", i=case["id"])
    return status


async def test_a_status_change_happens_only_once_and_only_after_approval(
    registration_client: AsyncClient, site: dict[str, Any], owner_query
) -> None:
    client, supervisor = registration_client, site["sa"]
    case = await new_case(client, site)
    exchange = await ask(client, supervisor, f"Please resolve {case['reference']}")
    proposal = exchange["proposal"]
    assert proposal["action"] == "CHANGE_STATUS" and proposal["to_status"] == "RESOLVED"
    assert "approve" in answer(exchange)["content"] and status_of(owner_query, case) == "OPEN"

    for stranger in (site["a"], site["b"]):  # another member of staff, another campus
        assert (await decide(client, stranger, proposal["id"], "approve", note="x")).status_code == 404
    assert (await decide(client, site["ga"], proposal["id"], "approve", note="x")).status_code == 403
    refused = await decide(client, supervisor, proposal["id"], "approve")
    assert refused.status_code == 422 and refused.json()["code"] == "NOTE_REQUIRED"
    chat = await ok(client, supervisor, "GET", f"/assistant/sessions/{exchange['session_id']}")
    assert [p["status"] for p in chat["proposals"]] == ["PENDING"] and status_of(owner_query, case) == "OPEN"

    done = await decide(client, supervisor, proposal["id"], "approve", note="Checked on site")
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
    assert status_of(owner_query, case) == "RESOLVED"
    again = await decide(client, supervisor, proposal["id"], "approve", note="again")
    assert again.status_code == 409 and again.json()["code"] == "ASSISTANT_PROPOSAL_DECIDED"
    actions = [r[0] for r in owner_query(
        "SELECT action FROM organization_audit_logs WHERE target_id = %(i)s AND action LIKE 'ASSISTANT%%' "
        "ORDER BY occurred_at", {"i": case["id"]},
    )]  # fmt: skip
    assert actions == ["ASSISTANT_ACTION_PROPOSED", "ASSISTANT_ACTION_APPROVED"]


async def test_a_rejected_note_is_never_written(
    registration_client: AsyncClient, site: dict[str, Any], owner_query
) -> None:
    client, admin = registration_client, site["a"]
    case = await new_case(client, site)
    notes = "SELECT count(*) FROM incident_events WHERE incident_id = %(i)s AND kind = 'NOTE_ADDED'"
    first = await ok(client, admin, "POST", f"/assistant/incidents/{case['id']}/investigate")
    assert first["proposal"]["action"] == "ADD_NOTE"
    second = await ok(client, admin, "POST", f"/assistant/incidents/{case['id']}/investigate")
    chat = await ok(client, admin, "GET", f"/assistant/sessions/{second['session']['id']}")
    assert [p["status"] for p in chat["proposals"]] == ["REPLACED", "PENDING"]
    assert (await decide(client, admin, second["proposal"]["id"], "reject")).json()["status"] == "REJECTED"
    assert (await decide(client, admin, second["proposal"]["id"], "approve")).status_code == 409
    assert one(owner_query, notes, i=case["id"]) == 0
    asked = await ask(client, admin, f"Add a note to {case['reference']}: Camera was cleaned")
    assert (await decide(client, admin, asked["proposal"]["id"], "approve")).status_code == 200
    assert one(owner_query, notes, i=case["id"]) == 1


async def add(client: AsyncClient, user: dict[str, Any], title: str = "Gate policy", data: bytes = POLICY):  # type: ignore[no-untyped-def]
    return await client.post(
        f"{API}/assistant/policies", data={"title": title}, files={"file": ("gate.txt", data)}, headers=headers(user)
    )


async def test_admins_manage_documents_and_the_assistant_quotes_them(
    registration_client: AsyncClient, site: dict[str, Any]
) -> None:
    client, admin, supervisor = registration_client, site["a"], site["sa"]
    question = "What does our policy say about a fire?"
    assert answer(await ask(client, supervisor, question))["insufficient_evidence"] is True
    assert (await add(client, supervisor)).status_code == 403
    added = await add(client, admin)
    assert added.status_code == 201, added.text
    assert (await add(client, admin, "Same again")).json()["code"] == "POLICY_ALREADY_ADDED"
    assert [d["title"] for d in await ok(client, supervisor, "GET", "/assistant/policies")] == ["Gate policy"]

    reply = answer(await ask(client, supervisor, question))
    assert "guards open gate four" in reply["content"] and "Gate policy, page 1" in reply["content"]
    assert [c["entity_type"] for c in reply["citations"]] == ["POLICY"]
    unrelated = answer(await ask(client, supervisor, "What is the procedure for helicopters?"))
    assert unrelated["insufficient_evidence"] is True and unrelated["citations"] == []

    assert await ok(client, site["b"], "GET", "/assistant/policies") == []  # another campus
    assert answer(await ask(client, site["b"], question))["insufficient_evidence"] is True
    url = f"{API}/assistant/policies/{added.json()['id']}"
    assert (await client.delete(url, headers=headers(supervisor))).status_code == 403
    assert (await client.delete(url, headers=headers(site["b"]))).status_code == 404
    assert (await client.delete(url, headers=headers(admin))).status_code == 204
    assert answer(await ask(client, supervisor, question))["insufficient_evidence"] is True


async def test_an_alert_is_investigated_stage_by_stage(
    registration_client: AsyncClient, site: dict[str, Any], owner_query
) -> None:
    client, supervisor = registration_client, site["sa"]
    await add(client, site["a"], "Weapon policy", b"If a weapon is seen, lock the doors and call the police.")
    alert = await new_alert(client, site["camera_a"])
    url = f"/assistant/alerts/{alert}/investigate"
    before = one(owner_query, "SELECT updated_at FROM alerts WHERE id = %(i)s", i=alert)

    exchange = await ok(client, supervisor, "POST", url)
    message = exchange["assistant_message"]
    [block] = [b for b in message["blocks"] if b["type"] == "stages"]
    assert [s["title"] for s in block["items"]] == [
        "Read the alert", "Check the response", "Look for related events", "Check footage and evidence",
        "Search the policy documents", "Recommend next steps",
    ]  # fmt: skip
    assert "FAILED" not in [s["status"] for s in block["items"]] and block["items"][-1]["status"] == "DONE"
    assert "lock the doors" in block["items"][4]["summary"] and "Possible event" in message["content"]
    calls = {c["tool"]: c for c in message["tool_calls"]}
    assert calls["alert_facts"]["arguments"] == {"alert": alert} and calls["alert_facts"]["output"]["type"] == "WEAPON"
    assert calls["alert_evidence"]["output"]["footage_gaps"] and calls["policy_search"]["output"]["passages"]
    assert exchange["proposal"] is None  # no case to write to
    assert one(owner_query, "SELECT updated_at FROM alerts WHERE id = %(i)s", i=alert) == before  # it only reads

    case = await ok(client, site["a"], "POST", "/incidents", {"title": "Weapon", "priority": "HIGH", "alert_ids": [alert]})
    linked = await ok(client, supervisor, "POST", url)
    assert linked["proposal"]["incident_id"] == case["id"] and linked["proposal"]["status"] == "PENDING"
    assert linked["assistant_message"]["blocks"][0]["items"][-1]["status"] == "WAITING"

    for stranger, code in ((site["b"], 404), (site["ga"], 403)):  # another campus, a Guard
        assert (await client.post(f"{API}{url}", headers=headers(stranger))).status_code == code
