import { useLevel } from "../context/LevelContext";

const LABELS: Record<string, string> = {
  en: "English",
  no: "Norsk",
};

/**
 * Language switch.
 *
 * The language is stored on the profile and the level moves with it, because
 * "B1" English and "NO:B1" Norwegian are different levels rather than the same
 * one. Choosing a language here does not touch anything already recorded: the
 * attempt history of the other language stays where it is.
 */
export function LanguageSelect() {
  const { language, languages, setLanguage, levelsLoading } = useLevel();

  if (levelsLoading || languages.length < 2) return null;

  return (
    <div className="language-select" role="group" aria-label="Idioma">
      {languages.map((code) => (
        <button
          key={code}
          type="button"
          className={code === language ? "chip chip--on" : "chip"}
          aria-pressed={code === language}
          onClick={() => setLanguage(code)}
        >
          {LABELS[code] ?? code.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
