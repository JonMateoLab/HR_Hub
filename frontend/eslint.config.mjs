import { FlatCompat } from "@eslint/eslintrc";

const compat = new FlatCompat({ baseDirectory: import.meta.dirname });

export default [
  { ignores: [".next/**", "node_modules/**", "test-results/**", "next-env.d.ts"] },
  ...compat.extends("next/core-web-vitals", "next/typescript"),
  {
    rules: {
      // Rule from CLAUDE.md: never raw fetch, always apiFetch (src/lib/api.ts).
      "no-restricted-globals": ["error", { name: "fetch", message: "Usa apiFetch de @/lib/api." }],
    },
  },
  { files: ["src/lib/api.ts", "tests/**"], rules: { "no-restricted-globals": "off" } },
];
