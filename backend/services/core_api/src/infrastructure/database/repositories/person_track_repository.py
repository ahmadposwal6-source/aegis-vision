"""Person detection history in PostgreSQL (migration 0040). Reads run under Row-Level Security and also filter by
organization and campus explicitly; the workers' writes go through SECURITY DEFINER functions only."""

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities.person_track import PersonTrack
from src.domain.entities.user import User

_TRACK = """t.id, t.camera_id, t.camera_name, t.building_name, t.floor_name, t.area_name, t.track_id,
       t.first_seen_at, t.last_seen_at, t.max_confidence"""
_SCOPE = "t.organization_id = :org AND t.campus_id = :campus"


def _track(r: Any) -> PersonTrack:
    place = [p for p in (r.building_name, r.floor_name, r.area_name) if p]
    return PersonTrack(
        id=r.id,
        camera_id=r.camera_id,
        camera_name=r.camera_name,
        location_label=" › ".join(place) or None,
        track_id=r.track_id,
        first_seen_at=r.first_seen_at,
        last_seen_at=r.last_seen_at,
        max_confidence=float(r.max_confidence),
    )


class SqlPersonTrackRepository:
    def __init__(self, session: AsyncSession, actor: User | None = None) -> None:
        self._session = session
        self._scope = {} if actor is None else {"org": actor.organization_id, "campus": actor.campus_id}

    async def record(self, camera_id: UUID, run_id: UUID, points: list[dict[str, Any]]) -> tuple[str, int]:
        row = (
            await self._session.execute(
                text(
                    "SELECT outcome, recorded "
                    "FROM app_person_tracks_record(:camera, :run, CAST(:points AS jsonb))"
                ),
                {"camera": camera_id, "run": run_id, "points": json.dumps(points)},
            )
        ).one()
        return row.outcome, row.recorded

    async def purge_expired(self, default_seconds: int, limit: int) -> int:
        return int(
            await self._session.scalar(
                text("SELECT app_person_tracks_purge(:seconds, :limit)"), {"seconds": default_seconds, "limit": limit}
            )
            or 0
        )

    async def search(
        self, *, camera_id: UUID | None, since: datetime | None, until: datetime | None, limit: int, offset: int
    ) -> tuple[int, list[PersonTrack]]:
        """Tracks seen at any time in the period, most recent first, with how many there are in all."""
        clauses, params = [_SCOPE], dict[str, Any](self._scope)
        if camera_id is not None:
            clauses.append("t.camera_id = :camera")
            params["camera"] = camera_id
        if since is not None:
            clauses.append("t.last_seen_at >= :since")
            params["since"] = since
        if until is not None:
            clauses.append("t.first_seen_at <= :until")
            params["until"] = until
        where = " AND ".join(clauses)
        total = await self._session.scalar(text(f"SELECT count(*) FROM person_tracks t WHERE {where}"), params)
        rows = await self._session.execute(
            text(
                f"SELECT {_TRACK} FROM person_tracks t WHERE {where} "
                "ORDER BY t.last_seen_at DESC, t.id LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit, "offset": offset},
        )
        return int(total or 0), [_track(r) for r in rows]
