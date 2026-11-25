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
        <h2>Previsto para una fase posterior</h2>
        <p>
          La fase 1 se centra en el ciclo completo: generación → ejercicio → corrección → historial
          → aprendizaje. Este módulo se construirá cuando ese ciclo esté probado y el modelo de
          datos sea estable.
        </p>
        <Link to="/practice" className="button">
          Continuar con Reading y Use of English
        </Link>
      </section>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="stack">
      <PageHeader title="Página no encontrada" subtitle="La dirección no corresponde a ningún módulo." />
      <section className="panel">
        <Link to="/" className="button">
          Volver al panel
        </Link>
      </section>
    </div>
  );
}
