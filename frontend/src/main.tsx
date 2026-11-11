import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { LevelProvider } from "./context/LevelContext";
import "./styles/global.css";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <BrowserRouter>
      <LevelProvider>
        <App />
      </LevelProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
