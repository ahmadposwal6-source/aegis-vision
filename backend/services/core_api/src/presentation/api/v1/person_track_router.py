"""Person detection history (user stories F-1, F-1.2, F-2.2, F-2.3). Admins and Supervisors of the campus; Guards and Super Admin
tokens 403.

GET  /person-tracks                            people detected, by ?camera_id, since, until (limit, offset)
GET  /person-tracks/for-alert/{alert_id}       people in view on the alert's camera when it was detected
GET  /person-tracks/{id}/path                  where one tracked person was, oldest first

Vision workers and the retention daemon (X-Service-Token):
POST /internal/person-tracks                   positions of the tracked people of one camera
POST /internal/person-tracks/purge-expired     delete tracks past the campus's recording retention
"""

from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime

from src.application.dtos.person_track_dto import (
    PersonTrackPageResponse,
    PersonTrackResponse,
    TrackIntake,
    TrackIntakeResponse,
    TrackPathResponse,
    TrackPointResponse,
)
from src.application.use_cases.alert_use_cases import ViewAlerts
from src.domain.exceptions.domain_errors import Conflict, NotFound, ValidationFailed
from src.infrastructure.database.repositories.alert_repository import SqlAlertRepository
from src.infrastructure.database.repositories.person_track_repository import (
    SqlPersonTrackRepository,
)
from src.presentation.api.v1.recording_router import require_service_token
from src.presentation.dependencies import SessionDep, StaffDep

router = APIRouter(prefix="/person-tracks", tags=["Person detection history"])
internal_router = APIRouter(prefix="/internal/person-tracks", tags=["Vision workers"])

PURGE_BATCH = 5000
MAX_PATH_POINTS = 5000
MAX_ALERT_TRACKS = 200
# Workers record a position about once a second, so "in view" allows for the gap between two positions.
IN_VIEW = timedelta(seconds=2)


@router.get("", response_model=PersonTrackPageResponse)
async def person_tracks(
    actor: StaffDep,
    session: SessionDep,
    camera_id: UUID | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PersonTrackPageResponse:
    if since is not None and until is not None and until < since:
        raise ValidationFailed("The end of the period is before its start.", code="INVALID_PERIOD")
    total, found = await SqlPersonTrackRepository(session, actor).search(
        camera_id=camera_id, since=since, until=until, limit=limit, offset=offset
    )
    return PersonTrackPageResponse(total=total, items=[PersonTrackResponse.of(t) for t in found])


@router.get("/for-alert/{alert_id}", response_model=list[PersonTrackResponse])
async def tracks_of_alert(alert_id: UUID, actor: StaffDep, session: SessionDep) -> list[PersonTrackResponse]:
    alert = await ViewAlerts(SqlAlertRepository(session)).get(actor, alert_id)
    _, found = await SqlPersonTrackRepository(session, actor).search(
        camera_id=alert.camera_id,
        since=alert.detected_at - IN_VIEW,
        until=alert.detected_at + IN_VIEW,
        limit=MAX_ALERT_TRACKS,
        offset=0,
    )
    return [PersonTrackResponse.of(t) for t in found]


@router.get("/{person_track_id}/path", response_model=TrackPathResponse)
async def track_path(person_track_id: UUID, actor: StaffDep, session: SessionDep) -> TrackPathResponse:
    repository = SqlPersonTrackRepository(session, actor)
    track = await repository.get(person_track_id)
    if track is None:
        raise NotFound("Track not found.", code="PERSON_TRACK_NOT_FOUND")
    points = await repository.path(person_track_id, MAX_PATH_POINTS + 1)
    return TrackPathResponse(
        track=PersonTrackResponse.of(track),
        points=[TrackPointResponse.of(p) for p in points[:MAX_PATH_POINTS]],
        truncated=len(points) > MAX_PATH_POINTS,
    )


@internal_router.post("", response_model=TrackIntakeResponse, status_code=201)
async def intake(
    body: TrackIntake, session: SessionDep, _: Annotated[None, Depends(require_service_token)]
) -> TrackIntakeResponse:
    outcome, recorded = await SqlPersonTrackRepository(session).record(
        body.camera_id, body.run_id, [p.model_dump(mode="json") for p in body.points]
    )
    if outcome == "NOT_FOUND":
        raise NotFound("Camera not found.", code="CAMERA_NOT_FOUND")
    if outcome != "RECORDED":
        raise Conflict("Human detection is switched off for this camera.", code=outcome)
    await session.commit()
    return TrackIntakeResponse(recorded=recorded)


@internal_router.post("/purge-expired")
async def purge_expired(
    request: Request, session: SessionDep, _: Annotated[None, Depends(require_service_token)]
) -> dict[str, int]:
    days: int = request.app.state.settings.recording_retention_default_days
    deleted = await SqlPersonTrackRepository(session).purge_expired(days * 86400, PURGE_BATCH)
    await session.commit()
    return {"deleted": deleted}
