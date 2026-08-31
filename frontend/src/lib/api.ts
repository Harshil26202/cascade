import type {
  Alert,
  Approval,
  Changes,
  GroundTruth,
  IncidentMeta,
  LogLine,
  MetricRow,
  Topology,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path} failed with ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  listIncidents: () => getJson<IncidentMeta[]>("/incidents"),
  topology: (id: string) => getJson<Topology>(`/incidents/${id}/topology`),
  alerts: (id: string) => getJson<Alert[]>(`/incidents/${id}/alerts`),
  metrics: (id: string, service: string) =>
    getJson<MetricRow[]>(`/incidents/${id}/metrics?service=${encodeURIComponent(service)}`),
  logs: (id: string, params: { service?: string; level?: string; limit?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.service) qs.set("service", params.service);
    if (params.level) qs.set("level", params.level);
    if (params.limit) qs.set("limit", String(params.limit));
    return getJson<LogLine[]>(`/incidents/${id}/logs?${qs.toString()}`);
  },
  changes: (id: string) => getJson<Changes>(`/incidents/${id}/changes`),
  groundTruth: (id: string) => getJson<GroundTruth>(`/incidents/${id}/ground_truth`),
  approval: (id: string) => getJson<Approval | null>(`/incidents/${id}/approval`),
  diagnoseUrl: (id: string) => `${BASE}/incidents/${id}/diagnose`,
  approve: async (id: string, reviewer: string, remediationProposal: string): Promise<Approval> => {
    const res = await fetch(`${BASE}/incidents/${id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer, remediation_proposal: remediationProposal }),
    });
    if (!res.ok) throw new Error(`approve failed with ${res.status}`);
    return res.json();
  },
};
