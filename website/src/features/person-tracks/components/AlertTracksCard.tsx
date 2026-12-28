import { Link } from "react-router-dom";

import { ErrorState, LoadingState } from "../../../components/ui";
import { useAsync } from "../../../hooks/useAsync";
import { formatDateTime } from "../../../lib/format";
import { personTracks } from "../api";

/** The tracked people in view on the alert's camera when it was detected (user story F-2.3). Being in view does not
 * mean taking part. */
export function AlertTracksCard({ alertId, detectedAt }: { alertId: string; detectedAt: string }) {
  const found = useAsync(() => personTracks.forAlert(alertId), [alertId]);
  return (
    <section className="card" aria-labelledby="alert-tracks-title">
      <h2 id="alert-tracks-title">People in view</h2>
      {found.error ? (
        <ErrorState error={found.error} onRetry={found.reload} />
      ) : !found.data ? (
        <LoadingState />
      ) : found.data.length === 0 ? (
        <p className="muted small">No tracked person was in view on this camera at that moment.</p>
      ) : (
        <>
          <p className="muted small">In view when the alert was detected. This does not mean they were involved.</p>
          <ul className="plain stack">
            {found.data.map((t) => (
              <li key={t.id}>
                <Link to={`/person-tracks/${t.id}?before=${encodeURIComponent(detectedAt)}`}>Track #{t.track_id}</Link>{" "}
                <span className="muted small">
                  {formatDateTime(t.first_seen_at)} – {formatDateTime(t.last_seen_at)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
