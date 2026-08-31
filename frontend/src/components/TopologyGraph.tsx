"use client";

import type { Topology } from "@/lib/types";

const POSITIONS: Record<string, [number, number]> = {
  "edge-gateway": [400, 30],
  "web-bff": [400, 105],
  "auth-svc": [110, 190],
  "catalog-svc": [290, 190],
  "cart-svc": [470, 190],
  "checkout-svc": [660, 190],
  "search-svc": [290, 275],
  "pricing-svc": [400, 275],
  "inventory-svc": [540, 275],
  "payment-svc": [660, 275],
  "order-svc": [770, 275],
  "notification-svc": [770, 355],
};

export function TopologyGraph({
  topology,
  blastRadius = [],
  alerting = [],
  predicted = null,
}: {
  topology: Topology;
  blastRadius?: string[];
  alerting?: string[];
  predicted?: string | null;
}) {
  const edges: Array<[string, string]> = [];
  for (const [name, spec] of Object.entries(topology.services)) {
    for (const child of spec.calls) {
      edges.push([name, child]);
    }
  }

  const nodeColor = (name: string) => {
    if (name === predicted) return "var(--danger)";
    if (alerting.includes(name)) return "var(--warn)";
    if (blastRadius.includes(name)) return "var(--accent)";
    return "var(--border)";
  };

  return (
    <svg viewBox="0 0 860 390" className="w-full h-auto">
      {edges.map(([from, to]) => {
        const [x1, y1] = POSITIONS[from];
        const [x2, y2] = POSITIONS[to];
        return (
          <line
            key={`${from}-${to}`}
            x1={x1}
            y1={y1 + 12}
            x2={x2}
            y2={y2 - 12}
            stroke="var(--border)"
            strokeWidth={1.5}
          />
        );
      })}
      {Object.entries(POSITIONS).map(([name, [x, y]]) => (
        <g key={name}>
          <circle
            cx={x}
            cy={y}
            r={name === predicted ? 15 : 11}
            fill="var(--surface)"
            stroke={nodeColor(name)}
            strokeWidth={name === predicted ? 3 : 2}
          />
          {alerting.includes(name) && (
            <circle cx={x} cy={y} r={11} fill="none" stroke="var(--warn)" strokeWidth={2} className="pulse" />
          )}
          <text
            x={x}
            y={y + 26}
            textAnchor="middle"
            fontSize={11}
            fontFamily="var(--font-mono)"
            fill={name === predicted ? "var(--danger)" : "var(--muted)"}
          >
            {name}
          </text>
        </g>
      ))}
    </svg>
  );
}
