"""Person detection history: tracks and their positions (user stories F-1, F-1.2, F-2.2 and F-2.3).

* ``person_tracks``: one person followed by one worker run on one camera, with the camera's name and location at that
  time, when the track was first and last seen, and its best confidence. ``run_id`` is new for every worker start,
  because the tracker's numbers begin again at 1 then. A track is temporary and local to its camera; never an identity.
* ``person_track_points``: where the track was (box as fractions of the frame) at a moment.
* ``app_person_tracks_record``: a vision worker (service token) records positions. Only for cameras that may run human
  detection. A repeated request changes nothing.
* ``app_person_tracks_purge``: tracks go with the campus's recording retention, like Re-ID observations (0028).

Admins and Supervisors read their own campus only (Row-Level Security). The platform role has no privilege.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-29
"""

import os
import re
from collections.abc import Sequence

from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _role(variable: str, default: str) -> str:
    role = os.environ.get(variable, default)
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"Invalid {variable} role name: {role!r}")
    return role


_STAFF = (
    "organization_id = app_actor_org_id() AND campus_id = app_actor_campus_id() "
    "AND app_actor_role() IN ('ADMIN', 'SUPERVISOR')"
)
_DEFINER = "SECURITY DEFINER SET search_path = pg_catalog, public"

_SCHEMA = [
    """CREATE TABLE person_tracks (
           id               uuid PRIMARY KEY,
           organization_id  uuid NOT NULL,
           campus_id        uuid NOT NULL,
           camera_id        uuid NOT NULL,
           camera_name      text NOT NULL,
           building_name    text,
           floor_name       text,
           area_name        text,
           run_id           uuid NOT NULL,
           track_id         integer NOT NULL CONSTRAINT ck_person_tracks_track CHECK (track_id >= 0),
           first_seen_at    timestamptz NOT NULL,
           last_seen_at     timestamptz NOT NULL,
           max_confidence   numeric(5, 4) NOT NULL
                                CONSTRAINT ck_person_tracks_confidence CHECK (max_confidence BETWEEN 0 AND 1),
           CONSTRAINT ck_person_tracks_period CHECK (last_seen_at >= first_seen_at),
           CONSTRAINT uq_person_tracks_run UNIQUE (camera_id, run_id, track_id),
           CONSTRAINT uq_person_tracks_scope UNIQUE (organization_id, campus_id, id),
           CONSTRAINT fk_person_tracks_camera FOREIGN KEY (organization_id, campus_id, camera_id)
               REFERENCES cameras (organization_id, campus_id, id) ON DELETE CASCADE
       )""",
    "CREATE INDEX ix_person_tracks_campus ON person_tracks (organization_id, campus_id, last_seen_at DESC)",
    "CREATE INDEX ix_person_tracks_camera ON person_tracks (camera_id, last_seen_at DESC)",
    """CREATE TABLE person_track_points (
           person_track_id  uuid NOT NULL,
           organization_id  uuid NOT NULL,
           campus_id        uuid NOT NULL,
           seen_at          timestamptz NOT NULL,
           x1               real NOT NULL,
           y1               real NOT NULL,
           x2               real NOT NULL,
           y2               real NOT NULL,
           confidence       numeric(5, 4) NOT NULL
                                CONSTRAINT ck_person_track_points_confidence CHECK (confidence BETWEEN 0 AND 1),
           PRIMARY KEY (person_track_id, seen_at),
           CONSTRAINT ck_person_track_points_box
               CHECK (x1 >= 0 AND y1 >= 0 AND x2 <= 1 AND y2 <= 1 AND x2 > x1 AND y2 > y1),
           CONSTRAINT fk_person_track_points_track FOREIGN KEY (organization_id, campus_id, person_track_id)
               REFERENCES person_tracks (organization_id, campus_id, id) ON DELETE CASCADE
       )""",
]
_TABLES = ["person_tracks", "person_track_points"]

