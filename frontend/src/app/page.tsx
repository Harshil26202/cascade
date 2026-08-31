import Link from "next/link";
import { api } from "@/lib/api";
import type { GroundTruth, IncidentMeta } from "@/lib/types";

const DIFFICULTY_STYLE: Record<string, string> = {
  standard: "bg-surface-raised text-muted border-border",
  hard_red_herring: "bg-warn/10 text-warn border-warn/30",
  hard_deep_cascade: "bg-warn/10 text-warn border-warn/30",
  hard_no_change_evidence: "bg-warn/10 text-warn border-warn/30",
  hard_underdetermined: "bg-danger/10 text-danger border-danger/30",
};

function formatDifficulty(d: string) {
  return d.replace(/^hard_/, "").replaceAll("_", " ");
}

export default async function IncidentWall() {
  const incidents = await api.listIncidents();
  const withMeta: Array<{ meta: IncidentMeta; gt: GroundTruth }> = await Promise.all(
    incidents.map(async (meta) => ({ meta, gt: await api.groundTruth(meta.incident_id) }))
  );

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight mb-1">Incidents</h1>
      <p className="text-muted mb-8 max-w-2xl">
        Ten simulated incidents, twelve services, planted faults. Pick one and
        watch Cascade separate cause from symptom, or run a baseline
        alongside it for comparison.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {withMeta.map(({ meta, gt }) => (
          <Link
            key={meta.incident_id}
            href={`/incidents/${meta.incident_id}`}
            className="group rounded-lg border border-border bg-surface p-5 hover:border-accent/50 transition-colors"
          >
            <div className="flex items-start justify-between gap-3">
              <span className="font-mono text-xs text-muted">{meta.incident_id}</span>
              <span
                className={`text-xs px-2 py-0.5 rounded-full border ${
                  DIFFICULTY_STYLE[gt.difficulty] ?? DIFFICULTY_STYLE.standard
                }`}
              >
                {formatDifficulty(gt.difficulty)}
              </span>
            </div>
            <h2 className="mt-2 font-medium group-hover:text-accent transition-colors">
              {gt.title}
            </h2>
            <p className="mt-2 text-xs text-muted font-mono">
              {meta.window_start_ts.slice(11, 19)} to {meta.window_end_ts.slice(11, 19)} UTC
            </p>
          </Link>
        ))}
      </div>
    </div>
  );
}
