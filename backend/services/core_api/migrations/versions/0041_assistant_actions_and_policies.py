"""Assistant: actions a person approves, and the organization's policy documents (user stories F-10.2 and F-10.3; they
replace the "removed from scope" part of decision D-027).

* ``ai_action_proposals``: a change to a case the assistant prepared in a chat. It does nothing until the chat's owner
  approves it; the change then runs as that person, with their rights. Private to the owner, like the chat.
* ``policy_documents`` and ``policy_passages``: the text of approved manuals and policies, split into passages with
  their page, searched with PostgreSQL full-text search. Admins add and remove; Admins and Supervisors read. The
  uploaded file itself is not kept.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-29
"""

import os
import re
from collections.abc import Sequence

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _role(variable: str, default: str) -> str:
    role = os.environ.get(variable, default)
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"Invalid {variable} role name: {role!r}")
    return role


_CAMPUS = "organization_id = app_actor_org_id() AND campus_id = app_actor_campus_id()"
_STAFF = f"{_CAMPUS} AND app_actor_role() IN ('ADMIN', 'SUPERVISOR')"
_ADMIN = f"{_CAMPUS} AND app_actor_role() = 'ADMIN'"
_OWNER = f"{_STAFF} AND user_id = app_current_user_id()"

_TABLES = {
    "ai_action_proposals": """CREATE TABLE ai_action_proposals (
           id               uuid PRIMARY KEY,
           organization_id  uuid NOT NULL,
           campus_id        uuid NOT NULL,
           user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
           session_id       uuid NOT NULL,
           incident_id      uuid NOT NULL,
           action           text NOT NULL
                                CONSTRAINT ck_ai_proposals_action CHECK (action IN ('ADD_NOTE', 'CHANGE_STATUS')),
           note             text CONSTRAINT ck_ai_proposals_note CHECK (length(note) <= 2000),
           to_status        text,
           status           text NOT NULL DEFAULT 'PENDING' CONSTRAINT ck_ai_proposals_status
                                CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'REPLACED')),
           created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
           decided_at       timestamptz,
           CONSTRAINT ck_ai_proposals_content
               CHECK ((action = 'ADD_NOTE' AND note IS NOT NULL) OR (action = 'CHANGE_STATUS' AND to_status IS NOT NULL)),
           CONSTRAINT ck_ai_proposals_decided CHECK ((status = 'PENDING') = (decided_at IS NULL)),
           CONSTRAINT fk_ai_proposals_session FOREIGN KEY (organization_id, campus_id, session_id)
               REFERENCES ai_chat_sessions (organization_id, campus_id, id) ON DELETE CASCADE,
           CONSTRAINT fk_ai_proposals_incident FOREIGN KEY (organization_id, campus_id, incident_id)
               REFERENCES incidents (organization_id, campus_id, id) ON DELETE CASCADE
       )""",
    "policy_documents": """CREATE TABLE policy_documents (
           id                uuid PRIMARY KEY,
           organization_id   uuid NOT NULL,
           campus_id         uuid NOT NULL,
           title             text NOT NULL
                                 CONSTRAINT ck_policy_documents_title CHECK (length(btrim(title)) BETWEEN 1 AND 200),
           file_name         text NOT NULL CONSTRAINT ck_policy_documents_file CHECK (length(file_name) <= 255),
           sha256            text NOT NULL,
           page_count        integer NOT NULL CONSTRAINT ck_policy_documents_pages CHECK (page_count >= 1),
           uploaded_by       uuid REFERENCES users (id) ON DELETE SET NULL,
           uploaded_by_name  text NOT NULL,
           created_at        timestamptz NOT NULL DEFAULT now(),
           CONSTRAINT uq_policy_documents_scope UNIQUE (organization_id, campus_id, id),
           CONSTRAINT uq_policy_documents_content UNIQUE (organization_id, campus_id, sha256),
           CONSTRAINT fk_policy_documents_campus FOREIGN KEY (organization_id, campus_id)
               REFERENCES campuses (organization_id, id) ON DELETE CASCADE
       )""",
    "policy_passages": """CREATE TABLE policy_passages (
           document_id      uuid NOT NULL,
           organization_id  uuid NOT NULL,
           campus_id        uuid NOT NULL,
           position         integer NOT NULL,
           page             integer NOT NULL,
           content          text NOT NULL,
           search           tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
           PRIMARY KEY (document_id, position),
           CONSTRAINT fk_policy_passages_document FOREIGN KEY (organization_id, campus_id, document_id)
               REFERENCES policy_documents (organization_id, campus_id, id) ON DELETE CASCADE
       )""",
}
_INDEXES = [
    "CREATE INDEX ix_ai_proposals_session ON ai_action_proposals (session_id, created_at)",
    "CREATE INDEX ix_policy_passages_search ON policy_passages USING gin (search)",
]
_POLICIES = [
    f"CREATE POLICY ai_proposals_select ON ai_action_proposals FOR SELECT USING ({_OWNER})",
    f"CREATE POLICY ai_proposals_insert ON ai_action_proposals FOR INSERT WITH CHECK ({_OWNER})",
    f"CREATE POLICY ai_proposals_update ON ai_action_proposals FOR UPDATE USING ({_OWNER}) WITH CHECK ({_OWNER})",
    *(
        statement
        for table in ("policy_documents", "policy_passages")
        for statement in (
            f"CREATE POLICY {table}_select ON {table} FOR SELECT USING ({_STAFF})",
            f"CREATE POLICY {table}_insert ON {table} FOR INSERT WITH CHECK ({_ADMIN})",
            f"CREATE POLICY {table}_delete ON {table} FOR DELETE USING ({_ADMIN})",
        )
    ),
]


def upgrade() -> None:
    app, platform = _role("APP_DB_USER", "cctv_app"), _role("PLATFORM_DB_USER", "cctv_platform")
    for table, statement in _TABLES.items():
        op.execute(statement)
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC, {platform}")
    for statement in [*_INDEXES, *_POLICIES]:
        op.execute(statement)
    op.execute(f"GRANT SELECT, INSERT ON ai_action_proposals TO {app}")
    op.execute(f"GRANT UPDATE (status, decided_at) ON ai_action_proposals TO {app}")  # never what was proposed
    op.execute(f"GRANT SELECT, INSERT, DELETE ON policy_documents, policy_passages TO {app}")


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
