// Every page is also served as raw Markdown at the same path as its source file, so the relative
// links inside it keep working.
import type { APIRoute, GetStaticPaths } from "astro";
import { allDocs, mdPath, text, toMarkdown, type Doc } from "../markdown";

export const getStaticPaths: GetStaticPaths = async () =>
  (await allDocs()).map((doc) => ({
    params: { path: mdPath(doc).replace(/\.md$/, "") },
    props: { doc },
  }));

export const GET: APIRoute<{ doc: Doc }> = ({ props }) => text(toMarkdown(props.doc));
