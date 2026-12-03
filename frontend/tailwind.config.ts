import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef6ff",
          100: "#d9ebff",
          600: "#14539a",
          700: "#0f3f76",
          900: "#092547",
        },
        saffron: {
          500: "#c25900",
          600: "#9a4500",
        },
      },
    },
  },
  plugins: [],
};

export default config;
