import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { LevelProvider } from "./context/LevelContext";
import { ProfileProvider } from "./context/ProfileContext";
import "./styles/global.css";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <BrowserRouter>
      <ProfileProvider>
        <LevelProvider>
          <App />
        </LevelProvider>
      </ProfileProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
