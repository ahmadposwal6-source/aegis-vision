import { Check, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { Button, Field, useToast } from "../../../components/ui";
import { assistantApi } from "../api";
import type { Proposal } from "../types";

const DECIDED = { APPROVED: "Approved and done.", REJECTED: "Rejected. Nothing was changed.", REPLACED: "Replaced by a newer proposal." };

/** One action prepared by the assistant, with Approve and Reject (user story F-10.2). */
export function ProposalCard({ proposal }: { proposal: Proposal }) {
  const toast = useToast();
  const [current, setCurrent] = useState(proposal);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const isStatus = current.action === "CHANGE_STATUS";

  async function decide(kind: "approve" | "reject") {
    setBusy(kind);
    try {
      setCurrent(await (kind === "approve" ? assistantApi.approve(current.id, note.trim() || null) : assistantApi.reject(current.id)));
    } catch (e) {
      toast("error", e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="card" aria-label={`Proposed action for ${current.incident_reference}`}>
      <p className="m-0">
        <strong>Proposed action:</strong>{" "}
        {isStatus ? `change the status to ${current.to_status?.replace(/_/g, " ").toLowerCase()}` : "add this note"} on{" "}
        <Link to={`/incidents/${current.incident_id}`}>{current.incident_reference}</Link>
      </p>
      {current.note && <blockquote className="prewrap small">{current.note}</blockquote>}
      {current.status !== "PENDING" ? (
        <p className="muted small m-0" role="status">
          {DECIDED[current.status]}
        </p>
      ) : (
        <>
          {isStatus && (
            <Field label="Note for the case" hint="Needed to resolve, dismiss or reopen a case.">
              <input value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
            </Field>
          )}
          <div className="actions">
            <Button icon={Check} loading={busy === "approve"} disabled={busy !== null} onClick={() => void decide("approve")}>
              Approve
            </Button>
            <Button variant="secondary" icon={X} loading={busy === "reject"} disabled={busy !== null} onClick={() => void decide("reject")}>
              Reject
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
