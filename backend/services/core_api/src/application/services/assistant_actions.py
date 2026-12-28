"""Which change the assistant may propose for a request (user story F-10.2). Only adding a note to a case and changing a
case's status; everything else stays refused. A proposal does nothing until a person approves it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

CASE_REFERENCE = re.compile(r"\bINC-0*(\d{1,9})\b", re.IGNORECASE)
_NOTE = re.compile(r"\b(?:add|write)\s+(?:a\s+)?note\b[^:]*:\s*(?P<text>\S.*)", re.IGNORECASE | re.DOTALL)
_STATUS_WORDS = (
    (re.compile(r"\b(?:close|resolve|resolved)\b", re.IGNORECASE), "RESOLVED"),
    (re.compile(r"\b(?:dismiss|dismissed)\b", re.IGNORECASE), "DISMISSED"),
    (re.compile(r"\bunder\s+investigation\b", re.IGNORECASE), "UNDER_INVESTIGATION"),
)
MAX_NOTE = 2000


@dataclass(frozen=True, slots=True)
class ProposedAction:
    action: str  # ADD_NOTE or CHANGE_STATUS
    note: str | None = None
    to_status: str | None = None


def case_number(text: str) -> int | None:
    """The only case named in ``text``; None when it names none or several (never guess which one is meant)."""
    numbers = {int(n) for n in CASE_REFERENCE.findall(text)}
    return numbers.pop() if len(numbers) == 1 else None


def names_a_case(text: str) -> bool:
    return CASE_REFERENCE.search(text) is not None


def proposal_for(request: str) -> ProposedAction | None:
    note = _NOTE.search(request)
    if note is not None:
        return ProposedAction("ADD_NOTE", note=note["text"].strip()[:MAX_NOTE])
    found = {status for pattern, status in _STATUS_WORDS if pattern.search(request)}
    return ProposedAction("CHANGE_STATUS", to_status=found.pop()) if len(found) == 1 else None


def alert_advice(status: str, *, linked: bool, outputs: dict[str, dict[str, Any]]) -> list[str]:
    """Next steps for an investigated alert, each from a recorded fact. A stage that failed gives no advice."""
    advice: list[str] = []
    is_open = status not in ("RESOLVED", "DISMISSED")
    response = outputs.get("alert_response")
    if response is not None and is_open:
        if response["need_more"]:
            advice.append("Escalate the alert: a Guard asked for more Guards.")
        elif not response["acknowledged"]:
            advice.append("Escalate the alert or call a Guard: nobody has acknowledged it yet.")
    evidence = outputs.get("alert_evidence")
    if evidence is not None:
        if evidence["footage_gaps"]:
            advice.append("Check the camera: footage around the detection is missing or incomplete.")
        elif not evidence["evidence_items"]:
            advice.append("Review the footage and save the clip as evidence before it expires.")
    if not linked and is_open:
        advice.append("If the event is real, open a case from this alert.")
    if is_open:
        advice.append("Confirm the event or mark it as a false alarm after a person has checked it.")
    return advice or ["No further step is suggested by the records."]
