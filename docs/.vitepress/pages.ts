// Reads the Markdown pages from disk. Used for the sidebar, llms.txt, the raw .md copies of each
// page and the anchor check, so all of them agree on the page list and order.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import GithubSlugger from "github-slugger";
import matter from "gray-matter";

export const DOCS_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/** Sections in sidebar order; "" is the top level. */
export const SECTIONS: [dir: string, label: string][] = [
  ["", "Start here"],
  ["user-manual", "User manual"],
  ["developer-manual", "Developer manual"],
  ["api", "API reference"],
  ["reference", "Reference"],
];

export interface Page {
  /** Path below docs/, e.g. "api/rest.md". */
  file: string;
  section: string;
  title: string;
  description: string;
  sidebarLabel: string;
  order: number;
  /** Markdown without front matter. */
  body: string;
}

const EXCLUDE = new Set(["README.md"]);

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    if (entry.name.startsWith(".") || entry.name === "node_modules" || entry.name === "public") return [];
    const full = path.join(dir, entry.name);
    return entry.isDirectory() ? walk(full) : entry.name.endsWith(".md") ? [full] : [];
  });
}

/** Every page, in sidebar order. */
export function loadPages(): Page[] {
  const pages = walk(DOCS_DIR)
    .map((full) => path.relative(DOCS_DIR, full).split(path.sep).join("/"))
    .filter((file) => !EXCLUDE.has(file))
    .map((file): Page => {
      const { data, content } = matter(fs.readFileSync(path.join(DOCS_DIR, file), "utf8"));
      if (!data.title || !data.description) throw new Error(`${file}: front matter needs title and description`);
      return {
        file,
        section: file.includes("/") ? file.split("/")[0] : "",
        title: data.title,
        description: data.description,
        sidebarLabel: data.sidebarLabel ?? data.title,
        // the home page first, then each section's index, then by `order`
        order: file === "index.md" ? -1 : file.endsWith("/index.md") ? 0 : (data.order ?? 99),
        body: content.trim(),
      };
    });
  const rank = (p: Page) => SECTIONS.findIndex(([dir]) => dir === p.section);
  return pages.sort((a, b) => rank(a) - rank(b) || a.order - b.order || a.file.localeCompare(b.file));
}

/** Site URL of a page relative to the base: "api/rest.md" -> "api/rest", "api/index.md" -> "api/". */
export const pageLink = (file: string) => file.replace(/(^|\/)index\.md$/, "$1").replace(/\.md$/, "");

/** Heading anchors of a page, using GitHub's rules so links work on GitHub and on the site. */
export function anchors(body: string): Set<string> {
  const slugger = new GithubSlugger();
  const found = new Set<string>();
  let fence = false;
  for (const line of body.split("\n")) {
    if (/^\s*(```|~~~)/.test(line)) fence = !fence;
    const m = !fence && line.match(/^#{1,6}\s+(.*?)\s*#*$/);
    if (m) found.add(slugger.slug(m[1].replace(/`/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")));
  }
  return found;
}

/** Links to "#anchor" or "page.md#anchor" whose anchor does not exist. */
export function brokenAnchors(pages: Page[]): string[] {
  const byFile = new Map(pages.map((p) => [p.file, anchors(p.body)]));
  const problems: string[] = [];
  for (const page of pages) {
    for (const [, target, hash] of page.body.matchAll(/\]\(([^)\s#]*\.md)?#([^)\s]+)\)/g)) {
      const file = target ? path.posix.normalize(path.posix.join(path.posix.dirname(page.file), target)) : page.file;
      const known = byFile.get(file);
      if (!known) problems.push(`${page.file}: link to missing page ${target}`);
      else if (!known.has(decodeURIComponent(hash))) problems.push(`${page.file}: no heading #${hash} in ${file}`);
    }
  }
  return problems;
}
