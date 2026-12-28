"""AI Investigation & Security Analytics Chatbot use cases (decision D-027).

A question is stored, answered by the ``assistant_engine`` with the read-only tools of the caller's own request
transaction (Row-Level Security), stored with its citations, tool calls and context, and audited: one
``ASSISTANT_QUERY`` record and one ``ASSISTANT_TOOL_CALL`` record per tool (tool name, sanitised arguments, outcome,
rows, latency — never secrets). The chatbot itself never changes an alert, case or anything else.

Proposed actions (user story F-10.2): asked for a note or a status change of one case, or after an investigation, it
stores a *proposal*. Only the chat's owner can approve it; the change then runs through the normal case use case as that
person, in the same transaction as the decision, so it happens once or not at all.

Policy questions (user story F-10.3) are answered with quotes from the organization's own approved documents.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID

from assistant_engine import AssistantEngine
from assistant_engine.guardrails import classify_request, redact
from assistant_engine.types import bounded_output

from src.application.services import assistant_actions, policy_text
from src.application.use_cases.incident_use_cases import IncidentService

from src.domain.entities.incident import IncidentStatus
from src.domain.entities.user import User
from src.domain.exceptions.domain_errors import Conflict, NotFound, ValidationFailed
from src.infrastructure.database.repositories.assistant_alert_repository import SqlAlertInvestigation, Stage
from src.infrastructure.database.repositories.assistant_policy_repository import (
    ProposalRow,
    SqlPolicyRepository,
    SqlProposalRepository,
)
from src.infrastructure.database.repositories.assistant_repository import (
    MessageRow,
    SessionRow,
    SqlAssistantRepository,
    SqlAssistantTools,
)
from src.infrastructure.database.repositories.audit_log_repository import SqlOrganizationAuditLog
from src.infrastructure.database.unit_of_work import SqlTransaction

MAX_MESSAGES = 400
DEFAULT_TITLE = "New chat"
_TARGET = "ASSISTANT_SESSION"


def _title_from(question: str) -> str:
    words = " ".join(question.split())
    return words if len(words) <= 80 else words[:79].rstrip() + "…"


def _sanitised_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    """What an audit record keeps of a tool call: labels and filters, not IDs of places or cameras."""
    clean: dict[str, Any] = {}
    for key, value in arguments.items():
        if key in ("period", "previous_period") and isinstance(value, dict):
            clean[key] = value.get("label")
        elif key in ("location", "camera") and isinstance(value, dict):
            clean[key] = value.get("name")
        elif key == "case" and isinstance(value, dict):
            clean[key] = value.get("reference") or "case"
        else:
            clean[key] = value
    return clean


@dataclass(frozen=True, slots=True)
class Exchange:
    session: SessionRow
    user_message: MessageRow
    assistant_message: MessageRow
    proposal: ProposalRow | None = None


class AssistantService:
    def __init__(
        self,
        engine: AssistantEngine,
        repo: SqlAssistantRepository,
        audit: SqlOrganizationAuditLog,
        transaction: SqlTransaction,
        actor: User,
        session: Any,
        incidents: IncidentService,
    ) -> None:
        self._engine = engine
        self._repo = repo
        self._audit = audit
        self._tx = transaction
        self._actor = actor
        self._db = session
        self._incidents = incidents
        self._policies = SqlPolicyRepository(session, actor)
        self._proposals = SqlProposalRepository(session, actor)

    async def sessions(self) -> list[SessionRow]:
        return await self._repo.sessions()

    async def create(self, title: str | None, incident_id: UUID | None) -> SessionRow:
        reference = None
        if incident_id is not None:
            found = await self._repo.incident(incident_id)
            if found is None:
                raise NotFound("Case not found.", code="INCIDENT_NOT_FOUND")
            reference = found[1]
        session = await self._repo.create_session(
            (title or "").strip() or (f"Investigate {reference}" if reference else DEFAULT_TITLE), incident_id
        )
        await self._tx.commit()
        return session

    async def get(self, session_id: UUID) -> tuple[SessionRow, list[MessageRow]]:
        session = await self._repo.session(session_id)
        if session is None:
            raise NotFound("Chat session not found.", code="ASSISTANT_SESSION_NOT_FOUND")
        return session, await self._repo.messages(session_id)

    async def proposals(self, session_id: UUID) -> list[ProposalRow]:
        return await self._proposals.of_session(session_id)

    async def decide(self, proposal_id: UUID, *, approve: bool, note: str | None = None) -> ProposalRow:
        """Approve (and carry out) or reject a proposed action. A change that is refused leaves it waiting."""
        proposal = await self._proposals.get(proposal_id)
        if proposal is None:
            raise NotFound("Proposed action not found.", code="ASSISTANT_PROPOSAL_NOT_FOUND")
        if not await self._proposals.decide(proposal_id, "APPROVED" if approve else "REJECTED"):
            raise Conflict("This action was already decided.", code="ASSISTANT_PROPOSAL_DECIDED")
        await self._audit.record(
            self._actor,
            "ASSISTANT_ACTION_APPROVED" if approve else "ASSISTANT_ACTION_REJECTED",
            "INCIDENT",
            proposal.incident_id,
            {"reference": proposal.incident_reference, "action": proposal.action, "to_status": proposal.to_status},
        )
        decided = await self._proposals.get(proposal_id)  # read before the commit, which ends the RLS context
        assert decided is not None
        if not approve:
            await self._tx.commit()
        elif proposal.action == "ADD_NOTE":
            await self._incidents.add_note(self._actor, proposal.incident_id, proposal.note or "")  # commits
        else:
            await self._incidents.change_status(  # commits
                self._actor, proposal.incident_id, IncidentStatus(proposal.to_status), note
            )
        return decided

    async def _propose(
        self, session: SessionRow, incident_id: UUID, action: assistant_actions.ProposedAction
    ) -> ProposalRow:
        proposal = await self._proposals.add(session.id, incident_id, action.action, action.note, action.to_status)
        await self._audit.record(
            self._actor,
            "ASSISTANT_ACTION_PROPOSED",
            "INCIDENT",
            incident_id,
            {"reference": proposal.incident_reference, "action": action.action, "to_status": action.to_status},
        )
        return proposal

    async def _requested_change(self, session: SessionRow, question: str) -> ProposalRow | None:
        """The proposal for a request to change one case: the case it names, else the chat's own case."""
        action = assistant_actions.proposal_for(question)
        if action is None:
            return None
        if assistant_actions.names_a_case(question):
            number = assistant_actions.case_number(question)
            incident_id = await self._proposals.incident_by_number(number) if number is not None else None
        else:
            incident_id = session.context_incident_id
        return None if incident_id is None else await self._propose(session, incident_id, action)

    async def _policy_answer(self, session: SessionRow, question: str) -> Exchange:
        """Quotes from the approved documents, never a paraphrase: nothing can be added to what they say."""
        started = perf_counter()
        user_message = await self._repo.add_message(session.id, "USER", question)
        found = await self._policies.search(policy_text.search_words(question))
        if found:
            quotes = [f"“{m.content}”\n— {m.title}, page {m.page}" for m in found]
            content = "The closest passages in your approved documents:\n\n" + "\n\n".join(quotes)
        else:
            content = (
                "I found nothing about this in your approved documents. An Admin can add documents on the Policy "
                "documents page."
            )
        latency = round((perf_counter() - started) * 1000, 1)
        outcome = "OK" if found else "EMPTY"
        assistant_message = await self._repo.add_message(
            session.id,
            "ASSISTANT",
            content,
            citations=[
                {"entity_type": "POLICY", "id": str(i), "label": title, "route": "/assistant/policies"}
                for i, title in dict((m.document_id, m.title) for m in found).items()
            ],
            tool_calls=[
                {
                    "tool": "policy_search",
                    "arguments": {"words": policy_text.search_words(question)},
                    "outcome": outcome,
                    "rows": len(found),
                    "latency_ms": latency,
                    "output": {"passages": [{"document": m.title, "page": m.page, "text": m.content} for m in found]},
                }
            ],
            context=await self._repo.last_context(session.id),
            insufficient_evidence=not found,
            provider="deterministic",
        )
        await self._repo.touch(session.id, _title_from(question) if session.title == DEFAULT_TITLE else None)
        await self._audit.record(
            self._actor,
            "ASSISTANT_QUERY",
            _TARGET,
            session.id,
            {"question": redact(question)[:300], "tools": ["policy_search"], "insufficient_evidence": not found},
        )
        refreshed = await self._repo.session(session.id)
        assert refreshed is not None
        return Exchange(refreshed, user_message, assistant_message)

    async def delete(self, session_id: UUID) -> None:
        if not await self._repo.delete_session(session_id):
            raise NotFound("Chat session not found.", code="ASSISTANT_SESSION_NOT_FOUND")
        await self._audit.record(self._actor, "ASSISTANT_SESSION_DELETED", _TARGET, session_id, {})
        await self._tx.commit()

    async def feedback(self, message_id: UUID, feedback: str | None) -> MessageRow:
        """Thumbs up / down (or cleared) on one of the caller's own answers (decision D-032). Stored only for the
        offline, admin-run export (``export_hitl_feedback.py chatbot``); the assistant never learns online."""
        if feedback not in (None, "UP", "DOWN"):
            raise ValidationFailed("Feedback must be UP, DOWN or null.", code="INVALID_FEEDBACK")
        message = await self._repo.set_feedback(message_id, feedback)
        if message is None:
            raise NotFound("Answer not found.", code="ASSISTANT_MESSAGE_NOT_FOUND")
        await self._audit.record(
            self._actor, "ASSISTANT_FEEDBACK", _TARGET, message.session_id,
            {"message_id": str(message_id), "feedback": feedback},
        )  # fmt: skip
        await self._tx.commit()
        return message

    async def ask(self, session_id: UUID, question: str) -> Exchange:
        session = await self._repo.session(session_id)
        if session is None:
            raise NotFound("Chat session not found.", code="ASSISTANT_SESSION_NOT_FOUND")
        if session.message_count >= MAX_MESSAGES:
            raise Conflict("This chat is full. Start a new chat.", code="ASSISTANT_SESSION_FULL")
        refusal = classify_request(question, "ADMIN" if self._actor.role.value == "ADMIN" else "SUPERVISOR")
        if policy_text.is_policy_question(question) and (refusal is None or refusal.kind == "NO_UPLOADS"):
            exchange = await self._policy_answer(session, question)
        else:
            proposal = None
            if refusal is not None and refusal.kind == "READ_ONLY":
                proposal = await self._requested_change(session, question)
            exchange = await self._answer(session, question, proposal)
        await self._tx.commit()
        return exchange

    async def investigate(self, incident_id: UUID) -> Exchange:
        found = await self._repo.incident(incident_id)
        if found is None:
            raise NotFound("Case not found.", code="INCIDENT_NOT_FOUND")
        _, reference, _ = found
        session = await self._repo.latest_case_session(incident_id)
        if session is None or session.message_count >= MAX_MESSAGES:
            session = await self._repo.create_session(f"Investigate {reference}", incident_id)
        question = f"Investigate {reference}: full timeline, related events within ±30 minutes and evidence gaps."
        exchange = await self._answer(session, question)
        findings = f"AI investigation summary (to be verified): {exchange.assistant_message.content}"
        proposal = await self._propose(
            session, incident_id, assistant_actions.ProposedAction("ADD_NOTE", note=findings[: assistant_actions.MAX_NOTE])
        )
        await self._tx.commit()
        return replace(exchange, proposal=proposal)

    async def investigate_alert(self, alert_id: UUID) -> Exchange:
        """The guided investigation of one alert (user story F-10.4). It only reads. When the alert belongs to an open
        case it ends with a proposed note, which waits for the caller's decision."""
        investigation = SqlAlertInvestigation(self._db, self._actor)
        alert = await investigation.alert(alert_id)
        if alert is None:
            raise NotFound("Alert not found.", code="ALERT_NOT_FOUND")
        started = perf_counter()
        stages = await investigation.stages(alert)
        advice = assistant_actions.alert_advice(
            alert.status, linked=alert.case_id is not None, outputs={s.key: s.output for s in stages if s.output}
        )
        stages.append(
            Stage(
                "recommendation",
                "Recommend next steps",
                "WAITING" if alert.case_id else "DONE",
                " ".join(advice) + (" A note for the case waits for your approval." if alert.case_id else ""),
            )
        )
        title = f"Investigate alert on {alert.camera_name}"[:120]
        session = await self._repo.create_session(title, alert.case_id)
        question = f"Investigate the alert on {alert.camera_name}, stage by stage."
        user_message = await self._repo.add_message(session.id, "USER", question)
        content = "\n".join([stages[0].summary, "Recommended next steps:", *(f"• {a}" for a in advice)])
        evidence = [s for s in stages if s.key != "recommendation"]
        outcomes = {"DONE": "OK", "NOTHING_FOUND": "EMPTY", "FAILED": "ERROR"}
        calls: list[dict[str, Any]] = [
            {
                "tool": s.key,
                "arguments": s.arguments,
                "outcome": outcomes[s.status],
                "rows": s.rows,
                "latency_ms": s.latency_ms,
                "output": bounded_output(s.output),
            }
            for s in evidence
        ]
        assistant_message = await self._repo.add_message(
            session.id,
            "ASSISTANT",
            content,
            citations=[c.to_dict() for s in stages for c in s.citations],
            tool_calls=calls,
            blocks=[
                {
                    "type": "stages",
                    "title": "Investigation stages",
                    "items": [{"title": s.title, "status": s.status, "summary": s.summary} for s in stages],
                }
            ],
            insufficient_evidence=any(s.status == "FAILED" for s in stages),
            provider="deterministic",
        )
        await self._repo.touch(session.id)
        await self._audit.record(
            self._actor,
            "ASSISTANT_QUERY",
            _TARGET,
            session.id,
            {
                "question": question[:300],
                "alert_id": str(alert_id),
                "tools": [s.key for s in evidence],
                "latency_ms": round((perf_counter() - started) * 1000, 1),
            },
        )
        proposal = None
        if alert.case_id:
            findings = "AI investigation of an alert (to be verified): " + " ".join(s.summary for s in stages[:4])
            proposal = await self._propose(
                session,
                alert.case_id,
                assistant_actions.ProposedAction("ADD_NOTE", note=findings[: assistant_actions.MAX_NOTE]),
            )
        refreshed = await self._repo.session(session.id)
        assert refreshed is not None
        await self._tx.commit()
        return Exchange(refreshed, user_message, assistant_message, proposal)

    async def _answer(self, session: SessionRow, question: str, proposal: ProposalRow | None = None) -> Exchange:
        started = perf_counter()
        context = await self._repo.last_context(session.id)
        user_message = await self._repo.add_message(session.id, "USER", question)
        time_zone, enabled, high, standard = await self._repo.settings()
        now = datetime.now(UTC)
        vocabulary = await self._repo.vocabulary(now, time_zone)
        tools = SqlAssistantTools(self._db, self._actor, time_zone=time_zone, thresholds=(enabled, high, standard))
        context_case = (
            {"id": str(session.context_incident_id), "reference": session.context_incident_reference or ""}
            if session.context_incident_id
            else None
        )
        answer = await self._engine.answer(
            question, context=context, vocabulary=vocabulary, executor=tools, context_case=context_case
        )
        assistant_message = await self._repo.add_message(
            session.id,
            "ASSISTANT",
            answer.content
            if proposal is None
            else f"{answer.content}\n\nI prepared this change to {proposal.incident_reference} for you. Nothing changes "
            "unless you approve it below.",
            citations=[c.to_dict() for c in answer.citations],
            tool_calls=answer.tool_calls(),
            blocks=answer.blocks,
            context=answer.context,
            insufficient_evidence=answer.insufficient_evidence,
            provider=answer.provider,
            model_name=answer.model_name,
        )
        await self._repo.touch(session.id, _title_from(question) if session.title == DEFAULT_TITLE else None)
        for result in answer.results:
            await self._audit.record(
                self._actor,
                "ASSISTANT_TOOL_CALL",
                _TARGET,
                session.id,
                {
                    "tool": result.name,
                    "arguments": _sanitised_arguments(result.arguments),
                    "outcome": result.outcome,
                    "rows": result.rows,
                    "latency_ms": round(result.latency_ms, 1),
                },
                outcome="DENIED"
                if result.outcome == "DENIED"
                else "FAILURE"
                if result.outcome == "ERROR"
                else "SUCCESS",
            )
        await self._audit.record(
            self._actor,
            "ASSISTANT_QUERY",
            _TARGET,
            session.id,
            {
                "question": redact(question)[:300],
                "tools": [r.name for r in answer.results],
                "provider": answer.provider,
                "model": answer.model_name,
                "phrasing": answer.phrasing,
                "refusal": answer.refusal,
                "insufficient_evidence": answer.insufficient_evidence,
                "latency_ms": round((perf_counter() - started) * 1000, 1),
            },
            outcome="DENIED" if answer.refusal == "EXCLUDED" else "SUCCESS",
        )
        refreshed = await self._repo.session(session.id)
        assert refreshed is not None
        return Exchange(refreshed, user_message, assistant_message, proposal)
