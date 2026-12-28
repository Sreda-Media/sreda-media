import js from "@eslint/js";
import prettier from "eslint-config-prettier/flat";
import astro from "eslint-plugin-astro";
import { defineConfig, globalIgnores } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig(
  globalIgnores(["dist/", ".astro/", "node_modules/", ".tmp-directives-*/"]),
  {
    files: ["**/*.{js,mjs,ts,astro}"],
    extends: [js.configs.recommended],
  },
  {
    files: ["**/*.{ts,astro}"],
    extends: [tseslint.configs.recommended],
  },
  astro.configs.recommended,
  {
    files: ["*.mjs", "tests/**/*.{js,mjs}"],
    languageOptions: { globals: globals.nodeBuiltin },
  },
  prettier,
);
