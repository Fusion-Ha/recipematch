import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the page calls the API through the dev server, so the browser sees one origin.
const API = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/recommend": API,
      "/allergens": API,
    },
  },
});
