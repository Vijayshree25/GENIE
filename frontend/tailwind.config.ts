import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        forest: {
          50: "#F1F6F3",
          100: "#DCE8DC",
          200: "#C2D6C9",
          300: "#9DBBA9",
          400: "#6F9A85",
          500: "#3F7660",
          600: "#275646",
          700: "#173D32",
          800: "#123227",
          900: "#0D251D",
        },
        // Legacy keys remapped to the new forest palette so existing screens stay on-brand.
        brand: {
          50: "#F1F6F3",
          100: "#DCE8DC",
          200: "#C2D6C9",
          300: "#9DBBA9",
          400: "#6F9A85",
          500: "#173D32",
          600: "#173D32",
          700: "#123227",
        },
        coral: {
          50: "#F1F6F3",
          100: "#DCE8DC",
          200: "#C2D6C9",
          300: "#C2D6C9",
          400: "#6F9A85",
          500: "#3F7660",
          600: "#173D32",
          700: "#123227",
        },
        gold: {
          50: "#FBF7EE",
          100: "#F5EEDD",
          200: "#E9D9B9",
          300: "#D9C08F",
          400: "#C6A66B",
          500: "#B4915A",
          600: "#977744",
        },
        ivory: "#FAF8F2",
        sage: "#DCE8DC",
        charcoal: "#242A26",
        ink: "#242A26",
        cream: "#FAF8F2",
      },
      fontFamily: {
        sans: [
          "Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI",
          "Roboto", "Helvetica Neue", "Arial", "sans-serif",
        ],
        display: ["ui-serif", "Georgia", "Cambria", "Times New Roman", "serif"],
      },
      boxShadow: {
        soft: "0 10px 30px -14px rgba(23, 61, 50, 0.35)",
        card: "0 1px 2px rgba(36, 42, 38, 0.04), 0 24px 60px -32px rgba(23, 61, 50, 0.28)",
        lift: "0 18px 45px -22px rgba(23, 61, 50, 0.45)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(6px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "pulse-dot": {
          "0%, 80%, 100%": { opacity: "0.25" },
          "40%": { opacity: "1" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.25s ease-out both",
        "pulse-dot": "pulse-dot 1.2s infinite ease-in-out",
      },
    },
  },
  plugins: [],
};

export default config;
