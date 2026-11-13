import { NavLink, Outlet } from "react-router-dom";
import { GoalSelect } from "./GoalSelect";
import { LevelSelect } from "./LevelSelect";
import { ProfileMenu } from "./ProfileMenu";

const navigation = [
  { to: "/", label: "Panel", end: true },
  { to: "/session", label: "Sesión adaptativa" },
  { to: "/practice", label: "Práctica" },
  { to: "/grammar-vocabulary", label: "Gramática y vocabulario" },
  { to: "/rephrasing", label: "Rephrasing" },
  { to: "/vocabulary", label: "Repaso de palabras" },
  { to: "/writing", label: "Writing" },
  { to: "/listening", label: "Listening" },
  { to: "/speaking", label: "Speaking" },
  { to: "/mock-exams", label: "Exámenes completos" },
  { to: "/errors", label: "Banco de errores" },
  { to: "/progress", label: "Progreso" },
  { to: "/statistics", label: "Estadísticas" },
  { to: "/settings", label: "Ajustes" },
];

export function Layout() {
  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="brand">
          <span className="brand__mark" aria-hidden="true">
            C
          </span>
          <span>
            <strong>Cambridge English Trainer</strong>
            <small>Práctica adaptativa de examen</small>
          </span>
        </NavLink>
        <div className="topbar__controls">
          <LevelSelect />
          <GoalSelect />
          <ProfileMenu />
        </div>
      </header>

      <div className="app-body">
        <nav className="sidebar" aria-label="Navegación principal">
          <ul>
            {navigation.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-link ${isActive ? "is-active" : ""}`}
                >
                  <span>{item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
          <p className="sidebar__note">
            MVP local · contenido piloto de B1 y C1. El progreso se guarda en este dispositivo y se
            separa por perfil.
          </p>
        </nav>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
