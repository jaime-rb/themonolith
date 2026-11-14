import { useLevel } from "../context/LevelContext";
import { FlagIcon } from "./FlagIcon";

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
          aria-label={`Estudiar en ${LABELS[code] ?? code.toUpperCase()}`}
          title={`Estudiar en ${LABELS[code] ?? code.toUpperCase()}`}
          onClick={() => setLanguage(code)}
        >
          <FlagIcon language={code} />
          <span>{LABELS[code] ?? code.toUpperCase()}</span>
        </button>
      ))}
    </div>
  );
}
