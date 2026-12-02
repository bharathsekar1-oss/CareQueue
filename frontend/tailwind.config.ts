import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        chalk: "var(--chalk)",
        "chalk-deep": "var(--chalk-deep)",
        surface: "var(--surface)",
        slate: {
          DEFAULT: "var(--slate)",
          soft: "var(--slate-soft)",
        },
        terracotta: {
          DEFAULT: "var(--terracotta)",
          hover: "var(--terracotta-hover)",
          tint: "var(--terracotta-tint)",
        },
        stone: "var(--stone)",
        success: "var(--success)",
        warning: "var(--warning)",
        priority: "var(--priority)",
        background: "var(--chalk)",
        foreground: "var(--slate)",
        card: "var(--surface)",
        primary: {
          DEFAULT: "var(--terracotta)",
          foreground: "var(--on-terracotta)",
        },
        muted: {
          DEFAULT: "var(--chalk-deep)",
          foreground: "var(--slate-soft)",
        },
        border: "color-mix(in srgb, var(--stone) 45%, transparent)",
        ring: "var(--terracotta)",
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "10px",
        sm: "8px",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', '"Noto Sans Tamil"', "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 2px 12px rgba(46, 52, 64, 0.06)",
      },
    },
  },
  plugins: [],
};

export default config;
