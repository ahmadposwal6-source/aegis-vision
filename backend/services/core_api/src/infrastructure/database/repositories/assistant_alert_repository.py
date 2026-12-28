"""The guided investigation of one alert (user story F-10.4): read-only stages, each with its input and output.

Every query runs in the caller's transaction, so Row-Level Security applies, and in a savepoint: a stage that fails is
reported as failed and does not stop the others."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from time import perf_counter
from typing import Any
from uuid import UUID

from assistant_engine import Citation
from assistant_engine.catalog import ALERT_TYPE_LABELS

from src.infrastructure.database.repositories.assistant_policy_repository import SqlPolicyRepository
from src.infrastructure.database.repositories.assistant_repository import (
    ALERT_WINDOW,
    _alert_label,
    _Base,
    _iso,
    _place,
    reference,
)
from src.infrastructure.database.repositories.incident_repository import SqlIncidentRepository

logger = logging.getLogger(__name__)

NEARBY = timedelta(minutes=30)
_POLICY_WORDS = {
    "WEAPON": "weapon armed threat gun knife",
    "FIGHT_VIOLENCE": "fight violence assault",
    "RESTRICTED_AREA": "restricted area unauthorized access entry",
}


@dataclass(slots=True)
class Stage:
    key: str
    title: str
    status: str  # DONE | NOTHING_FOUND | FAILED | WAITING
    summary: str
    arguments: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    citations: list[Citation] = field(default_factory=list)
    rows: int = 0
    latency_ms: float = 0.0


Found = tuple[str, dict[str, Any], list[Citation], int]  # summary, output, citations, rows


def _count(number: int, one: str) -> str:
    return f"{number} {one}{'' if number == 1 else 's'}"


class SqlAlertInvestigation(_Base):
    async def alert(self, alert_id: UUID) -> Any:
        """The alert with the case it is linked to that is still open, if any."""
        return await self._one(
            """SELECT a.id, a.alert_type, a.priority, a.status, a.confidence, a.camera_id, a.camera_name, a.building_id,
                      a.building_name, a.floor_name, a.area_name, a.detected_at, a.last_detected_at, a.created_at,
                      c.id AS case_id, c.number AS case_number
                 FROM alerts a
                 LEFT JOIN LATERAL (SELECT i.id, i.number FROM incident_alerts l JOIN incidents i ON i.id = l.incident_id
                                     WHERE l.alert_id = a.id AND i.status NOT IN ('RESOLVED', 'DISMISSED')
                                     ORDER BY i.created_at DESC LIMIT 1) c ON true
                WHERE a.id = :id AND a.organization_id = :org AND a.campus_id = :campus""",
            id=alert_id,
        )

    async def stages(self, alert: Any) -> list[Stage]:
        """The evidence stages in order. The recommendation is added by the use case."""
        steps: list[tuple[str, str, dict[str, Any], Callable[[Any], Awaitable[Found]]]] = [
            ("alert_facts", "Read the alert", {"alert": str(alert.id)}, self._facts),
            ("alert_response", "Check the response", {"alert": str(alert.id)}, self._response),
            ("nearby_events", "Look for related events", {"window_minutes": 30}, self._nearby),
            ("alert_evidence", "Check footage and evidence", {"alert": str(alert.id)}, self._evidence),
            ("policy_search", "Search the policy documents", {"words": _POLICY_WORDS[alert.alert_type]}, self._policy),
        ]
        return [await self._run(alert, *step) for step in steps]

    async def _run(
        self, alert: Any, key: str, title: str, arguments: dict[str, Any], step: Callable[[Any], Awaitable[Found]]
    ) -> Stage:
        started = perf_counter()
        try:
            async with self._session.begin_nested():
                summary, output, citations, rows = await step(alert)
            stage = Stage(key, title, "DONE" if rows else "NOTHING_FOUND", summary, arguments, output, citations, rows)
        except Exception as error:  # noqa: BLE001 - one failing stage must not end the investigation
            logger.warning("Investigation stage %s failed: %s: %s", key, type(error).__name__, str(error)[:300])
            stage = Stage(key, title, "FAILED", "This stage could not be completed.", arguments)
        stage.latency_ms = round((perf_counter() - started) * 1000, 1)
        return stage

    async def _facts(self, a: Any) -> Found:
        place = _place(a.building_name, a.floor_name, a.area_name) or "no location"
        sure = f", confidence {round(float(a.confidence) * 100)}%" if a.confidence is not None else ""
        kind = ALERT_TYPE_LABELS.get(a.alert_type, a.alert_type)
        output = {
            "type": a.alert_type, "priority": a.priority, "status": a.status, "camera": a.camera_name, "place": place,
            "confidence": None if a.confidence is None else float(a.confidence), "detected_at": _iso(a.detected_at),
            "last_detected_at": _iso(a.last_detected_at), "case": a.case_number and reference(a.case_number),
        }  # fmt: skip
        summary = f"Possible event: {kind} on {a.camera_name} ({place}){sure}. Status: {a.status.lower()}."
        return summary, output, [Citation.of("ALERT", a.id, _alert_label(a))], 1

    async def _response(self, a: Any) -> Found:
        row = await self._one(
            """SELECT count(*) AS guards, count(acknowledged_at) AS acknowledged, count(responding_at) AS responding,
                      count(*) FILTER (WHERE assessment = 'ADDITIONAL_GUARDS_REQUIRED') AS need_more,
                      count(*) FILTER (WHERE assessment = 'UNDER_CONTROL') AS under_control
                 FROM alert_recipients WHERE alert_id = :alert AND organization_id = :org AND campus_id = :campus""",
            alert=a.id,
        )
        output = {key: int(value) for key, value in row._mapping.items()}
        if not output["guards"]:
            return "No Guard received this alert.", output, [], 0
        summary = (
            f"{_count(output['guards'], 'Guard')} received it: {output['acknowledged']} acknowledged, "
            f"{output['responding']} responding, {output['under_control']} reported Under Control, "
            f"{output['need_more']} asked for more Guards."
        )
        return summary, output, [], output["guards"]

    async def _nearby(self, a: Any) -> Found:
        where = "(CAST(:building AS uuid) IS NULL OR x.building_id = CAST(:building AS uuid))"
        scope = "x.organization_id = :org AND x.campus_id = :campus"
        times = {"since": a.detected_at - NEARBY, "until": a.detected_at + NEARBY, "building": a.building_id}
        alerts = await self._rows(
            f"""SELECT x.id, x.alert_type, x.camera_name, x.detected_at FROM alerts x
                 WHERE {scope} AND {where} AND x.id <> :alert AND x.detected_at BETWEEN :since AND :until
                 ORDER BY x.detected_at LIMIT 20""",
            alert=a.id,
            **times,
        )
        reports = await self._rows(
            f"""SELECT x.id, x.report_type, COALESCE(x.occurred_at, x.created_at) AS at FROM manual_reports x
                 WHERE {scope} AND {where} AND COALESCE(x.occurred_at, x.created_at) BETWEEN :since AND :until
                 ORDER BY at LIMIT 20""",
            **times,
        )
        output = {
            "alerts": [{"id": str(r.id), "at": _iso(r.detected_at), "label": _alert_label(r)} for r in alerts],
            "manual_reports": [{"id": str(r.id), "at": _iso(r.at), "label": r.report_type} for r in reports],
        }
        citations = [Citation.of("ALERT", r.id, _alert_label(r)) for r in alerts[:5]]
        citations += [Citation.of("MANUAL_REPORT", r.id, f"Manual report · {r.report_type}") for r in reports[:5]]
        place = "the same building" if a.building_id else "the campus"
        summary = (
            f"{_count(len(alerts), 'other alert')} and {_count(len(reports), 'manual report')} within 30 minutes in {place}."
        )
        return summary, output, citations, len(alerts) + len(reports)

    async def _evidence(self, a: Any) -> Found:
        window = (a.camera_id, a.camera_name, a.detected_at - ALERT_WINDOW, a.last_detected_at + ALERT_WINDOW)
        gaps = await SqlIncidentRepository(self._session, self._actor).footage_gaps([window])
        saved = await self._one(
            """SELECT count(*) AS n FROM evidence_items WHERE alert_id = :alert AND organization_id = :org
                  AND campus_id = :campus""",
            alert=a.id,
        )
        output = {"footage_gaps": [str(g.issue) for g in gaps], "evidence_items": int(saved.n)}
        footage = (
            "Footage around the detection is incomplete or missing." if gaps else "Footage covers the detection."
        )
        return f"{footage} {_count(int(saved.n), 'evidence item')} saved.", output, [], 1

    async def _policy(self, a: Any) -> Found:
        found = await SqlPolicyRepository(self._session, self._actor).search(_POLICY_WORDS[a.alert_type], limit=2)
        if not found:
            return "No approved document covers this type of alert.", {"passages": []}, [], 0
        output = {"passages": [{"document": m.title, "page": m.page, "text": m.content} for m in found]}
        titles = {m.document_id: m.title for m in found}
        summary = " ".join(f"“{m.content}” ({m.title}, page {m.page})" for m in found)
        return summary, output, [Citation.of("POLICY", i, t) for i, t in titles.items()], len(found)
