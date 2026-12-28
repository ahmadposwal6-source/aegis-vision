"""Policy documents and proposed actions of the assistant (migration 0041), under Row-Level Security."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from src.application.services.policy_text import Passage
from src.infrastructure.database.repositories.assistant_repository import _Base, reference


@dataclass(frozen=True, slots=True)
class PolicyDocument:
    id: UUID
    title: str
    file_name: str
    page_count: int
    uploaded_by_name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PolicyMatch:
    document_id: UUID
    title: str
    page: int
    content: str


@dataclass(frozen=True, slots=True)
class ProposalRow:
    id: UUID
    session_id: UUID
    incident_id: UUID
    incident_reference: str
    action: str
    note: str | None
    to_status: str | None
    status: str
    created_at: datetime
    decided_at: datetime | None


class SqlPolicyRepository(_Base):
    _COLUMNS = "d.id, d.title, d.file_name, d.page_count, d.uploaded_by_name, d.created_at"
    _SCOPE = "d.organization_id = :org AND d.campus_id = :campus"

    async def list(self) -> list[PolicyDocument]:
        rows = await self._rows(
            f"SELECT {self._COLUMNS} FROM policy_documents d WHERE {self._SCOPE} ORDER BY lower(d.title), d.created_at"
        )
        return [PolicyDocument(*r) for r in rows]

    async def add(
        self, title: str, file_name: str, sha256: str, page_count: int, passages: list[Passage]
    ) -> PolicyDocument | None:
        """None when the campus already has a document with the same content."""
        document_id = uuid4()
        added = await self._rows(
            """INSERT INTO policy_documents (id, organization_id, campus_id, title, file_name, sha256, page_count,
                      uploaded_by, uploaded_by_name)
               VALUES (:id, :org, :campus, :title, :file, :sha, :pages, :user, :name)
               ON CONFLICT (organization_id, campus_id, sha256) DO NOTHING RETURNING id""",
            id=document_id, title=title, file=file_name, sha=sha256, pages=page_count,
            user=self._actor.id, name=self._actor.full_name,
        )  # fmt: skip
        if not added:
            return None
        await self._rows(
            """INSERT INTO policy_passages (document_id, organization_id, campus_id, position, page, content)
               SELECT :id, :org, :campus, p.position, p.page, p.content
                 FROM jsonb_to_recordset(CAST(:passages AS jsonb)) AS p(position integer, page integer, content text)""",
            id=document_id,
            passages=json.dumps([{"position": n, "page": p.page, "content": p.content} for n, p in enumerate(passages)]),
        )
        row = await self._one(f"SELECT {self._COLUMNS} FROM policy_documents d WHERE d.id = :id", id=document_id)
        return PolicyDocument(*row)

    async def remove(self, document_id: UUID) -> str | None:
        row = await self._one(
            f"DELETE FROM policy_documents d WHERE d.id = :id AND {self._SCOPE} RETURNING d.title", id=document_id
        )
        return None if row is None else row.title

    async def search(self, words: str, limit: int = 3) -> list[PolicyMatch]:
        """The passages that share the most, and the rarest-placed, words with the question."""
        rows = await self._rows(
            f"""WITH q AS (SELECT CAST(replace(CAST(plainto_tsquery('english', :words) AS text), '&', '|') AS tsquery)
                                  AS query)
                SELECT d.id, d.title, p.page, p.content
                  FROM q, policy_passages p JOIN policy_documents d ON d.id = p.document_id
                 WHERE {self._SCOPE} AND p.search @@ q.query
                 ORDER BY ts_rank_cd(p.search, q.query) DESC, d.title, p.position LIMIT :limit""",
            words=words,
            limit=limit,
        )
        return [PolicyMatch(*r) for r in rows]


class SqlProposalRepository(_Base):
    _SELECT = """SELECT p.id, p.session_id, p.incident_id, i.number, p.action, p.note, p.to_status, p.status,
                        p.created_at, p.decided_at
                   FROM ai_action_proposals p JOIN incidents i ON i.id = p.incident_id
                  WHERE p.organization_id = :org AND p.campus_id = :campus AND p.user_id = :user"""

    async def _find(self, extra: str, **params: object) -> list[ProposalRow]:
        rows = await self._rows(f"{self._SELECT} AND {extra} ORDER BY p.created_at", user=self._actor.id, **params)
        return [ProposalRow(r.id, r.session_id, r.incident_id, reference(r.number), *r[4:]) for r in rows]

    async def of_session(self, session_id: UUID) -> list[ProposalRow]:
        return await self._find("p.session_id = :session", session=session_id)

    async def get(self, proposal_id: UUID) -> ProposalRow | None:
        found = await self._find("p.id = :id", id=proposal_id)
        return found[0] if found else None

    async def add(
        self, session_id: UUID, incident_id: UUID, action: str, note: str | None, to_status: str | None
    ) -> ProposalRow:
        """A new proposal replaces a waiting one of the same kind for the same case in this chat."""
        await self._rows(
            """UPDATE ai_action_proposals SET status = 'REPLACED', decided_at = now()
                WHERE session_id = :session AND incident_id = :incident AND action = :action AND status = 'PENDING'""",
            session=session_id,
            incident=incident_id,
            action=action,
        )
        proposal_id = uuid4()
        await self._rows(
            """INSERT INTO ai_action_proposals (id, organization_id, campus_id, user_id, session_id, incident_id, action,
                      note, to_status)
               VALUES (:id, :org, :campus, :user, :session, :incident, :action, :note, :status)""",
            id=proposal_id, user=self._actor.id, session=session_id, incident=incident_id, action=action, note=note,
            status=to_status,
        )  # fmt: skip
        created = await self.get(proposal_id)
        assert created is not None
        return created

    async def decide(self, proposal_id: UUID, status: str) -> bool:
        """False when it was already decided (two clicks, two tabs): a proposal is carried out at most once."""
        return bool(
            await self._rows(
                """UPDATE ai_action_proposals SET status = :status, decided_at = now()
                    WHERE id = :id AND user_id = :user AND status = 'PENDING' RETURNING id""",
                id=proposal_id,
                status=status,
                user=self._actor.id,
            )
        )

    async def incident_by_number(self, number: int) -> UUID | None:
        row = await self._one(
            "SELECT i.id FROM incidents i WHERE i.number = :number AND i.organization_id = :org AND i.campus_id = :campus",
            number=number,
        )
        return None if row is None else row.id
