import { api } from "../../api/client";

// Person detection history (user stories F-1, F-1.2, F-2.2, F-2.3): who the AI may have seen, on which camera and when.
// A track is temporary and local to its camera; it is never an identity.

export interface PersonTrack {
  id: string;
  camera_id: string;
  camera_name: string;
  location: string | null;
  track_id: number;
  first_seen_at: string;
  last_seen_at: string;
  max_confidence: number;
}

export interface PersonTrackPage {
  total: number;
  items: PersonTrack[];
}

export interface PersonTrackQuery {
  camera_id?: string;
  since?: string;
  until?: string;
  limit?: number;
  offset?: number;
}

/** Where a track was at a moment; the box is in fractions of the frame. */
export interface TrackPoint {
  seen_at: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  confidence: number;
}

export interface TrackPath {
  track: PersonTrack;
  points: TrackPoint[];
  truncated: boolean;
}

export const personTracks = {
  path: (id: string) => api<TrackPath>(`/person-tracks/${id}/path`),
  forAlert: (alertId: string) => api<PersonTrack[]>(`/person-tracks/for-alert/${alertId}`),
  list: (query: PersonTrackQuery = {}) => api<PersonTrackPage>("/person-tracks", { query: { ...query } }),
};
