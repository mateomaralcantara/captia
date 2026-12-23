import js from "@eslint/js";
import { readFileSync } from "node:fs";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import globals from "globals";
import tseslint from "typescript-eslint";

const WEB = "apps/web/**/*.{ts,tsx,js,jsx,mjs}";
const WAB = "tools/captia-local-v2/wireless-audio-bridge/";
const studio = "tools/captia-local-v2/studio-";
// El servidor inserta los cuatro fragmentos en el mismo ámbito de supra3-engine.
const studioProcessor = {
  preprocess(layers) {
    const read = name => readFileSync(new URL(studio + name, import.meta.url), "utf8");
    const engine = Array.from(read("pro.html").matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g), m => m[1]).join("\n");
    const parts = [layers.replace("/*EXPORT_FILTERS*/false", "exportFilters"),
      read("music.js"), read("speed.js"), read("photos.js")];
    return [engine.replace("/*STUDIO_LAYERS*/", () => parts.join("\n"))];
  },
  postprocess(messages) { return messages.flat(); },
};
const scopeToWeb = (config) => ({
  ...config,
  files: config.files ? config.files.map((f) => `apps/web/${f.replace(/^\*\*\//, "**/")}`) : [WEB],
  settings: { ...config.settings, next: { rootDir: "apps/web" } },
});

export default [
  {
    ignores: [
      "**/node_modules/**",
      "**/dist/**",
      "**/dist-test/**",
      "**/.next/**",
      "apps/web/next-env.d.ts",
      "packages/api-client/openapi.json",
      `${WAB}jsQR.js`,
      studio + "{music,speed,photos}.js",
    ],
  },
  // API, paquetes, scripts y pruebas (Node).
  {
    files: ["**/*.{js,mjs}"],
    ignores: [WEB],
    ...js.configs.recommended,
    languageOptions: { globals: globals.node },
  },
  ...tseslint.configs.recommended.map((c) => ({ ...c, files: ["apps/api/**/*.ts", "packages/**/*.ts"] })),
  {
    files: ["apps/api/**/*.ts", "packages/**/*.ts"],
    rules: {
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
    },
  },
  {
    files: ["apps/api/test/**/*.ts"],
    rules: { "@typescript-eslint/no-explicit-any": "off" },
  },
  {
    files: [`${WAB}*.js`],
    languageOptions: {
      globals: globals.browser,
    },
  },
  {
    files: [`${WAB}rtc.js`, `${WAB}cinema-mixer.js`],
    languageOptions: { sourceType: "script" },
  },
  // Panel web (reglas de Next.js).
  ...nextVitals.map(scopeToWeb),
  ...nextTs.map(scopeToWeb),
  {
    files: [studio + "layers.js"],
    processor: studioProcessor,
    languageOptions: { sourceType: "script", globals: { ...globals.browser, exportFilters: "readonly" } },
    // El motor envuelve funciones del editor y sus manejadores HTML usan variables globales.
    rules: {
      "no-func-assign": "warn",
      "no-empty": ["error", { allowEmptyCatch: true }],
      "no-unused-vars": "warn",
      "no-irregular-whitespace": "warn",
    },
  },
];
