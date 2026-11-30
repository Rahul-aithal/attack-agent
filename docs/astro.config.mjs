import { fileURLToPath } from "node:url";
import { unified } from "@astrojs/markdown-remark";
import starlight from "@astrojs/starlight";
import { defineConfig } from "astro/config";
import mermaid from "astro-mermaid";
import starlightGitHubAlerts from "starlight-github-alerts";
import starlightLinksValidator from "starlight-links-validator";
import { remarkMdLinks } from "./remark-md-links.mjs";

const base = "/attack-agent";
const contentDir = fileURLToPath(new URL("./src/content/docs", import.meta.url));
const group = (label, directory) => ({ label, items: [{ autogenerate: { directory } }] });

export default defineConfig({
  site: "https://rahul-aithal.github.io",
  base,
  devToolbar: { enabled: false },
  markdown: {
    processor: unified({ remarkPlugins: [[remarkMdLinks, { contentDir, base }]] }),
  },
  integrations: [
    // must come before starlight
    mermaid({ autoTheme: true, mermaidConfig: { themeVariables: { fontSize: "17px" } } }),
    starlight({
      title: "Attack Agent Docs",
      customCss: ["./src/styles/custom.css"],
      components: {
        Head: "./src/components/Head.astro",
        PageTitle: "./src/components/PageTitle.astro",
      },
      social: [{ icon: "github", label: "GitHub", href: "https://github.com/Rahul-aithal/attack-agent" }],
      editLink: { baseUrl: "https://github.com/Rahul-aithal/attack-agent/edit/main/docs/" },
      // the validator fails the build on any broken internal link or anchor
      plugins: [starlightGitHubAlerts(), starlightLinksValidator()],
      sidebar: [
        "getting-started",
        group("User manual", "user-manual"),
        group("Developer manual", "developer-manual"),
        group("API reference", "api"),
        group("Reference", "reference"),
      ],
    }),
  ],
});
