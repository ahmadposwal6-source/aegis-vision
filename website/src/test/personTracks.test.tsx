// User stories F-1, F-1.2, F-2.2 and F-2.3: detected people, their path, and who was in view at an alert.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AlertTracksCard } from "../features/person-tracks/components/AlertTracksCard";
import { PersonTracksPage } from "../features/person-tracks/pages/PersonTracksPage";
import { TrackPathPage } from "../features/person-tracks/pages/TrackPathPage";
import { mockApi, renderAs } from "./helpers";

const TRACK = {
  id: "t1", camera_id: "c1", camera_name: "Gate Camera", location: "Admin Block › Ground", track_id: 7,
  first_seen_at: "2026-12-01T10:00:00Z", last_seen_at: "2026-12-01T10:00:09Z", max_confidence: 0.912,
};

describe("Detected People", () => {
  it("lists each detection with its camera, place, times and confidence", async () => {
    mockApi([[/\/person-tracks/, { total: 1, items: [TRACK] }], [/\/cameras/, []]]);
    renderAs("SUPERVISOR", <PersonTracksPage />);
    expect(await screen.findByText("Gate Camera")).toBeTruthy();
    expect(screen.getByText("Admin Block › Ground")).toBeTruthy();
    expect(screen.getByRole("link", { name: "#7 path" })).toBeTruthy();
    expect(screen.getByText("91%")).toBeTruthy();
    expect(screen.getByText(/does not identify anyone/)).toBeTruthy();
  });

  it("filters by camera and period, and does not send a period that ends before it starts", async () => {
    const calls = mockApi([
      [/\/person-tracks/, { total: 0, items: [] }],
      [/\/cameras/, [{ id: "c1", display_name: "Gate Camera" }]],
    ]);
    renderAs("ADMIN", <PersonTracksPage />);
    await screen.findByRole("option", { name: "Gate Camera" });
    fireEvent.change(screen.getByLabelText(/^Camera/), { target: { value: "c1" } });
    fireEvent.change(screen.getByLabelText(/^From/), { target: { value: "2026-12-01T10:00" } });
    await waitFor(() => {
      const last = calls.filter((c) => c.url.includes("/person-tracks")).at(-1);
      expect(last?.url).toContain("camera_id=c1");
      expect(last?.url).toContain("since=");
    });
    const before = calls.length;
    fireEvent.change(screen.getByLabelText(/^To /), { target: { value: "2026-11-01T10:00" } });
    expect(await screen.findByText(/before its start/)).toBeTruthy();
    expect(calls.length).toBe(before);
  });
});

describe("Track path", () => {
  const POINTS = [0, 5, 10].map((s, n) => ({
    seen_at: `2026-12-01T10:00:${String(s).padStart(2, "0")}Z`, x1: 0.1 * n, y1: 0.2, x2: 0.1 * n + 0.1, y2: 0.8, confidence: 0.9,
  }));

  it("shows only the movement before the alert, until the whole track is asked for", async () => {
    mockApi([[/\/person-tracks\/t1\/path/, { track: TRACK, points: POINTS, truncated: false }]]);
    const before = encodeURIComponent("2026-12-01T10:00:06Z");
    renderAs("SUPERVISOR", <TrackPathPage />, `/person-tracks/t1?before=${before}`, "/person-tracks/:id");
    expect(await screen.findByRole("img", { name: /2 positions/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show the whole track" }));
    expect(screen.getByRole("img", { name: /3 positions/ })).toBeTruthy();
  });

  it("lists who was in view on an alert, linked to their path before it", async () => {
    mockApi([[/\/person-tracks\/for-alert\/a1/, [TRACK]]]);
    renderAs("ADMIN", <AlertTracksCard alertId="a1" detectedAt="2026-12-01T10:00:06Z" />);
    const link = await screen.findByRole("link", { name: /Track #7/ });
    expect(link.getAttribute("href")).toBe("/person-tracks/t1?before=2026-12-01T10%3A00%3A06Z");
  });
});
