import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";
import { unified } from "@astrojs/markdown-remark";
import directives from "@sreda/remark-directives";

export default defineConfig({
  markdown: { processor: unified({ remarkPlugins: [directives] }) },
  vite: { plugins: [tailwindcss()] },
});
