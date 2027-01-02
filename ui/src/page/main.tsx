import "@/styles/globals.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { disableOrcaPluginDefaults } from "@/lib/orcaHostStyles";
import { PageApp } from "@/page/PageApp";

disableOrcaPluginDefaults();

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Missing #root mount element.");
}

createRoot(rootElement).render(
  <StrictMode>
    <PageApp />
  </StrictMode>,
);
