import { useEffect, useState } from "react";
import { fetchReport, saveBlob } from "../api";

type Kind = "view" | "md" | "pdf";

/**
 * Report actions for one session (or the whole study when sessionId is null):
 * view the Markdown in a panel on this page, download it as .md, or download a PDF.
 * Everything is fetched with the token in a header, so a failure shows a message here
 * instead of replacing the dashboard with an error page. Viewing does not open a new tab,
 * so pop-up blockers and in-app browsers cannot stop it.
 */
export function ReportButtons({ token, sessionId, label }: { token: string; sessionId: string | null; label: string }) {
  const [busy, setBusy] = useState<Kind | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const name = sessionId ? `report_${sessionId}` : "study_report";

  async function run(kind: Kind) {
    if (busy) return;
    setError(null);
    setSaved(null);
    setBusy(kind);
    try {
      const blob = await fetchReport(token, sessionId, kind === "pdf" ? "pdf" : "md");
      if (kind === "view") {
        setText(await blob.text());
      } else {
        saveBlob(blob, `${name}.${kind}`);
        setSaved(`${name}.${kind}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const cls = "underline text-slate-300 hover:text-white disabled:opacity-50 disabled:no-underline";
  return (
    <span className="text-xs text-slate-400 whitespace-nowrap">
      {label}:{" "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("view")}>
        {busy === "view" ? "loading…" : "view"}
      </button>
      {" · "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("md")} title="download as Markdown">.md</button>
      {" · "}
      <button type="button" className={cls} disabled={!!busy} onClick={() => run("pdf")} title="converted to PDF on the server">
        {busy === "pdf" ? "making PDF…" : "PDF"}
      </button>
      {error && <span className="ml-2 text-rose-400 whitespace-normal">report failed: {error}</span>}
      {saved && !error && <span className="ml-2 text-emerald-400 whitespace-normal">saved {saved} to your downloads</span>}
      {text !== null && (
        <ReportViewer title={name} text={text} onClose={() => setText(null)}
          onDownload={(k) => run(k)} busy={busy} />
      )}
    </span>
  );
}

/** Full-screen panel showing the Markdown report; Esc or a click outside closes it. */
function ReportViewer({ title, text, onClose, onDownload, busy }: {
  title: string; text: string; onClose: () => void; onDownload: (k: "md" | "pdf") => void; busy: Kind | null;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const btn = "rounded-md border border-line px-2.5 py-1 text-slate-200 hover:bg-white/5 disabled:opacity-50";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3 sm:p-6 whitespace-normal"
      onClick={onClose} role="dialog" aria-modal="true" aria-label={title}>
      <div className="flex max-h-full w-full max-w-4xl flex-col rounded-xl border border-line bg-panel text-left"
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-line px-4 py-2.5 text-sm">
          <span className="font-mono text-slate-200 truncate">{title}.md</span>
          <span className="ml-auto flex gap-2">
            <button type="button" className={btn} disabled={!!busy} onClick={() => onDownload("md")}>.md</button>
            <button type="button" className={btn} disabled={!!busy} onClick={() => onDownload("pdf")}>
              {busy === "pdf" ? "making PDF…" : "PDF"}
            </button>
            <button type="button" className={btn} onClick={onClose} aria-label="close">✕</button>
          </span>
        </div>
        <pre className="overflow-auto px-5 py-4 text-[13px] leading-relaxed text-slate-200 whitespace-pre-wrap break-words font-mono">
          {text}
        </pre>
      </div>
    </div>
  );
}
