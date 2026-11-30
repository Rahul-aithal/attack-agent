import { useState } from "react";
import { fetchReport, saveBlob } from "../api";

/**
 * Report actions for one session (or the whole study when sessionId is null):
 * view the Markdown in a new tab, download it as .md, or download a PDF.
 * Everything is fetched with the token in a header, so a failure shows a message here
 * instead of replacing the dashboard with an error page.
 */
export function ReportButtons({ token, sessionId, label }: { token: string; sessionId: string | null; label: string }) {
  const [busy, setBusy] = useState<"view" | "md" | "pdf" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const name = sessionId ? `report_${sessionId}` : "study_report";

  async function run(kind: "view" | "md" | "pdf") {
    if (busy) return;
    setError(null);
    setBusy(kind);
    // open the tab inside the click, before awaiting, so pop-up blockers allow it
    const tab = kind === "view" ? window.open("", "_blank") : null;
    try {
      const blob = await fetchReport(token, sessionId, kind === "pdf" ? "pdf" : "md");
      if (kind === "view") {
        if (!tab) throw new Error("the browser blocked the new tab; allow pop-ups for this page");
        const pre = tab.document.createElement("pre");
        pre.style.cssText = "white-space:pre-wrap;word-wrap:break-word;font:14px/1.5 ui-monospace,monospace;margin:24px";
        pre.textContent = await blob.text();
        tab.document.title = name;
        tab.document.body.replaceChildren(pre);
      } else {
        saveBlob(blob, `${name}.${kind}`);
      }
    } catch (e) {
      tab?.close();
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const cls = "underline text-slate-300 hover:text-white disabled:opacity-50 disabled:no-underline";
  return (
    <span className="text-xs text-slate-400 whitespace-nowrap">
      {label}:{" "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("view")}>view</button>
      {" · "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("md")} title="download as Markdown">.md</button>
      {" · "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("pdf")} title="converted to PDF on the server">
        {busy === "pdf" ? "making PDF…" : "PDF"}
      </button>
      {error && <span className="ml-2 text-rose-400 whitespace-normal">report failed: {error}</span>}
    </span>
  );
}
