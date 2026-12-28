import { api } from "../../api/client";

// Person detection history (user stories F-1, F-1.2): who the AI may have seen, on which camera and when.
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

export const personTracks = {
  list: (query: PersonTrackQuery = {}) => api<PersonTrackPage>("/person-tracks", { query: { ...query } }),
};
