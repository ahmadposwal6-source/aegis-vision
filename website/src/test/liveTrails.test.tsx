// User story F-2: the live view shows where a tracked person moved.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Overlay, OverlayDetection } from "../features/ai-config/api";
import { DetectionLayer } from "../features/video/components/LiveTile";
import { extendTrails, TRAIL_POINTS, type Trails } from "../features/video/trails";

const START = Date.parse("2026-12-01T10:00:00Z");
const person = (x: number, track_id: number | null = 7): OverlayDetection => ({
  label: "person", confidence: 0.9, box: [x, 0.2, x + 0.1, 0.8], track_id, module: "human_detection",
});
const overlay = (second: number, ...detections: OverlayDetection[]): Overlay => ({
  camera_id: "c", captured_at: new Date(START + second * 1000).toISOString(), stale: false, frame_width: 1000, frame_height: 500,
  modules: ["human_detection"], detections,
});
const after = (...overlays: Overlay[]): Trails => overlays.reduce(extendTrails, new Map() as Trails);

describe("Live trails", () => {
  it("draws the path of a tracked person at the feet", () => {
    const last = overlay(1, person(0.3));
    const trails = after(overlay(0, person(0.1)), last);
    const { container } = render(<DetectionLayer overlay={last} trails={trails} />);
    const drawn = container.querySelector("polyline")?.getAttribute("points")?.split(/[ ,]/).map((n) => Math.round(Number(n)));
    expect(drawn).toEqual([150, 400, 350, 400]);
  });

  it("ignores repeated frames, untracked people and other modules", () => {
    const first = overlay(0, person(0.1), person(0.5, null), { ...person(0.4, 9), module: "weapon_detection" });
    const trails = after(first, first);
    expect([...trails.keys()]).toEqual([7]);
    expect(trails.get(7)?.points).toHaveLength(1);
  });

  it("forgets a track after a gap and keeps a bounded number of points", () => {
    expect(after(overlay(0, person(0.1)), overlay(11, person(0.8))).get(7)?.points).toHaveLength(1);
    expect(after(overlay(0, person(0.1)), overlay(5), overlay(9, person(0.2))).get(7)?.points).toHaveLength(2);
    const long = after(...Array.from({ length: TRAIL_POINTS + 5 }, (_, n) => overlay(n, person(0.1))));
    expect(long.get(7)?.points).toHaveLength(TRAIL_POINTS);
  });
});
