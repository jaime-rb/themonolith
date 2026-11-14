export function percent(value: number, digits = 0): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-ES", {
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
  return date.toLocaleDateString("es-ES", { day: "2-digit", month: "short", year: "numeric" });
}

export function titleCase(value: string): string {
  return value
    .toLowerCase()
    .split(/[\s_]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

/** Category codes are internal (`USE_OF_ENGLISH`), labels are for the reader. */
const CATEGORY_LABELS: Record<string, string> = {
  READING: "Comprensión lectora",
  USE_OF_ENGLISH: "Use of English",
  WRITING: "Expresión escrita",
  LISTENING: "Comprensión auditiva",
  SPEAKING: "Expresión oral",
  GRAMMAR: "Gramática",
  VOCABULARY: "Vocabulario",
};

export function categoryLabel(value: string): string {
  return CATEGORY_LABELS[value.toUpperCase()] ?? titleCase(value);
}

/** Exercise formats, as the learner sees them. */
const EXERCISE_LABELS: Record<string, string> = {
  MULTIPLE_CHOICE: "Opción múltiple",
  OPEN_CLOZE: "Huecos (open cloze)",
  WORD_FORMATION: "Formación de palabras",
  KEY_WORD_TRANSFORMATION: "Transformación (key word)",
  MATCHING: "Emparejamiento",
  GAPPED_TEXT: "Texto con huecos",
  TRUE_FALSE: "Verdadero o falso",
};

export function exerciseLabel(value: string): string {
  return EXERCISE_LABELS[value.toUpperCase()] ?? titleCase(value);
}

/** Parts of speech, which the word list stores in English. */
const POS_LABELS: Record<string, string> = {
  NOUN: "sustantivo",
  VERB: "verbo",
  ADJECTIVE: "adjetivo",
  ADVERB: "adverbio",
  PHRASE: "expresión",
  "PHRASAL VERB": "verbo compuesto",
  PREPOSITION: "preposición",
  DETERMINER: "determinante",
  PRONOUN: "pronombre",
  CONJUNCTION: "conjunción",
  EXCLAMATION: "exclamación",
  "MODAL VERB": "verbo modal",
  NUMBER: "número",
  PREFIX: "prefijo",
  SUFFIX: "sufijo",
  AUXILIARY_VERB: "verbo auxiliar",
};

export function posLabel(value: string | null | undefined): string {
  if (!value) return "";
  return POS_LABELS[value.trim().toUpperCase()] ?? value;
}

/**
 * Turn a stored exam id into its display name.
 *
 * `C1_ADVANCED` is a proper name, not running text: every part keeps its
 * capital, including the two-character level, so it reads "C1 Advanced" rather
 * than "Advanced" or "c1 advanced".
 */
/**
 * Norskprøven is one exam sat at several bands, so the band goes first:
 * "B1 · Norskprøven". Cambridge ids keep their own proper names ("C1 Advanced"),
 * which is why the two cannot share one rule.
 */
const NORSKPROVE_LABELS: Record<string, string> = {
  NORSKPROVE_A1: "A1 · Norskprøven",
  NORSKPROVE_A2: "A2 · Norskprøven",
  NORSKPROVE_B1: "B1 · Norskprøven",
  NORSKPROVE_B2: "B2 · Norskprøven",
  NORSKPROVE_C1: "C1 · Norskprøven",
};

export function examGoalLabel(value: string | null | undefined): string {
  if (!value) return "";
  const exact = NORSKPROVE_LABELS[value];
  if (exact) return exact;
  return value
    .split("_")
    .filter(Boolean)
    .map((word) =>
      word.length <= 2
        ? word.toUpperCase()
        : word.charAt(0).toUpperCase() + word.slice(1).toLowerCase(),
    )
    .join(" ");
}

/**
 * Cambridge assessment criteria, which the backend returns in English because
 * they are the official names of the bands.
 */
const CRITERION_LABELS: Record<string, string> = {
  CONTENT: "Contenido",
  COMMUNICATIVE_ACHIEVEMENT: "Logro comunicativo",
  ORGANISATION: "Organización",
  ORGANIZATION: "Organización",
  LANGUAGE: "Lengua",
  COHERENCE: "Coherencia",
  COHESION: "Cohesión",
  GRAMMAR: "Gramática",
  VOCABULARY: "Vocabulario",
  RANGE: "Riqueza de recursos",
  ACCURACY: "Corrección",
  FLUENCY: "Fluidez",
  PRONUNCIATION: "Pronunciación",
  INTERACTION: "Interacción",
  TASK_ACHIEVEMENT: "Logro de la tarea",
  LEXICAL_RESOURCE: "Recursos léxicos",
  GRAMMATICAL_RANGE: "Rango gramatical",
};

export function criterionLabel(value: string | null | undefined): string {
  if (!value) return "";
  return CRITERION_LABELS[value.trim().toUpperCase()] ?? titleCase(value);
}

/**
 * How long ago something happened, in the words a person would use.
 *
 * `toLocaleString` returns an absolute date, which is technically correct and
 * useless for "when did I last practise this": the question is about distance,
 * not about the date. Returns null when there is nothing to measure.
 */
export function relativeTime(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;

  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return "Hace un momento";

  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `Hace ${minutes} ${minutes === 1 ? "minuto" : "minutos"}`;

  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `Hace ${hours} ${hours === 1 ? "hora" : "horas"}`;

  const days = Math.floor(hours / 24);
  if (days < 30) return `Hace ${days} ${days === 1 ? "día" : "días"}`;

  const months = Math.floor(days / 30);
  if (months < 12) return `Hace ${months} ${months === 1 ? "mes" : "meses"}`;

  const years = Math.floor(days / 365);
  return `Hace ${years} ${years === 1 ? "año" : "años"}`;
}

export function reasonLabel(reason: string): string {
  const labels: Record<string, string> = {
    review_due: "Repaso pendiente",
    weak: "Necesita trabajo",
    new: "Tema nuevo",
    consolidate: "Consolidar",
    keep_practising: "Seguir practicando",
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
  if (mastery >= 0.8) return "Fuerte";
  if (mastery >= 0.55) return "En desarrollo";
  return "Necesita trabajo";
}

export function masteryTone(mastery: number): "success" | "warning" | "danger" {
  if (mastery >= 0.8) return "success";
  if (mastery >= 0.55) return "warning";
  return "danger";
}
