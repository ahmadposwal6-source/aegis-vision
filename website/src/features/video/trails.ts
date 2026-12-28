import type { Overlay } from "../ai-config/api";

/** Recent path of each tracked person on one camera: foot positions as fractions of the frame, oldest first. */
export type Trails = Map<number, { seenAt: number; points: [number, number][] }>;

export const TRAIL_POINTS = 60;
/** A track that has been gone for longer is forgotten, so a reused track number does not join two people. */
export const TRAIL_GAP_MS = 10_000;

/** The trails after one more overlay. Repeated, older and stale overlays add nothing. */
export function extendTrails(previous: Trails, overlay: Overlay): Trails {
  if (!overlay.captured_at) return previous;
  const at = Date.parse(overlay.captured_at);
  const newest = Math.max(0, ...[...previous.values()].map((t) => t.seenAt));
  const next: Trails = new Map([...previous].filter(([, t]) => at - t.seenAt <= TRAIL_GAP_MS));
  if (overlay.stale || at <= newest) return next;
  for (const d of overlay.detections) {
    if (d.track_id === null || d.module !== "human_detection") continue;
    const [x1, , x2, y2] = d.box;
    const points = next.get(d.track_id)?.points ?? [];
    next.set(d.track_id, { seenAt: at, points: [...points, [(x1 + x2) / 2, y2] as [number, number]].slice(-TRAIL_POINTS) });
  }
  return next;
}
