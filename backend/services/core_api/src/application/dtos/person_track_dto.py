"""Person detection history bodies (user stories F-1, F-1.2, F-2.2, F-2.3). AI results are possible detections, never identities."""

from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from src.domain.entities.person_track import PersonTrack, TrackPoint


class PersonTrackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    camera_id: UUID
    camera_name: str
    location: str | None
    track_id: int = Field(description="The tracker's number on this camera; temporary, not an identity")
    first_seen_at: datetime
    last_seen_at: datetime
    max_confidence: float

    @classmethod
    def of(cls, t: PersonTrack) -> "PersonTrackResponse":
        return cls(
            id=t.id,
            camera_id=t.camera_id,
            camera_name=t.camera_name,
            location=t.location_label,
            track_id=t.track_id,
            first_seen_at=t.first_seen_at,
            last_seen_at=t.last_seen_at,
            max_confidence=t.max_confidence,
        )


class PersonTrackPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int
    items: list[PersonTrackResponse]


class TrackPointResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seen_at: datetime
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float

    @classmethod
    def of(cls, p: TrackPoint) -> "TrackPointResponse":
        return cls(seen_at=p.seen_at, x1=p.x1, y1=p.y1, x2=p.x2, y2=p.y2, confidence=p.confidence)


class TrackPathResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    track: PersonTrackResponse
    points: list[TrackPointResponse] = Field(description="Oldest first; boxes are fractions of the frame")
    truncated: bool = Field(description="True when the track has more positions than are returned")


class TrackPointIntake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_id: int = Field(ge=0, le=2_147_483_647)
    seen_at: AwareDatetime
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _box(self) -> "TrackPointIntake":
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("the box must have a positive width and height")
        return self


class TrackIntake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_id: UUID
    run_id: UUID = Field(description="New for every worker start: track numbers begin again then")
    points: list[TrackPointIntake] = Field(min_length=1, max_length=1000)


class TrackIntakeResponse(BaseModel):
    recorded: int = Field(description="New positions; 0 when the same request was already recorded")
