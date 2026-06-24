import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}"
  ],
  theme: {
    extend: {
      colors: {
        surface: "#0f172a",
        panel: "#111827",
        line: "rgba(148, 163, 184, 0.22)"
      },
      boxShadow: {
        console: "0 18px 50px rgba(2, 6, 23, 0.28)"
      }
    }
  },
  plugins: []
};

export default config;
