import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import { Button, DataTable, ErrorState, LoadingState, PageHeader } from "../../../components/ui";
import { useAsync } from "../../../hooks/useAsync";
import { formatDateTime } from "../../../lib/format";
import { personTracks, type TrackPoint } from "../api";

const WIDTH = 1600;
const HEIGHT = 900;

/** Where the person stood: the middle of the box's lower edge. */
function foot(p: TrackPoint): [number, number] {
  return [((p.x1 + p.x2) / 2) * WIDTH, p.y2 * HEIGHT];
}

function PathDrawing({ points }: { points: TrackPoint[] }) {
  const first = foot(points[0]);
  const last = points[points.length - 1];
  const [endX, endY] = foot(last);
  return (
    <svg
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={`Path in the camera picture, ${points.length} positions`}
      style={{ width: "100%", maxWidth: 800, border: "1px solid currentColor", borderRadius: 8 }}
    >
      <polyline points={points.map((p) => foot(p).join(",")).join(" ")} fill="none" stroke="currentColor" strokeWidth={6} />
      <rect
        x={last.x1 * WIDTH}
        y={last.y1 * HEIGHT}
        width={(last.x2 - last.x1) * WIDTH}
        height={(last.y2 - last.y1) * HEIGHT}
        fill="none"
        stroke="currentColor"
        strokeWidth={3}
        strokeDasharray="12 8"
      />
      <circle cx={first[0]} cy={first[1]} r={14} fill="none" stroke="currentColor" strokeWidth={5} />
      <circle cx={endX} cy={endY} r={14} fill="currentColor" />
    </svg>
  );
}

/** The path of one track (user story F-2.2). With ?before=<time> (from an alert) only the movement up to then. */
export function TrackPathPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const before = params.get("before");
  const [whole, setWhole] = useState(false);
  const path = useAsync(() => personTracks.path(id), [id]);
  if (!path.data) return path.error ? <ErrorState error={path.error} onRetry={path.reload} /> : <LoadingState />;

  const { track, points, truncated } = path.data;
  const limit = before && !whole ? new Date(before).getTime() : Number.POSITIVE_INFINITY;
  const shown = points.filter((p) => new Date(p.seen_at).getTime() <= limit);
  return (
    <section>
      <PageHeader
        back={{ to: "/person-tracks", label: "Detected People" }}
        title={`Track #${track.track_id} · ${track.camera_name}`}
        description="The movement of one possible person in this camera's picture. The number is temporary and does not identify anyone."
        actions={
          before && (
            <Button variant="secondary" onClick={() => setWhole((v) => !v)}>
              {whole ? "Show only before the alert" : "Show the whole track"}
            </Button>
          )
        }
      />
      <section className="card">
        <p className="muted small">
          {before && !whole && `Movement up to the alert at ${formatDateTime(before)}. `}
          Open circle: start. Filled circle and dashed box: last position shown.
          {truncated && " Only the first part of this long track is shown."}
        </p>
        {shown.length === 0 ? <p className="muted">No position was recorded in this period.</p> : <PathDrawing points={shown} />}
      </section>
      <section className="card">
        <DataTable
          caption="Positions"
          columns={[
            { key: "time", header: "Time", render: (p) => formatDateTime(p.seen_at) },
            { key: "across", header: "Across the picture", align: "right", render: (p) => `${Math.round(((p.x1 + p.x2) / 2) * 100)}%` },
            { key: "down", header: "Down the picture", align: "right", render: (p) => `${Math.round(p.y2 * 100)}%` },
            { key: "confidence", header: "Confidence", align: "right", render: (p) => `${Math.round(p.confidence * 100)}%` },
          ]}
          rows={shown}
          rowKey={(p) => p.seen_at}
          empty="No position was recorded in this period."
        />
      </section>
    </section>
  );
}
