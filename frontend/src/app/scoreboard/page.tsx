import fs from "node:fs/promises";
import path from "node:path";

interface ScoreRow {
  incident_id: string;
  difficulty: string;
  expected_abstain: boolean;
  expected_root: string | null;
  predicted: string | null;
  abstained: boolean;
  correct_top1: boolean;
}

interface ScoreResult {
  summary: {
    n_incidents: number;
    top1_accuracy: number;
    top3_accuracy: number;
    mrr: number;
    overconfidence_rate: number;
    underconfidence_rate: number;
  };
  rows: ScoreRow[];
}

const RESULTS_DIR = path.join(process.cwd(), "..", "results");

async function loadResult(file: string): Promise<ScoreResult | null> {
  try {
    const raw = await fs.readFile(path.join(RESULTS_DIR, file), "utf-8");
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function Metric({ label, value }: { label: string; value: number | string }) {
  return (
    <div>
      <p className="text-xs text-muted uppercase tracking-wide">{label}</p>
      <p className="text-xl font-mono mt-0.5">{value}</p>
    </div>
  );
}

function SystemCard({ name, result }: { name: string; result: ScoreResult | null }) {
  if (!result) {
    return (
      <div className="rounded-lg border border-border bg-surface p-5">
        <h3 className="font-medium mb-3">{name}</h3>
        <p className="text-sm text-muted">not measured yet</p>
      </div>
    );
  }
  const s = result.summary;
  return (
    <div className="rounded-lg border border-border bg-surface p-5">
      <h3 className="font-medium mb-4">{name}</h3>
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <Metric label="top1" value={s.top1_accuracy.toFixed(2)} />
        <Metric label="top3" value={s.top3_accuracy.toFixed(2)} />
        <Metric label="mrr" value={s.mrr.toFixed(2)} />
        <Metric label="incidents" value={s.n_incidents} />
        <Metric label="overconfident" value={s.overconfidence_rate.toFixed(2)} />
        <Metric label="underconfident" value={s.underconfidence_rate.toFixed(2)} />
      </div>
    </div>
  );
}

export default async function ScoreboardPage() {
  const [b0, b1, cascade] = await Promise.all([
    loadResult("b0.json"),
    loadResult("baseline_b1.json"),
    loadResult("cascade.json"),
  ]);

  const allIncidentIds = [
    ...new Set([b0, b1, cascade].filter(Boolean).flatMap((r) => r!.rows.map((row) => row.incident_id))),
  ].sort();

  const byId = (result: ScoreResult | null) => {
    const m = new Map<string, ScoreRow>();
    result?.rows.forEach((r) => m.set(r.incident_id, r));
    return m;
  };
  const b0ById = byId(b0);
  const b1ById = byId(b1);
  const cascadeById = byId(cascade);

  const cell = (row: ScoreRow | undefined) => {
    if (!row) return <span className="text-muted">-</span>;
    const label = row.abstained ? "ABSTAIN" : row.predicted ?? "-";
    return (
      <span className={row.correct_top1 ? "text-ok" : "text-danger"}>{label}</span>
    );
  };

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight mb-1">Scoreboard</h1>
      <p className="text-muted mb-8 max-w-2xl">
        Same ten incidents, same scoring, three systems. Numbers come straight
        from <code className="font-mono text-xs">results/*.json</code>, never
        hand typed.
      </p>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        <SystemCard name="B0, naive prompt" result={b0} />
        <SystemCard name="B1, deploy correlation" result={b1} />
        <SystemCard name="Cascade" result={cascade} />
      </div>

      {cascade && cascade.summary.n_incidents < 10 && (
        <p className="text-xs text-warn mb-8 max-w-2xl">
          Cascade is scored on {cascade.summary.n_incidents} of 10 incidents,
          hand verified under gpt-5.6-terra before the OpenAI project ran out
          of credit mid sweep. See CHANGELOG.md for exactly what happened
          and why the remaining incidents are not included here rather than
          filled in with an unverified number.
        </p>
      )}

      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border text-left text-muted">
              <th className="p-3 font-normal">incident</th>
              <th className="p-3 font-normal">expected</th>
              <th className="p-3 font-normal">B0</th>
              <th className="p-3 font-normal">B1</th>
              <th className="p-3 font-normal">Cascade</th>
            </tr>
          </thead>
          <tbody>
            {allIncidentIds.map((id) => {
              const row = b0ById.get(id) ?? b1ById.get(id) ?? cascadeById.get(id);
              return (
                <tr key={id} className="border-b border-border last:border-0 font-mono">
                  <td className="p-3 text-xs">{id}</td>
                  <td className="p-3 text-xs">
                    {row?.expected_abstain ? "ABSTAIN" : row?.expected_root}
                  </td>
                  <td className="p-3 text-xs">{cell(b0ById.get(id))}</td>
                  <td className="p-3 text-xs">{cell(b1ById.get(id))}</td>
                  <td className="p-3 text-xs">{cell(cascadeById.get(id))}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
