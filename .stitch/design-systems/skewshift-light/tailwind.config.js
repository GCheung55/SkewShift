tailwind.config = {
  theme: {
    extend: {
      colors: {
        background: "#ffffff",
        "on-background": "#0c0a09",
        surface: "#ffffff",
        "surface-bright": "#ffffff",
        "surface-dim": "#e7e5e4",
        "surface-container-lowest": "#ffffff",
        "surface-container-low": "#fafaf9",
        "surface-container": "#f5f5f4",
        "surface-container-high": "#f4f4f5",
        "surface-container-highest": "#e7e5e4",
        "surface-variant": "#f5f5f4",
        "on-surface": "#0c0a09",
        "on-surface-variant": "#57534e",
        "inverse-surface": "#0c0a09",
        "inverse-on-surface": "#fafaf9",
        outline: "#79716b",
        "outline-variant": "#e7e5e4",
        "surface-tint": "#00786f",
        primary: "#00786f",
        "on-primary": "#f0fdfa",
        "primary-container": "#009689",
        "on-primary-container": "#f0fdfa",
        "inverse-primary": "#00bba7",
        secondary: "#f4f4f5",
        "on-secondary": "#18181b",
        "secondary-container": "#f5f5f4",
        "on-secondary-container": "#1c1917",
        tertiary: "#e17100",
        "on-tertiary": "#ffffff",
        "tertiary-container": "#ffd230",
        "on-tertiary-container": "#1c1917",
        error: "#dc2626",
        "on-error": "#ffffff",
        "error-container": "#fde6e7",
        "on-error-container": "#dc2626",
        "badge-active-bg": "#f0fdf4",
        "badge-active-border": "#bbf7d0",
        "badge-active-text": "#166534",
        "warning-bg": "rgba(254, 154, 0, 0.12)",
        "warning-text": "#78350f"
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
