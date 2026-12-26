import frappeUIPreset, { content as frappeUIContent } from "frappe-ui/tailwind";

export default {
  presets: [frappeUIPreset],
  content: [
    "./index.html",
    "./src/**/*.{vue,js,ts,jsx,tsx}",
    ...frappeUIContent,
  ],
  theme: {
    extend: {
      colors: {
        mp: {
          surface: "#f5f5f2",
          card: "#ffffff",
          border: "#e5e6df",
          ink: "#1c1e1a",
          muted: "#6b6e65",
          accent: "#b5c935",
          accentSoft: "#f3f6df",
        },
      },
    },
  },
  plugins: [],
};
