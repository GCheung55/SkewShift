tailwind.config = {
  theme: {
    extend: {
      colors: {
        background: "#0c0a09",
        "on-background": "#fafaf9",
        surface: "#1c1917",
        "surface-bright": "#292524",
        "surface-dim": "#0c0a09",
        "surface-container-lowest": "#0c0a09",
        "surface-container-low": "#1c1917",
        "surface-container": "#292524",
        "surface-container-high": "#27272a",
        "surface-container-highest": "#292524",
        "surface-variant": "#292524",
        "on-surface": "#fafaf9",
        "on-surface-variant": "#a8a29e",
        "inverse-surface": "#ffffff",
        "inverse-on-surface": "#0c0a09",
        outline: "#79716b",
        "outline-variant": "rgba(255,255,255,0.12)",
        "surface-tint": "#00bba7",
        primary: "#005f5a",
        "on-primary": "#f0fdfa",
        "primary-container": "#00bba7",
        "on-primary-container": "#022f2e",
        "inverse-primary": "#00786f",
        secondary: "#27272a",
        "on-secondary": "#fafafa",
        "secondary-container": "#292524",
        "on-secondary-container": "#fafaf9",
        tertiary: "#e17100",
        "on-tertiary": "#ffffff",
        "tertiary-container": "#ffd230",
        "on-tertiary-container": "#1c1917",
        error: "#ff6467",
        "on-error": "#0c0a09",
        "error-container": "#3a1a1b",
        "on-error-container": "#ff6467",
        "badge-active-bg": "#166534",
        "badge-active-border": "#15803d",
        "badge-active-text": "#f0fdf4",
        "selected-card-bg": "rgba(0, 187, 167, 0.08)",
        "warning-bg": "rgba(254, 154, 0, 0.12)",
        "warning-text": "#fde68a",
        "warning-heading": "#ffd230"
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"]
      },
      fontSize: {
        "page-title": ["18px", { lineHeight: "24px", letterSpacing: "-0.015em", fontWeight: "600" }],
        "section-heading": ["14px", { lineHeight: "20px", letterSpacing: "-0.005em", fontWeight: "600" }],
        "group-label": ["11px", { lineHeight: "16px", letterSpacing: "0.06em", fontWeight: "600" }],
        "field-label": ["13px", { lineHeight: "18px", letterSpacing: "0", fontWeight: "600" }],
        "body-description": ["12px", { lineHeight: "18px", letterSpacing: "0", fontWeight: "400" }],
        "mono-value": ["13px", { lineHeight: "18px", fontWeight: "500" }]
      },
      borderRadius: { card: "0.45rem", control: "0.325rem" }
    }
  }
};
