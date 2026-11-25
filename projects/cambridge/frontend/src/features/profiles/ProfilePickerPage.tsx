import { useState } from "react";
import { useProfile } from "../../context/ProfileContext";
import { ErrorPanel, Loading } from "../../components/ui";
import { formatDate } from "../../utils/format";

interface Props {
  manage?: boolean;
}

export function ProfilePickerPage({ manage = false }: Props) {
  const { profile, profiles, loading, error, select, create, update, remove, clearSelection } =
    useProfile();

  const [name, setName] = useState("");
  const [color, setColor] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);

  const palette = ["#0f5f5a", "#2b5e8a", "#8a4b2b", "#6b3f8a", "#2f7a4c", "#a33b52", "#8a6b1f"];

  if (loading) return <Loading label="Cargando perfiles…" />;
  if (error && !profiles.length) return <ErrorPanel message={error} />;

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    setLocalError(null);
    if (name.trim().length < 2) {
      setLocalError("Escribe un nombre de al menos 2 caracteres.");
      return;
    }
    setBusy(true);
    try {
      await create(name.trim(), color || undefined);
      setName("");
    } catch (caught) {
      setLocalError(caught instanceof Error ? caught.message : "No se pudo crear el perfil");
    } finally {
      setBusy(false);
    }
  }

  async function handleSelect(id: number) {
    setBusy(true);
    try {
      await select(id);
    } catch (caught) {
      setLocalError(caught instanceof Error ? caught.message : "No se pudo seleccionar el perfil");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(id: number) {
    setBusy(true);
    try {
      await remove(id);
      setConfirmDelete(null);
    } catch (caught) {
      setLocalError(caught instanceof Error ? caught.message : "No se pudo borrar el perfil");
    } finally {
      setBusy(false);
    }
  }

  const isPicker = !profile || manage;

  return (
    <div className="profile-screen">
      <div className="profile-card">
        <header className="profile-card__head">
          <span className="brand__mark" aria-hidden="true">
            C
          </span>
          <div>
            <h1>{manage ? "Gestionar perfiles" : "¿Quién practica?"}</h1>
            <p className="muted">
              Los perfiles mantienen separados el historial, el progreso y las estadísticas de cada
              alumno. No hay contraseña: cualquiera con acceso a este dispositivo puede abrir
              cualquier perfil.
            </p>
          </div>
        </header>

        {localError && <ErrorPanel message={localError} />}

        {profiles.length === 0 ? (
          <p className="muted">Todavía no hay perfiles. Crea el primero para empezar.</p>
        ) : (
          <ul className="profile-list">
            {profiles.map((entry) => {
              const isActive = profile?.id === entry.id;
              return (
                <li key={entry.id} className={`profile-row ${isActive ? "is-active" : ""}`}>
                  <span
                    className="profile-avatar"
                    style={{ background: entry.avatar_color }}
                    aria-hidden="true"
                  >
                    {entry.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <div className="profile-row__body">
                    <strong>{entry.display_name}</strong>
                    <span className="muted">
                      {entry.attempts} answers · {entry.preferred_level ?? "B1"}
                      {entry.last_active_at ? ` · last seen ${formatDate(entry.last_active_at)}` : ""}
                    </span>
                  </div>
                  <div className="profile-row__actions">
                    {!isActive || manage ? (
                      <button
                        type="button"
                        className="button button--small"
                        disabled={busy}
                        onClick={() => void handleSelect(entry.id)}
                      >
                        {isActive ? "Volver a este" : "Usar perfil"}
                      </button>
                    ) : (
                      <span className="badge badge--success">Activo</span>
                    )}
                    {manage && (
                      <>
                        <button
                          type="button"
                          className="button button--small button--secondary"
                          disabled={busy}
                          onClick={() => {
                            const next = window.prompt("Nombre nuevo", entry.display_name);
                            if (next && next.trim().length >= 2) {
                              void update(entry.id, { display_name: next.trim() }).catch((caught) =>
                                setLocalError(
                                  caught instanceof Error ? caught.message : "No se pudo renombrar",
                                ),
                              );
                            }
                          }}
                        >
                          Rename
                        </button>
                        <button
                          type="button"
                          className="button button--small button--secondary"
                          disabled={busy}
                          onClick={() => {
                            void update(entry.id, { archived: true }).catch((caught) =>
                              setLocalError(
                                caught instanceof Error ? caught.message : "No se pudo archivar",
                              ),
                            );
                          }}
                        >
                          Archive
                        </button>
                        {confirmDelete === entry.id ? (
                          <button
                            type="button"
                            className="button button--small button--danger"
                            disabled={busy}
                            onClick={() => void handleDelete(entry.id)}
                          >
                            Confirm delete
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="button button--small button--danger"
                            disabled={busy}
                            onClick={() => setConfirmDelete(entry.id)}
                          >
                            Delete
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <form className="profile-form" onSubmit={handleCreate}>
          <h2>Nuevo perfil</h2>
          <label className="field">
            <span>Nombre</span>
            <input
              type="text"
              value={name}
              maxLength={40}
              placeholder="e.g. Ana"
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <div className="field">
            <span>Color</span>
            <div className="swatches" role="group" aria-label="Color del avatar">
              {palette.map((option) => (
                <button
                  key={option}
                  type="button"
                  className={`swatch ${color === option ? "is-selected" : ""}`}
                  style={{ background: option }}
                  aria-label={`Colour ${option}`}
                  aria-pressed={color === option}
                  onClick={() => setColor(option)}
                />
              ))}
            </div>
          </div>
          <div className="button-row">
            <button type="submit" className="button" disabled={busy}>
              Create and use
            </button>
            {profile && (
              <>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void clearSelection()}
                >
                  Sign out of this device
                </button>
              </>
            )}
          </div>
        </form>

        {isPicker && profile && (
          <p className="muted profile-note">
            Switching profiles never deletes data. Deleting a profile removes its answers, errors
            and statistics permanently.
          </p>
        )}
      </div>
    </div>
  );
}
