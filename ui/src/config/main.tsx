import "@/styles/globals.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ConfigApp, parseInitialSnapshot } from "@/config/ConfigApp";

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Missing #root mount element.");
}

const rawSnapshot =
  document.getElementById("skewshift-initial-config")?.textContent ?? null;
const initialSnapshot = parseInitialSnapshot(rawSnapshot);

createRoot(rootElement).render(
  <StrictMode>
    <ConfigApp initialSnapshot={initialSnapshot} />
  </StrictMode>,
);
