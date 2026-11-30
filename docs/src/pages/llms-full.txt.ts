// The whole documentation as one Markdown file.
import type { APIRoute } from "astro";
import { allDocs, mdPath, text, toMarkdown } from "../markdown";

export const GET: APIRoute = async () =>
  text((await allDocs()).map((doc) => `<!-- source: ${mdPath(doc)} -->\n${toMarkdown(doc)}`).join("\n"));
