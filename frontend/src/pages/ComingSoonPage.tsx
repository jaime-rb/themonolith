import { Link } from "react-router-dom";
import { Badge, PageHeader } from "../components/ui";

export function ComingSoonPage({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="stack">
      <PageHeader title={title} subtitle={description} />
      <section className="panel panel--accent">
        <Badge tone="warning">{phase}</Badge>
        <h2>Planned for a later phase</h2>
        <p>
          Sprint 1 focuses on the complete loop: generation → exercise → correction → history →
          learning. This module will be built once that loop is proven and the data model is stable.
        </p>
        <Link to="/practice" className="button">
          Continue with Reading & Use of English
        </Link>
      </section>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="stack">
      <PageHeader title="Page not found" subtitle="The address does not match any module." />
      <section className="panel">
        <Link to="/" className="button">
          Back to dashboard
        </Link>
      </section>
    </div>
  );
}
