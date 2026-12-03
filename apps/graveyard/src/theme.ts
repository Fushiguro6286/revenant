// Night-graveyard design tokens. Single source for colours, type and motion.
// Spectral green is reserved for passing proofs ONLY (UI-3.5): never use it for
// decoration, links or generic "success" states.
export const theme = {
  color: {
    night: { 950: "#07080b", 900: "#0c0e13", 800: "#12151c", 700: "#1b1f29", 600: "#2a2f3c" },
    candle: { 300: "#ffd98a", 400: "#f6bd5a", 500: "#e8a33d", 600: "#c4812a" },
    spectral: { 400: "#6dffb5", 500: "#38e08f" },
    bone: { 100: "#efe9dc", 300: "#b9b3a6", 500: "#8a8578" },
    blood: { 400: "#e8685f", 500: "#c9453d" },
  },
  font: {
    display: ["Georgia", "Cambria", "serif"],
    body: ["system-ui", "Segoe UI", "Roboto", "sans-serif"],
    mono: ["ui-monospace", "Cascadia Code", "Consolas", "monospace"],
  },
  motion: { fast: 0.15, base: 0.3, slow: 0.8 },
} as const;

export type Theme = typeof theme;