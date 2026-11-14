import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { LevelProvider } from "./context/LevelContext";
import { ProfileProvider } from "./context/ProfileContext";
import { ThemeProvider } from "./context/ThemeContext";
import "./styles/global.css";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <BrowserRouter>
      {/* The theme now belongs to the profile, so it has to sit inside the
          profile provider to read it. The picker still renders themed: with no
          profile the provider keeps the device cache. */}
      <ProfileProvider>
        <ThemeProvider>
          <LevelProvider>
            <App />
          </LevelProvider>
        </ThemeProvider>
      </ProfileProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
