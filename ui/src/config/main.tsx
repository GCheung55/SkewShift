import "../styles/globals.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Missing #root mount element.");
}

createRoot(rootElement).render(
  <StrictMode>
    <main className="mx-auto max-w-[680px] p-5">
      <h1 className="text-[18px] leading-[24px] font-semibold tracking-[-0.015em]">
        SkewShift Post-Processor
      </h1>
    </main>
  </StrictMode>,
);
