"use client";

import type { ReactNode } from "react";

// A small purpose built renderer for the specific markdown shape
// agent/postmortem.py produces, not a general markdown parser.
export function Postmortem({ markdown }: { markdown: string }) {
  const lines = markdown.split("\n");
  const blocks: ReactNode[] = [];
  let listBuffer: string[] = [];

  const flushList = (key: string) => {
    if (listBuffer.length === 0) return;
    blocks.push(
      <ul key={key} className="list-disc list-inside space-y-0.5 text-sm text-muted">
        {listBuffer.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    );
    listBuffer = [];
  };

  lines.forEach((line, i) => {
    if (line.startsWith("# ")) {
      flushList(`l${i}`);
      blocks.push(
        <h2 key={i} className="text-lg font-semibold mt-4 first:mt-0">
          {line.slice(2)}
        </h2>
      );
    } else if (line.startsWith("## ")) {
      flushList(`l${i}`);
      blocks.push(
        <h3 key={i} className="text-sm font-medium text-accent mt-4 uppercase tracking-wide">
          {line.slice(3)}
        </h3>
      );
    } else if (line.startsWith("- ")) {
      listBuffer.push(line.slice(2));
    } else if (line.trim() === "") {
      flushList(`l${i}`);
    } else {
      flushList(`l${i}`);
      blocks.push(
        <p key={i} className="text-sm text-foreground/90 mt-1">
          {line}
        </p>
      );
    }
  });
  flushList("last");

  return (
    <div className="rounded-md border border-border bg-background p-4 font-sans">
      {blocks}
    </div>
  );
}
