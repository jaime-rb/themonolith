export function percent(value: number, digits = 0): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDay(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

export function titleCase(value: string): string {
  return value
    .toLowerCase()
    .split(/[\s_]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function categoryLabel(value: string): string {
  return titleCase(value);
}

export function reasonLabel(reason: string): string {
  const labels: Record<string, string> = {
    review_due: "Review due",
    weak: "Needs work",
    new: "New topic",
    consolidate: "Consolidate",
    keep_practising: "Keep practising",
  };
  return labels[reason] ?? titleCase(reason);
}

export function reasonTone(reason: string): "danger" | "warning" | "success" | "neutral" {
  if (reason === "weak") return "danger";
  if (reason === "review_due") return "warning";
  if (reason === "consolidate") return "success";
  return "neutral";
}

export function masteryLabel(mastery: number): string {
  if (mastery >= 0.8) return "Strong";
  if (mastery >= 0.55) return "Developing";
  return "Needs work";
}

export function masteryTone(mastery: number): "success" | "warning" | "danger" {
  if (mastery >= 0.8) return "success";
  if (mastery >= 0.55) return "warning";
  return "danger";
}
