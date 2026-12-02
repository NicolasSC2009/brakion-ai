import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Em desenvolvimento (npm run dev), o Vite repassa /api e /ws para o servidor do
// cérebro (python -m jarvis --servidor). SPIKE_PORTA e SPIKE_TOKEN vêm da linha que
// o servidor imprime ao subir. No app empacotado o próprio servidor serve a interface.
const porta = process.env.SPIKE_PORTA ?? "8765";
const token = process.env.SPIKE_TOKEN ?? "";

export default defineConfig({
  plugins: [react()],
  base: "/",
  define: {
    // Só em desenvolvimento: o app de verdade recebe o token do Electron (preload).
    __SPIKE_TOKEN_DEV__: JSON.stringify(process.env.NODE_ENV === "production" ? "" : token),
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${porta}`,
        headers: { Authorization: `Bearer ${token}`, Host: "127.0.0.1" },
      },
      "/ws": { target: `ws://127.0.0.1:${porta}`, ws: true, headers: { Host: "127.0.0.1" } },
    },
  },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 1500 },
  test: { environment: "node" },
});
