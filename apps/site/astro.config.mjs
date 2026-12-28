import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";
import { unified } from "@astrojs/markdown-remark";
import directives from "@sreda/remark-directives";
import { isIP } from "node:net";

const site = new URL(process.env.SITE_URL ?? "https://sreda.sielom.ru");
const hostname = site.hostname.replace(/\.$/, "");
if (
  site.protocol !== "https:" ||
  site.pathname !== "/" ||
  site.search ||
  site.hash ||
  site.username ||
  site.password ||
  !hostname.includes(".") ||
  hostname.endsWith(".localhost") ||
  isIP(hostname)
) {
  throw new Error("SITE_URL должен быть публичным HTTPS origin без пути");
}

export default defineConfig({
  site: site.origin,
  markdown: { processor: unified({ remarkPlugins: [directives] }) },
  vite: { plugins: [tailwindcss()] },
});
