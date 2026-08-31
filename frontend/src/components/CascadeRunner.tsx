"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Alert, Approval, Decision, GroundTruth, Hypothesis, Topology } from "@/lib/types";
import { TopologyGraph } from "./TopologyGraph";
import { Postmortem } from "./Postmortem";

type Stage = "idle" | "triage" | "hypothesis" | "falsifier" | "decision";

const STAGE_ORDER: Stage[] = ["triage", "hypothesis", "falsifier", "decision"];

function StagePill({ label, active, done }: { label: string; active: boolean; done: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={`h-2.5 w-2.5 rounded-full ${
          done ? "bg-ok" : active ? "bg-accent pulse" : "bg-border"
        }`}
      />
      <span className={done || active ? "text-foreground" : "text-muted"}>{label}</span>
    </div>
  );
}

function VerdictBadge({ verdict }: { verdict?: string }) {
  const style =
    verdict === "survive"
      ? "bg-ok/10 text-ok border-ok/30"
      : verdict === "killed"
        ? "bg-danger/10 text-danger border-danger/30"
        : "bg-warn/10 text-warn border-warn/30";
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full border ${style}`}>
      {verdict ?? "pending"}
    </span>
  );
}

export function CascadeRunner({
  incidentId,
  topology,
  alerts,
  groundTruth,
}: {
  incidentId: string;
  topology: Topology;
  alerts: Alert[];
  groundTruth: GroundTruth;
}) {
  const [currentStage, setCurrentStage] = useState<Stage>("idle");
  const [triageResult, setTriageResult] = useState<{ blast_radius: string[]; suspected_origin_candidates: string[]; reasoning: string } | null>(null);
  const [hypotheses, setHypotheses] = useState<Hypothesis[]>([]);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [reveal, setReveal] = useState(false);
  const [reviewer, setReviewer] = useState("");
  const [approval, setApproval] = useState<Approval | null>(null);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    api.approval(incidentId).then(setApproval).catch(() => {});
    return () => esRef.current?.close();
  }, [incidentId]);

  function run() {
    setTriageResult(null);
    setHypotheses([]);
    setDecision(null);
    setCurrentStage("triage");

    const es = new EventSource(api.diagnoseUrl(incidentId));
    esRef.current = es;

    es.addEventListener("triage", (e) => {
      const payload = JSON.parse((e as MessageEvent).data);
      if (payload.status === "done") setTriageResult(payload.result);
    });
    es.addEventListener("hypothesis", (e) => {
      const payload = JSON.parse((e as MessageEvent).data);
      setCurrentStage("hypothesis");
      if (payload.status === "done") {
        setHypotheses((payload.result.hypotheses ?? []).map((h: Hypothesis) => ({ ...h })));
      }
    });
    es.addEventListener("falsifier", (e) => {
      const payload = JSON.parse((e as MessageEvent).data);
      setCurrentStage("falsifier");
      if (payload.status === "done") {
        setHypotheses((prev) =>
          prev.map((h) => (h.id === payload.result.id ? { ...h, ...payload.result } : h))
        );
      }
    });
    es.addEventListener("decision", (e) => {
      const payload = JSON.parse((e as MessageEvent).data);
      setDecision(payload.result);
      setCurrentStage("decision");
      es.close();
    });
    es.onerror = () => {
      es.close();
    };
  }

  async function approve() {
    if (!decision?.remediation_proposal || !reviewer) return;
    const record = await api.approve(incidentId, reviewer, decision.remediation_proposal);
    setApproval(record);
  }

  const alertingServices = [...new Set(alerts.map((a) => a.service))];
  const correct =
    decision &&
    (groundTruth.abstain_expected
      ? decision.abstained
      : !decision.abstained && decision.predicted_service === groundTruth.root_service);

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-border bg-surface p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-medium">Service topology</h2>
          {currentStage === "idle" ? (
            <button
              onClick={run}
              className="text-sm px-3 py-1.5 rounded-md bg-accent text-white hover:opacity-90 transition-opacity"
            >
              Run Cascade diagnosis
            </button>
          ) : (
            <div className="flex gap-4 text-xs">
              {STAGE_ORDER.map((s) => (
                <StagePill
                  key={s}
                  label={s}
                  active={currentStage === s}
                  done={STAGE_ORDER.indexOf(currentStage) > STAGE_ORDER.indexOf(s) || currentStage === "decision"}
                />
              ))}
            </div>
          )}
        </div>
        <TopologyGraph
          topology={topology}
          blastRadius={triageResult?.blast_radius ?? []}
          alerting={alertingServices}
          predicted={decision?.predicted_service ?? null}
        />
        <div className="flex gap-4 mt-2 text-xs text-muted">
          <span><span className="inline-block h-2 w-2 rounded-full bg-warn mr-1" />alerting</span>
          <span><span className="inline-block h-2 w-2 rounded-full bg-accent mr-1" />blast radius</span>
          <span><span className="inline-block h-2 w-2 rounded-full bg-danger mr-1" />predicted origin</span>
        </div>
      </div>

      {triageResult && (
        <div className="rounded-lg border border-border bg-surface p-5">
          <h3 className="font-medium mb-2">Triage</h3>
          <p className="text-sm text-muted mb-2">{triageResult.reasoning}</p>
          <p className="text-xs">
            <span className="text-muted">origin candidates, </span>
            {triageResult.suspected_origin_candidates?.join(", ")}
          </p>
        </div>
      )}

      {hypotheses.length > 0 && (
        <div className="rounded-lg border border-border bg-surface p-5">
          <h3 className="font-medium mb-3">Hypothesis board</h3>
          <div className="space-y-3">
            {hypotheses.map((h) => (
              <div key={h.id} className="rounded-md border border-border bg-surface-raised p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm">{h.service}</span>
                  <VerdictBadge verdict={h.verdict} />
                </div>
                <p className="text-sm text-muted mt-1">{h.claim}</p>
                {h.explanation && (
                  <p className="text-xs text-muted mt-2 border-t border-border pt-2">{h.explanation}</p>
                )}
                {h.evidence && h.evidence.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {h.evidence.map((ev, i) => (
                      <li key={i} className="text-xs font-mono text-muted">
                        [{ev.type}] {ev.service} {ev.ts ?? ""} {ev.message ?? ev.text ?? ""}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {decision && (
        <div className="rounded-lg border border-border bg-surface p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-medium">Decision</h3>
            <button onClick={() => setReveal((v) => !v)} className="text-xs text-muted underline">
              {reveal ? "hide" : "show"} ground truth
            </button>
          </div>
          <p className="text-lg font-mono">
            {decision.abstained ? "ABSTAIN" : decision.predicted_service}
          </p>
          {reveal && (
            <p className={`text-xs mt-1 font-mono ${correct ? "text-ok" : "text-danger"}`}>
              ground truth, {groundTruth.abstain_expected ? "ABSTAIN" : groundTruth.root_service}
              {" "}({correct ? "correct" : "incorrect"})
            </p>
          )}

          {decision.remediation_proposal && (
            <div className="mt-4 rounded-md border border-warn/30 bg-warn/5 p-3">
              <p className="text-sm font-medium text-warn mb-1">Proposed remediation, requires approval</p>
              <p className="text-sm text-muted">{decision.remediation_proposal}</p>
              {approval ? (
                <p className="text-xs text-ok mt-2">
                  approved by {approval.reviewer} at {approval.approved_at}
                </p>
              ) : (
                <div className="flex gap-2 mt-3">
                  <input
                    value={reviewer}
                    onChange={(e) => setReviewer(e.target.value)}
                    placeholder="reviewer name"
                    className="text-sm px-2 py-1 rounded border border-border bg-background flex-1"
                  />
                  <button
                    onClick={approve}
                    disabled={!reviewer}
                    className="text-sm px-3 py-1 rounded-md bg-ok text-black disabled:opacity-40"
                  >
                    Approve
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="mt-4">
            <Postmortem markdown={decision.postmortem_md} />
          </div>
        </div>
      )}
    </div>
  );
}
