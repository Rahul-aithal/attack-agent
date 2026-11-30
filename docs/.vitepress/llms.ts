// Machine-readable copies of the docs for AI agents (https://llmstxt.org):
//   llms.txt       index of every page with its description
//   llms-full.txt  every page in one file
//   <page>.md      the Markdown of each page, at the same path as its source file, so the relative
//                  links inside it keep working
// They are written into the build output and served by the dev server too.
import fs from "node:fs";
import path from "node:path";
import type { Plugin } from "vite";
import { loadPages, type Page, SECTIONS } from "./pages";

const raw = (page: Page) => `${page.body}\n`;

export function llmsTxt(siteUrl: string): string {
  const pages = loadPages();
  const out = [
    "# Attack Agent",
    "",
    "> Defensive, consent-based research prototype: a chat agent estimates Big Five traits, a digital",
    "> twin predicts the reaction to a harmless simulated request, and the two are compared.",
    "",
    `Everything in one file: ${siteUrl}llms-full.txt`,
  ];
  for (const [dir, label] of SECTIONS) {
    out.push("", `## ${label}`, "");
    for (const page of pages.filter((p) => p.section === dir)) {
      out.push(`- [${page.title}](${siteUrl}${page.file}): ${page.description}`);
    }
  }
  return `${out.join("\n")}\n`;
}

export const llmsFullTxt = () =>
  loadPages()
    .map((page) => `<!-- source: ${page.file} -->\n${raw(page)}`)
    .join("\n");

/** Writes the files into the finished build. */
export function writeLlmsFiles(outDir: string, siteUrl: string) {
  fs.writeFileSync(path.join(outDir, "llms.txt"), llmsTxt(siteUrl));
  fs.writeFileSync(path.join(outDir, "llms-full.txt"), llmsFullTxt());
  for (const page of loadPages()) {
    const target = path.join(outDir, page.file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, raw(page));
  }
}

/** Serves the same files from `vitepress dev`. */
export function llmsDevServer(base: string, siteUrl: string): Plugin {
  return {
    name: "attack-agent-docs:llms",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = (req.url ?? "").split("?")[0];
        if (!url.startsWith(base) || (req.url ?? "").includes("?")) return next();
        const file = decodeURIComponent(url.slice(base.length));
        // Page modules are also requested as "<page>.md"; only answer fetches and navigation.
        const dest = req.headers["sec-fetch-dest"];
        const send = (body: string) => {
          res.setHeader("Content-Type", "text/plain; charset=utf-8");
          res.end(body);
        };
        if (file === "llms.txt") return send(llmsTxt(siteUrl));
        if (file === "llms-full.txt") return send(llmsFullTxt());
        if (file.endsWith(".md") && (dest === "empty" || dest === "document")) {
          const page = loadPages().find((p) => p.file === file);
          if (page) return send(raw(page));
        }
        next();
      });
    },
  };
}
