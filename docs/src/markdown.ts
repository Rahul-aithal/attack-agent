// Shared helpers for the machine-readable versions of the docs (llms.txt and *.md pages).
import { getCollection, type CollectionEntry } from "astro:content";

export type Doc = CollectionEntry<"docs">;

/** Path of a page's Markdown source below the content folder, e.g. "api/index.md". */
export const mdPath = (doc: Doc) => doc.filePath!.replace(/^.*src\/content\/docs\//, "");

const SECTIONS = ["", "getting-started", "user-manual", "developer-manual", "api", "reference"];

/** All pages in the same order as the sidebar. */
export async function allDocs(): Promise<Doc[]> {
  const rank = (d: Doc) => {
    const path = mdPath(d);
    const section = SECTIONS.indexOf(path.includes("/") ? path.split("/")[0] : path.replace(/(index)?\.md$/, ""));
    return [section, path.endsWith("index.md") ? 0 : (d.data.sidebar.order ?? 99)];
  };
  return (await getCollection("docs")).sort((a, b) => {
    const [sa, oa] = rank(a);
    const [sb, ob] = rank(b);
    return sa - sb || oa - ob;
  });
}

export const toMarkdown = (doc: Doc) => `# ${doc.data.title}\n\n${(doc.body ?? "").trim()}\n`;

export const text = (body: string) =>
  new Response(body, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
