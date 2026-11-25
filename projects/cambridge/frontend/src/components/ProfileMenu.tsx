import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useProfile } from "../context/ProfileContext";

export function ProfileMenu() {
  const { profile, profiles, select, clearSelection } = useProfile();
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    function handleClick(event: MouseEvent) {
      if (container.current && !container.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleClick);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  if (!profile) return null;

  const others = profiles.filter((entry) => entry.id !== profile.id);

  return (
    <div className="profile-menu" ref={container}>
      <button
        type="button"
        className="profile-menu__trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="profile-avatar profile-avatar--small" style={{ background: profile.avatar_color }}>
          {profile.display_name.slice(0, 1).toUpperCase()}
        </span>
        <span className="profile-menu__name">{profile.display_name}</span>
        <span aria-hidden="true">▾</span>
      </button>

      {open && (
        <div className="profile-menu__panel" role="menu">
          {others.length > 0 && (
            <>
              <span className="profile-menu__label">Cambiar de perfil</span>
              {others.map((entry) => (
                <button
                  key={entry.id}
                  type="button"
                  role="menuitem"
                  className="profile-menu__item"
                  onClick={() => {
                    setOpen(false);
                    void select(entry.id);
                  }}
                >
                  <span className="profile-avatar profile-avatar--small" style={{ background: entry.avatar_color }}>
                    {entry.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span>{entry.display_name}</span>
                </button>
              ))}
            </>
          )}
          <Link to="/profiles" className="profile-menu__item" role="menuitem" onClick={() => setOpen(false)}>
            Gestionar perfiles
          </Link>
          <button
            type="button"
            role="menuitem"
            className="profile-menu__item"
            onClick={() => {
              setOpen(false);
              void clearSelection();
            }}
          >
            Cerrar sesión
          </button>
        </div>
      )}
    </div>
  );
}
