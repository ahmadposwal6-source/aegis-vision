// User stories F-10.2 (approve or reject a proposed action) and F-10.3 (policy documents).
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProposalCard } from "../features/assistant/components/ProposalCard";
import { PoliciesPage } from "../features/assistant/pages/PoliciesPage";
import { InvestigatePanel } from "../features/assistant/components/InvestigatePanel";
import type { Proposal } from "../features/assistant/types";
import { mockApi, renderAs } from "./helpers";

const PROPOSAL: Proposal = {
  id: "p1", incident_id: "i1", incident_reference: "INC-000004", action: "CHANGE_STATUS", note: null, to_status: "RESOLVED",
  status: "PENDING", created_at: "2026-12-01T10:00:00Z", decided_at: null,
};
const DOCUMENT = { id: "d1", title: "Evacuation policy", file_name: "evac.pdf", page_count: 4, uploaded_by_name: "Admin A", created_at: "2026-12-01T10:00:00Z" };

describe("Proposed actions", () => {
  it("does nothing until approved, then sends the note once", async () => {
    const calls = mockApi([[/\/proposals\/p1\/approve/, { ...PROPOSAL, status: "APPROVED" }]]);
    renderAs("SUPERVISOR", <ProposalCard proposal={PROPOSAL} />);
    expect(calls).toHaveLength(0);
    fireEvent.change(screen.getByLabelText(/Note for the case/), { target: { value: "Checked on site" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Approved and done.")).toBeTruthy();
    expect(calls).toHaveLength(1);
    expect(calls[0].body).toEqual({ note: "Checked on site" });
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("can be rejected, and stays waiting when the change is refused", async () => {
    mockApi([
      [/\/proposals\/p1\/approve/, { detail: "Add a note explaining this change.", code: "NOTE_REQUIRED" }, 422],
      [/\/proposals\/p1\/reject/, { ...PROPOSAL, status: "REJECTED" }],
    ]);
    renderAs("ADMIN", <ProposalCard proposal={PROPOSAL} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/Add a note explaining/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText("Rejected. Nothing was changed.")).toBeTruthy();
  });
});

describe("Policy documents", () => {
  it("lets an Admin add a document", async () => {
    const calls = mockApi([
      { method: "POST", url: /\/assistant\/policies$/, body: DOCUMENT, status: 201 },
      [/\/assistant\/policies$/, [DOCUMENT]],
    ]);
    renderAs("ADMIN", <PoliciesPage />);
    expect(await screen.findByText("Evacuation policy")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Remove Evacuation policy" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/^Title/), { target: { value: "Gate SOP" } });
    fireEvent.change(screen.getByLabelText(/^Document/), { target: { files: [new File(["text"], "gate.txt")] } });
    expect((screen.getByRole("button", { name: "Add document" }) as HTMLButtonElement).disabled).toBe(false);
    // jsdom does not count files set by a test for its "required" check, so the form is submitted directly.
    fireEvent.submit(screen.getByRole("form", { name: "Add a document" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const form = calls.find((c) => c.method === "POST")?.body as FormData;
    expect(form.get("title")).toBe("Gate SOP");
  });

  it("is read-only for Supervisors", async () => {
    mockApi([[/\/assistant\/policies$/, [DOCUMENT]]]);
    renderAs("SUPERVISOR", <PoliciesPage />);
    expect(await screen.findByText("Evacuation policy")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Add document|Remove/ })).toBeNull();
  });
});

describe("Guided investigation of an alert (F-10.4, F-10.5)", () => {
  it("shows every stage and the input and output of each tool", async () => {
    const calls = mockApi([[/\/assistant\/alerts\/a1\/investigate$/, {
      session: { id: "s1", title: "t" },
      proposal: PROPOSAL,
      assistant_message: {
        id: "m1", session_id: "s1", role: "ASSISTANT", content: "Possible event", citations: [], insufficient_evidence: false,
        provider: "deterministic", model_name: null, created_at: "2026-12-01T10:00:00Z",
        blocks: [{ type: "stages", title: "Investigation stages", items: [
          { title: "Read the alert", status: "DONE", summary: "Weapon on Gate" },
          { title: "Recommend next steps", status: "WAITING", summary: "Escalate" },
        ] }],
        tool_calls: [{ tool: "alert_facts", arguments: { alert: "a1" }, outcome: "OK", rows: 1, latency_ms: 2, output: { camera: "Gate cam" } }],
      },
    }]]);
    renderAs("SUPERVISOR", <InvestigatePanel alertId="a1" />);
    fireEvent.click(screen.getByTestId("investigate-run"));
    expect(await screen.findByText("1. Read the alert")).toBeTruthy();
    expect(screen.getByText("Waiting for you")).toBeTruthy();
    expect(screen.getByText(/"alert": "a1"/)).toBeTruthy();
    expect(screen.getByText(/"camera": "Gate cam"/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(calls).toHaveLength(1);
  });
});
