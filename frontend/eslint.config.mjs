import next from "eslint-config-next";

const config = [
  ...next,
  { ignores: [".next/**", "e2e/**", "playwright-report/**", "next-env.d.ts"] },
  {
    rules: {
      // Effects here load server data and set state from async callbacks (the documented data-fetching pattern);
      // kept visible as a warning rather than failing the build.
      "react-hooks/set-state-in-effect": "warn",
    },
  },
];

export default config;
