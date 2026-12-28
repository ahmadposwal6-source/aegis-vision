import { RotateCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { Button, DataTable, ErrorState, Field, PageHeader, Pagination, type Column } from "../../../components/ui";
import { useAsync } from "../../../hooks/useAsync";
import { formatDateTime } from "../../../lib/format";
import { cameras } from "../../cameras";
import { personTracks, type PersonTrack } from "../api";

const LIMIT = 50;

const COLUMNS: Column<PersonTrack>[] = [
  { key: "camera", header: "Camera", render: (t) => t.camera_name },
  { key: "location", header: "Location", render: (t) => t.location ?? "—" },
  { key: "track", header: "Track", render: (t) => <Link to={`/person-tracks/${t.id}`}>#{t.track_id} path</Link> },
  { key: "first", header: "First seen", render: (t) => formatDateTime(t.first_seen_at) },
  { key: "last", header: "Last seen", render: (t) => formatDateTime(t.last_seen_at) },
  { key: "confidence", header: "Best confidence", align: "right", render: (t) => `${Math.round(t.max_confidence * 100)}%` },
];

/** People detected by the cameras running human detection, by camera and period (user stories F-1, F-1.2). */
export function PersonTracksPage() {
  const cameraList = useAsync(() => cameras.list(), []);
  const [camera, setCamera] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const invalid = Boolean(from && to && new Date(to) < new Date(from));
  const found = useAsync(
    () =>
      invalid
        ? Promise.resolve({ total: 0, items: [] })
        : personTracks.list({
            camera_id: camera || undefined,
            since: from ? new Date(from).toISOString() : undefined,
            until: to ? new Date(to).toISOString() : undefined,
            limit: LIMIT,
            offset,
          }),
    [camera, from, to, offset, invalid],
  );

  function filter(change: () => void) {
    change();
    setOffset(0);
  }

  return (
    <section>
      <PageHeader
        title="Detected People"
        description="Possible people found by the AI on each camera. A track number is temporary and belongs to one camera; it does not identify anyone."
        actions={
          <Button variant="secondary" icon={RotateCw} onClick={found.reload}>
            Refresh
          </Button>
        }
      />
      <section className="card" aria-label="Filters">
        <div className="form-grid">
          <Field label="Camera">
            <select value={camera} onChange={(e) => filter(() => setCamera(e.target.value))}>
              <option value="">All cameras</option>
              {(cameraList.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="From">
            <input type="datetime-local" value={from} onChange={(e) => filter(() => setFrom(e.target.value))} />
          </Field>
          <Field label="To">
            <input type="datetime-local" value={to} onChange={(e) => filter(() => setTo(e.target.value))} />
          </Field>
        </div>
        {invalid && (
          <p className="notice warning" role="alert">
            The end of the period is before its start.
          </p>
        )}
      </section>
      <section className="card">
        {found.error ? (
          <ErrorState error={found.error} onRetry={found.reload} />
        ) : (
          <>
            <DataTable
              caption="Detected people"
              columns={COLUMNS}
              rows={found.data?.items ?? []}
              rowKey={(t) => t.id}
              loading={found.loading && !found.data}
              empty="No person was detected for these filters. Detections come from cameras with human detection switched on and are kept as long as recordings."
            />
            <Pagination total={found.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </section>
    </section>
  );
}
