import type { Config } from "tailwindcss";

/**
 * DocuMind design tokens.
 * background #F7F8F6, surface #FFFFFF, text #202923, secondary text #737C75,
 * primary green #286747, border #E5E9E5, error #C74747, warning #B7791F.
 * One typeface (Inter), tabular numbers, no gradients or glow, hairline shadows only.
 */
const ink = { 50: "#F1F3F0", 100: "#E5E9E5", 200: "#D3D9D4", 300: "#B4BCB6", 400: "#959E97", 500: "#737C75", 600: "#58615A", 700: "#3B443E", 800: "#2B342E", 900: "#202923", 950: "#151B17" };
const brand = { 50: "#EEF5F1", 100: "#D7E8DE", 200: "#B3D3C1", 300: "#82B598", 400: "#4F9470", 500: "#347A56", 600: "#286747", 700: "#1F5238", 800: "#183F2B", 900: "#112D1F" };
const warn = { 50: "#FBF6EC", 100: "#F4E5C6", 200: "#E9CD92", 500: "#C98A2A", 600: "#B7791F", 700: "#8F5E17", 800: "#6B4611" };
const danger = { 50: "#FBF0F0", 100: "#F3D6D6", 200: "#E8B0B0", 500: "#C74747", 600: "#C74747", 700: "#A23737", 800: "#7E2A2A" };

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    container: { center: true, padding: "1.5rem" },
    extend: {
      colors: {
        border: ink[100],
        input: ink[200],
        ring: brand[600],
        background: "#F7F8F6",
        foreground: ink[900],
        surface: "#FFFFFF",
        primary: { DEFAULT: brand[600], foreground: "#FFFFFF" },
        secondary: { DEFAULT: ink[50], foreground: ink[900] },
        accent: { DEFAULT: brand[50], foreground: brand[700] },
        muted: { DEFAULT: ink[50], foreground: ink[500] },
        destructive: { DEFAULT: danger[600], foreground: "#FFFFFF" },
        card: { DEFAULT: "#FFFFFF", foreground: ink[900] },
        ink,
        brand,
        warn,
        danger,
      },
      borderRadius: { lg: "8px", md: "6px", sm: "4px" },
      fontFamily: { sans: ["var(--font-inter)", "ui-sans-serif", "system-ui", "sans-serif"], mono: ["ui-monospace", "SFMono-Regular", "Consolas", "monospace"] },
      fontSize: { "2xs": ["11px", "16px"] },
      boxShadow: { card: "0 1px 2px rgba(32,41,35,0.04)", pop: "0 4px 16px rgba(32,41,35,0.08)" },
    },
  },
  plugins: [],
};
export default config;
