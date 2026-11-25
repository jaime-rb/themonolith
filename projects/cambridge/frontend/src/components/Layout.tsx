import { NavLink, Outlet } from "react-router-dom";
import { useLevel } from "../context/LevelContext";
import { GoalSelect } from "./GoalSelect";
import { LanguageSelect } from "./LanguageSelect";
import { LevelSelect } from "./LevelSelect";
import { ProfileMenu } from "./ProfileMenu";

const navigation = [
  { to: "/", label: "Panel", end: true },
  { to: "/session", label: "Sesión adaptativa" },
  { to: "/lessons", label: "Lecciones" },
  { to: "/practice", label: "Práctica" },
  { to: "/grammar-vocabulary", label: "Gramática y vocabulario" },
  // Key word transformation is a Cambridge Part 4 task. Norskprøven has no
  // equivalent, so the section is hidden rather than filled with something the
  // exam never asks for.
  { to: "/rephrasing", label: "Rephrasing", cambridgeOnly: true },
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

const EXAM_FAMILY: Record<string, { title: string; subtitle: string }> = {
  en: { title: "Cambridge English Trainer", subtitle: "Práctica adaptativa de examen" },
  no: { title: "Norskprøvetrener", subtitle: "Tilpasset trening til Norskprøven" },
};

export function Layout() {
  const { language } = useLevel();
  const brand = EXAM_FAMILY[language] ?? EXAM_FAMILY.en;
  const items = navigation.filter((item) => !item.cambridgeOnly || language === "en");

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="brand">
          <span className="brand__mark" aria-hidden="true">
            C
          </span>
          <span>
            <strong>{brand.title}</strong>
            <small>{brand.subtitle}</small>
          </span>
        </NavLink>
        <div className="topbar__controls">
          <LanguageSelect />
          <LevelSelect />
          <GoalSelect />
          <ProfileMenu />
        </div>
      </header>

      <div className="app-body">
        <nav className="sidebar" aria-label="Navegación principal">
          <ul>
            {items.map((item) => (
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
            MVP local · contenido piloto. El progreso se guarda en este dispositivo y se separa por
            perfil y por idioma.
          </p>
        </nav>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
