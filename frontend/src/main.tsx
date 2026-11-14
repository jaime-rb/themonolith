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
      {/* Outermost: the theme is device-level and must apply to everything,
          including the profile picker, which renders before a profile exists. */}
      <ThemeProvider>
        <ProfileProvider>
          <LevelProvider>
            <App />
          </LevelProvider>
        </ProfileProvider>
      </ThemeProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
