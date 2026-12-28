// User stories F-1 and F-1.2: detected people with camera and time, filtered by camera and period.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PersonTracksPage } from "../features/person-tracks/pages/PersonTracksPage";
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
    expect(screen.getByText("#7")).toBeTruthy();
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