_FUNCTIONS = [
    f"""CREATE FUNCTION app_person_tracks_record(p_camera_id uuid, p_run_id uuid, p_points jsonb)
       RETURNS TABLE (outcome text, recorded integer)
       LANGUAGE plpgsql {_DEFINER} AS $$
       #variable_conflict use_column
       DECLARE
           c record;
           v_allowed boolean;
           v_recorded integer;
       BEGIN
           SELECT x.id, x.organization_id, x.campus_id, x.display_name, b.name AS building_name,
                  f.name AS floor_name, a.name AS area_name
             INTO c
             FROM cameras x
             LEFT JOIN areas a ON a.id = x.area_id
             LEFT JOIN floors f ON f.id = COALESCE(x.floor_id, a.floor_id)
             LEFT JOIN buildings b ON b.id = COALESCE(x.building_id, f.building_id, a.building_id)
            WHERE x.id = p_camera_id;
           IF NOT FOUND THEN
               RETURN QUERY SELECT 'NOT_FOUND'::text, 0;
               RETURN;
           END IF;
           SELECT cfg.human_detection INTO v_allowed FROM app_camera_ai_config(p_camera_id) cfg;
           IF NOT COALESCE(v_allowed, false) THEN
               RETURN QUERY SELECT 'HUMAN_DETECTION_DISABLED'::text, 0;
               RETURN;
           END IF;
           INSERT INTO person_tracks AS t (id, organization_id, campus_id, camera_id, camera_name, building_name,
                                           floor_name, area_name, run_id, track_id, first_seen_at, last_seen_at,
                                           max_confidence)
           SELECT gen_random_uuid(), c.organization_id, c.campus_id, c.id, c.display_name, c.building_name,
                  c.floor_name, c.area_name, p_run_id, p.track_id, min(p.seen_at), max(p.seen_at), max(p.confidence)
             FROM jsonb_to_recordset(p_points) AS p(track_id integer, seen_at timestamptz, confidence numeric)
            GROUP BY p.track_id
           ON CONFLICT (camera_id, run_id, track_id) DO UPDATE
              SET first_seen_at = least(t.first_seen_at, excluded.first_seen_at),
                  last_seen_at = greatest(t.last_seen_at, excluded.last_seen_at),
                  max_confidence = greatest(t.max_confidence, excluded.max_confidence);
           INSERT INTO person_track_points (person_track_id, organization_id, campus_id, seen_at, x1, y1, x2, y2,
                                            confidence)
           SELECT t.id, t.organization_id, t.campus_id, p.seen_at, p.x1, p.y1, p.x2, p.y2, p.confidence
             FROM jsonb_to_recordset(p_points) AS p(track_id integer, seen_at timestamptz, x1 real, y1 real, x2 real,
                                                    y2 real, confidence numeric)
             JOIN person_tracks t ON t.camera_id = c.id AND t.run_id = p_run_id AND t.track_id = p.track_id
           ON CONFLICT DO NOTHING;
           GET DIAGNOSTICS v_recorded = ROW_COUNT;
           RETURN QUERY SELECT 'RECORDED'::text, v_recorded;
       END $$""",
    f"""CREATE FUNCTION app_person_tracks_purge(p_default_seconds integer, p_limit integer) RETURNS integer
       LANGUAGE plpgsql {_DEFINER} AS $$
       DECLARE
           v_deleted integer;
       BEGIN
           WITH expired AS (
               SELECT t.id FROM person_tracks t
                 LEFT JOIN campus_retention_settings r
                        ON r.organization_id = t.organization_id AND r.campus_id = t.campus_id
                WHERE t.last_seen_at < now() - make_interval(secs => COALESCE(
                          r.retention_value * CASE r.retention_unit WHEN 'MINUTES' THEN 60 WHEN 'HOURS' THEN 3600
                                                                    ELSE 86400 END,
                          p_default_seconds))
                ORDER BY t.last_seen_at
                LIMIT greatest(1, least(p_limit, 5000))
           )
           DELETE FROM person_tracks t USING expired e WHERE t.id = e.id;
           GET DIAGNOSTICS v_deleted = ROW_COUNT;
           RETURN v_deleted;
       END $$""",
]
_SIGNATURES = ["app_person_tracks_record(uuid, uuid, jsonb)", "app_person_tracks_purge(integer, integer)"]


def upgrade() -> None:
    app, platform = _role("APP_DB_USER", "cctv_app"), _role("PLATFORM_DB_USER", "cctv_platform")
    for statement in _SCHEMA:
        op.execute(statement)
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_select ON {table} FOR SELECT USING ({_STAFF})")
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC, {platform}")
        op.execute(f"GRANT SELECT ON {table} TO {app}")
    for statement in _FUNCTIONS:
        op.execute(statement)
    for signature in _SIGNATURES:
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {app}")


def downgrade() -> None:
    for signature in _SIGNATURES:
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
