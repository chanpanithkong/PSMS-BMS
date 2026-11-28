import next from "eslint-config-next";
export default [...next, { ignores: [".next/**", "e2e/**", "playwright-report/**"] }];
