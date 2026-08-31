import Link from "next/link";
import { api } from "@/lib/api";
import { CascadeRunner } from "@/components/CascadeRunner";

export default async function IncidentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [topology, alerts, groundTruth] = await Promise.all([
    api.topology(id),
    api.alerts(id),
    api.groundTruth(id),
  ]);

  return (
    <div>
      <Link href="/" className="text-sm text-muted hover:text-foreground">
        &larr; all incidents
      </Link>
      <h1 className="text-2xl font-semibold tracking-tight mt-2 mb-1">{groundTruth.title}</h1>
      <p className="text-sm text-muted font-mono mb-8">{id}</p>
      <CascadeRunner incidentId={id} topology={topology} alerts={alerts} groundTruth={groundTruth} />
    </div>
  );
}
