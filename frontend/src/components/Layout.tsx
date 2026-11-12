import { NavLink, Outlet } from "react-router-dom";
import { GoalSelect } from "./GoalSelect";
import { LevelSelect } from "./LevelSelect";
import { ProfileMenu } from "./ProfileMenu";

const navigation = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/session", label: "Adaptive session" },
  { to: "/practice", label: "Practice" },
  { to: "/grammar-vocabulary", label: "Grammar & Vocabulary" },
  { to: "/writing", label: "Writing", soon: "Phase 3" },
  { to: "/listening", label: "Listening", soon: "Phase 4" },
  { to: "/speaking", label: "Speaking", soon: "Phase 4" },
  { to: "/mock-exams", label: "Mock Exams", soon: "Phase 5" },
  { to: "/errors", label: "Error Bank" },
  { to: "/progress", label: "Progress" },
  { to: "/statistics", label: "Statistics" },
  { to: "/settings", label: "Settings" },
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
            <small>Adaptive exam practice</small>
          </span>
        </NavLink>
        <div className="topbar__controls">
          <LevelSelect />
          <GoalSelect />
          <ProfileMenu />
        </div>
      </header>

      <div className="app-body">
        <nav className="sidebar" aria-label="Main navigation">
          <ul>
            {navigation.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-link ${isActive ? "is-active" : ""}`}
                >
                  <span>{item.label}</span>
                  {item.soon && <span className="nav-link__tag">{item.soon}</span>}
                </NavLink>
              </li>
            ))}
          </ul>
          <p className="sidebar__note">
            Local MVP · B1 and C1 pilot content. Progress is stored on this device and separated by
            profile.
          </p>
        </nav>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
