import type { Config } from "tailwindcss";
import { theme } from "./src/theme";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        night: theme.color.night,
        candle: theme.color.candle,
        spectral: theme.color.spectral,
        bone: theme.color.bone,
        blood: theme.color.blood,
      },
      fontFamily: { display: theme.font.display, sans: theme.font.body, mono: theme.font.mono },
    },
  },
  plugins: [],
} satisfies Config;