"""Person detection history (migration 0040; user stories F-1, F-1.2): worker intake, filters by camera and period,
repeated requests, switched-off cameras, roles, campus isolation and expiry."""

# ruff: noqa: F811  (imported fixtures are used as test parameters)

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from httpx import AsyncClient

from tests.integration.test_alert_operations import SERVICE, ops_client  # noqa: F401  (a fixture)
from tests.integration.test_alerts import ok, site  # noqa: F401  (site is a fixture)
from tests.integration.test_ownership_and_deletion import count, headers, ucp  # noqa: F401
from tests.integration.test_person_search import camera_a_runs_reid, second_camera  # noqa: F401  (opts the camera in)

API = "/api/v1"
NOW = datetime.now(UTC).replace(microsecond=0)


def point(track: int, at: datetime, x: float = 0.1, confidence: float = 0.8) -> dict[str, Any]:
    return {"track_id": track, "seen_at": at.isoformat(), "x1": x, "y1": 0.2, "x2": x + 0.1, "y2": 0.6,
            "confidence": confidence}  # fmt: skip


async def send(client: AsyncClient, camera: UUID, run: UUID, points: list[dict[str, Any]]):  # type: ignore[no-untyped-def]
    return await client.post(
        f"{API}/internal/person-tracks",
        json={"camera_id": str(camera), "run_id": str(run), "points": points},
        headers=SERVICE,
    )


async def test_history_is_filtered_by_camera_and_period(
    ops_client: AsyncClient, site: dict[str, Any], owner_query
) -> None:
    client, supervisor, run = ops_client, site["sa"], uuid4()
    gate, corridor = site["camera_a"], second_camera(owner_query, site)
    old, recent = NOW - timedelta(hours=3), NOW - timedelta(minutes=5)
    first = [point(1, old), point(1, old + timedelta(seconds=4), 0.3, 0.95), point(2, recent)]
    response = await send(client, gate, run, first)
    assert response.status_code == 201 and response.json() == {"recorded": 3}
    assert (await send(client, gate, run, first)).json() == {"recorded": 0}  # a repeated request changes nothing
    await send(client, corridor, uuid4(), [point(1, recent)])

    everything = await ok(client, supervisor, "GET", "/person-tracks")
    assert everything["total"] == 3
    of_gate = await ok(client, supervisor, "GET", f"/person-tracks?camera_id={gate}")
    assert [t["track_id"] for t in of_gate["items"]] == [2, 1]
    oldest = of_gate["items"][1]
    assert oldest["camera_name"] == "Gate" and oldest["max_confidence"] == 0.95
    seen = [datetime.fromisoformat(oldest[k]) for k in ("first_seen_at", "last_seen_at")]
    assert seen == [old, old + timedelta(seconds=4)]

    async def between(since: datetime, until: datetime) -> list[int]:
        response = await client.get(
            f"{API}/person-tracks",
            params={"camera_id": str(gate), "since": since.isoformat(), "until": until.isoformat()},
            headers=headers(supervisor),
        )
        assert response.status_code == 200, response.text
        return [t["track_id"] for t in response.json()["items"]]

    assert await between(old - timedelta(minutes=1), old + timedelta(minutes=1)) == [1]
    assert await between(old + timedelta(seconds=2), old + timedelta(seconds=3)) == [1]  # still in view
    assert await between(old + timedelta(minutes=1), old + timedelta(minutes=2)) == []
    page = await ok(client, supervisor, "GET", "/person-tracks?limit=1&offset=2")
    assert page["total"] == 3 and len(page["items"]) == 1
    backwards = await client.get(
        f"{API}/person-tracks",
        params={"since": NOW.isoformat(), "until": old.isoformat()},
        headers=headers(supervisor),
    )
    assert backwards.status_code == 422 and backwards.json()["code"] == "INVALID_PERIOD"


async def test_a_new_worker_run_never_continues_an_old_track(ops_client: AsyncClient, site: dict[str, Any]) -> None:
    for run in (uuid4(), uuid4()):
        assert (await send(ops_client, site["camera_a"], run, [point(1, NOW)])).status_code == 201
    assert (await ok(ops_client, site["a"], "GET", "/person-tracks"))["total"] == 2


async def test_intake_needs_the_service_token_a_known_camera_and_human_detection(
    ops_client: AsyncClient, site: dict[str, Any], owner_execute, owner_query
) -> None:
    client, camera = ops_client, site["camera_a"]
    body = {"camera_id": str(camera), "run_id": str(uuid4()), "points": [point(1, NOW)]}
    assert (await client.post(f"{API}/internal/person-tracks", json=body)).status_code in (401, 403)
    assert (await send(client, uuid4(), uuid4(), [point(1, NOW)])).status_code == 404
    outside = {**point(1, NOW), "x2": 1.5}
    assert (await send(client, camera, uuid4(), [outside])).status_code == 422
    owner_execute("UPDATE camera_ai_settings SET human_detection = false WHERE camera_id = %(c)s", {"c": camera})
    refused = await send(client, camera, uuid4(), [point(1, NOW)])
    assert refused.status_code == 409 and refused.json()["code"] == "HUMAN_DETECTION_DISABLED"
    assert count(owner_query, "SELECT 1 FROM person_tracks") == 0


async def test_only_staff_of_the_same_campus_see_it(ops_client: AsyncClient, site: dict[str, Any]) -> None:
    client = ops_client
    await send(client, site["camera_a"], uuid4(), [point(1, NOW)])
    assert (await ok(client, site["a"], "GET", "/person-tracks"))["total"] == 1
    assert (await ok(client, site["b"], "GET", "/person-tracks"))["total"] == 0  # another campus
    assert (await client.get(f"{API}/person-tracks", headers=headers(site["ga"]))).status_code == 403
    assert (await client.get(f"{API}/person-tracks")).status_code == 401


async def test_history_expires_with_the_recordings(ops_client: AsyncClient, site: dict[str, Any], owner_query) -> None:
    client, camera = ops_client, site["camera_a"]
    await send(client, camera, uuid4(), [point(1, NOW - timedelta(days=8)), point(2, NOW)])
    purged = await client.post(f"{API}/internal/person-tracks/purge-expired", headers=SERVICE)
    assert purged.status_code == 200 and purged.json() == {"deleted": 1}
    assert count(owner_query, "SELECT 1 FROM person_tracks") == 1 and count(owner_query, "SELECT 1 FROM person_track_points") == 1
