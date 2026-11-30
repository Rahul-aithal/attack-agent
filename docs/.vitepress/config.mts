import { slug } from "github-slugger";
import { type DefaultTheme, defineConfig } from "vitepress";
import { llmsDevServer, writeLlmsFiles } from "./llms";
import { brokenAnchors, loadPages, pageLink, SECTIONS } from "./pages";

const base = "/attack-agent/";
const siteUrl = `https://rahul-aithal.github.io${base}`;
const repo = "https://github.com/Rahul-aithal/attack-agent";

// Built from the pages' front matter (`order`, `sidebarLabel`), so a new page only needs a file.
function sidebar(): DefaultTheme.SidebarItem[] {
  const pages = loadPages();
  const item = (file: string, text: string) => ({ text, link: `/${pageLink(file)}` });
  return SECTIONS.flatMap(([dir, label]): DefaultTheme.SidebarItem[] => {
    const inSection = pages.filter((p) => p.section === dir && p.file !== "index.md");
    if (!dir) return inSection.map((p) => item(p.file, p.sidebarLabel));
    return [{ text: label, collapsed: false, items: inSection.map((p) => item(p.file, p.sidebarLabel)) }];
  });
}

export default defineConfig({
  title: "Attack Agent Docs",
  description: "Documentation for the Attack Agent research prototype",
  base,
  srcExclude: ["README.md"],
  cleanUrls: true,
  head: [["link", { rel: "icon", type: "image/svg+xml", href: `${base}favicon.svg` }]],

  markdown: {
    // GitHub's heading anchors, so "page.md#anchor" links work on GitHub and on the site
    anchor: { slugify: slug },
    config(md) {
      // ```mermaid blocks become a client-side diagram
      const fence = md.renderer.rules.fence!;
      md.renderer.rules.fence = (tokens, idx, options, env, self) => {
        const token = tokens[idx];
        if (token.info.trim() !== "mermaid") return fence(tokens, idx, options, env, self);
        return `<Mermaid code="${encodeURIComponent(token.content)}" />`;
      };
    },
  },

  // the Markdown source of each page, for the copy button and for AI agents
  transformHead({ pageData }) {
    if (pageData.isNotFound) return [];
    return [["link", { rel: "alternate", type: "text/markdown", href: `${base}${pageData.relativePath}` }]];
  },

  async buildEnd({ outDir }) {
    const problems = brokenAnchors(loadPages());
    if (problems.length) throw new Error(`Broken links to headings:\n  ${problems.join("\n  ")}`);
    writeLlmsFiles(outDir, siteUrl);
  },

  vite: { plugins: [llmsDevServer(base, siteUrl)] },

  themeConfig: {
    logo: "/favicon.svg",
    sidebar: sidebar(),
    outline: { level: [2, 3], label: "On this page" },
    search: { provider: "local" },
    socialLinks: [{ icon: "github", link: repo }],
    editLink: { pattern: `${repo}/edit/main/docs/:path`, text: "Edit this page" },
    docFooter: { prev: "Previous", next: "Next" },
  },
});
