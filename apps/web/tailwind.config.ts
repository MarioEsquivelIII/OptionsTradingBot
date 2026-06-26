import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Warm graphite neutrals + a signature emerald (markets / "up").
        bg: "#0a0b0e",
        panel: "#13151b",
        panel2: "#1b1e26",
        border: "#272b35",
        muted: "#888f9e",
        accent: "#1fc98a",
        win: "#28d49b",
        loss: "#f05d6c",
        breakeven: "#eeb53f",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "var(--font-sans)", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: { xl: "0.875rem", "2xl": "1.125rem" },
      boxShadow: {
        card: "inset 0 1px 0 0 rgba(255,255,255,0.03), 0 10px 30px -16px rgba(0,0,0,0.7)",
        glow: "0 6px 22px -8px rgba(31,201,138,0.55)",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: { "fade-in": "fade-in 0.45s cubic-bezier(0.16,1,0.3,1) both" },
    },
  },
  plugins: [],
};
export default config;
