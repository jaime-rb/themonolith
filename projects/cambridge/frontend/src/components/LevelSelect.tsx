import { levelCefr, useLevel } from "../context/LevelContext";

export function LevelSelect({ compact = false }: { compact?: boolean }) {
  const { level, setLevel, languageLevels, levelsLoading, levelSaveError } = useLevel();

  return (
    <label
      className={`level-select ${compact ? "level-select--compact" : ""}`}
      title={
        levelSaveError
          ? `Nivel aplicado en este navegador pero no guardado en el perfil: ${levelSaveError}`
          : "Se aplica a este perfil y se recuerda la próxima vez"
      }
    >
      <span className="level-select__label">
        Nivel de práctica
        {levelSaveError && (
          <span className="level-select__warning" aria-hidden="true">
            {" "}
            !
          </span>
        )}
      </span>
      <select
        value={level}
        onChange={(event) => setLevel(event.target.value)}
        disabled={levelsLoading || languageLevels.length === 0}
        aria-label="Nivel de práctica"
      >
        {languageLevels.length === 0 && <option value={level}>{levelCefr(level)}</option>}
        {languageLevels.map((entry) => (
          <option key={entry.code} value={entry.code}>
            {entry.name} · {entry.exam_name}
          </option>
        ))}
      </select>
    </label>
  );
}
