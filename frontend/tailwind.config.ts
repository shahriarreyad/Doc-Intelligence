import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    container: { center: true, padding: "1.5rem" },
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: { DEFAULT: "hsl(var(--primary))", foreground: "hsl(var(--primary-foreground))" },
        secondary: { DEFAULT: "hsl(var(--secondary))", foreground: "hsl(var(--secondary-foreground))" },
        muted: { DEFAULT: "hsl(var(--muted))", foreground: "hsl(var(--muted-foreground))" },
        accent: { DEFAULT: "hsl(var(--accent))", foreground: "hsl(var(--accent-foreground))" },
        destructive: { DEFAULT: "hsl(var(--destructive))", foreground: "hsl(var(--destructive-foreground))" },
        card: { DEFAULT: "hsl(var(--card))", foreground: "hsl(var(--card-foreground))" },
        navy: { 50: "#eef2f8", 100: "#d5deec", 600: "#1c3560", 700: "#152a4d", 800: "#0f2140", 900: "#0b1830", 950: "#071022" },
        forest: { 50: "#ecf6f1", 100: "#cfe9dc", 500: "#2f8a63", 600: "#1f6f50", 700: "#195a41" },
        teal: { 50: "#edfbf8", 100: "#d0f4ec", 400: "#2dd4bf", 500: "#14b8a6", 600: "#0d9488", 700: "#0f766e" },
        amber: { 50: "#fff8eb", 100: "#feecc7", 500: "#d98a06", 600: "#b45309" },
        danger: { 50: "#fdf0ef", 100: "#fbdcd9", 500: "#d64545", 600: "#b42318" },
      },
      borderRadius: { lg: "var(--radius)", md: "calc(var(--radius) - 2px)", sm: "calc(var(--radius) - 4px)" },
      fontFamily: { sans: ["var(--font-sans)", "ui-sans-serif", "system-ui"], mono: ["var(--font-mono)", "ui-monospace", "monospace"] },
      boxShadow: { card: "0 1px 2px rgba(11,24,48,0.04), 0 1px 3px rgba(11,24,48,0.06)" },
    },
  },
  plugins: [],
};
export default config;
