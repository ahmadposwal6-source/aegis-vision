import { MessagesSquare, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { Button } from "../../../components/ui";
import { assistantApi } from "../api";
import type { AssistantExchange } from "../types";
import { MessageView } from "./AnswerCard";
import { ProposalCard } from "./ProposalCard";

/** "Investigate with AI" on Incident Detail (Org Admin / Supervisor page 6 items 9–12; decision D-027): one click
 * builds the case's full timeline, related events within ±30 minutes nearby and the missing-evidence / footage-gap
 * check, read-only, in a case chat the user can continue on the AI Investigation page. On Alert Detail it runs the
 * guided investigation of that alert and shows each stage (user story F-10.4). */
export function InvestigatePanel(props: { incidentId: string; reference: string } | { alertId: string }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AssistantExchange | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await ("alertId" in props ? assistantApi.investigateAlert(props.alertId) : assistantApi.investigate(props.incidentId)));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card ai-investigate" aria-labelledby="investigate-title" data-testid="investigate-panel">
      <div className="card-head">
        <h2 id="investigate-title">Investigate with AI</h2>
        <Button icon={Sparkles} loading={busy} onClick={() => void run()} data-testid="investigate-run">
          {result ? "Run again" : "Investigate with AI"}
        </Button>
      </div>
      {!result && !error && (
        <p className="muted small m-0">
          {"alertId" in props
            ? "Goes through the alert stage by stage: the response, related events, footage and evidence, your policy documents, and recommended next steps. It changes nothing without your approval."
            : `Builds ${props.reference}'s timeline, finds related alerts, manual reports and Re-ID observations within ±30 minutes nearby, and checks for missing footage or evidence. Read-only; it never names a culprit.`}
        </p>
      )}
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <>
          <ol className="plain ai-thread">
            <MessageView message={result.assistant_message} />
          </ol>
          {result.proposal && <ProposalCard key={result.proposal.id} proposal={result.proposal} />}
          <Link className="btn btn-secondary btn-md" to={`/assistant?session=${result.session.id}`} data-testid="continue-chat">
            <MessagesSquare className="icon" aria-hidden="true" /> Continue in the AI chat
          </Link>
        </>
      )}
    </section>
  );
}
