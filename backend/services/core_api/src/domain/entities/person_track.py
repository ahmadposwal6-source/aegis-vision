"""A person followed on one camera by a vision worker (user stories F-1, F-2). Temporary and camera-local; never an
identity."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PersonTrack:
    id: UUID
    camera_id: UUID
    camera_name: str
    location_label: str | None
    track_id: int
    first_seen_at: datetime
    last_seen_at: datetime
    max_confidence: float


@dataclass(frozen=True, slots=True)
class TrackPoint:
    """Where a track was at a moment: its box as fractions of the frame."""

    seen_at: datetime
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
