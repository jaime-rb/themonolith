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
export function examGoalLabel(value: string | null | undefined): string {
  if (!value) return "";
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
