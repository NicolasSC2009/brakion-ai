import "@fontsource-variable/inter";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles/base.css";

const raiz = document.getElementById("root");
if (!raiz) throw new Error("elemento #root não encontrado");

createRoot(raiz).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
