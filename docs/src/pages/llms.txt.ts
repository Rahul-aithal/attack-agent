// Index for AI agents, following https://llmstxt.org
import type { APIRoute } from "astro";
import { allDocs, mdPath, text } from "../markdown";

const GROUPS: [string, string][] = [
  ["", "Start here"],
  ["user-manual", "User manual"],
  ["developer-manual", "Developer manual"],
  ["api", "API reference"],
  ["reference", "Reference"],
];

export const GET: APIRoute = async ({ site }) => {
  const base = new URL(`${import.meta.env.BASE_URL.replace(/\/$/, "")}/`, site);
  const docs = await allDocs();
  const out = [
    "# Attack Agent",
    "",
    "> Defensive, consent-based research prototype: a chat agent estimates Big Five traits, a digital",
    "> twin predicts the reaction to a harmless simulated request, and the two are compared.",
    "",
    `Everything in one file: ${new URL("llms-full.txt", base)}`,
  ];
  for (const [dir, label] of GROUPS) {
    out.push("", `## ${label}`, "");
    for (const doc of docs) {
      const path = mdPath(doc);
      if ((path.includes("/") ? path.split("/")[0] : "") !== dir) continue;
      const note = doc.data.description ? `: ${doc.data.description}` : "";
      out.push(`- [${doc.data.title}](${new URL(path, base)})${note}`);
    }
  }
  return text(out.join("\n") + "\n");
};
