import { defineConfig } from "@playwright/test";

export default defineConfig({
  use: {
    channel: process.env.SUMRIVET_BROWSER === "chrome" ? "chrome" : "msedge",
  },
});
