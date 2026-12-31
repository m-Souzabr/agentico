import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `changeOrigin: false` mantém o endereço que o navegador usou; sem isso o Django recusa o envio por CSRF.
const django = { target: process.env.AGENTICO_API_URL ?? "http://localhost:8000", changeOrigin: false };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 3000,
    strictPort: true,
    // Mesmo endereço para a interface, a API e o painel, como em produção: o cookie e o CSRF funcionam igual.
    proxy: { "/api": django, "/admin": django, "/static": django },
  },
  test: { environment: "jsdom", setupFiles: "./src/testes.ts" },
});
