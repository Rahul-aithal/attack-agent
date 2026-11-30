# Documentation site

[VitePress](https://vitepress.dev) site, published to GitHub Pages at
<https://rahul-aithal.github.io/attack-agent/>.

Requirements: [Bun](https://bun.sh) (VitePress also needs Node.js 18 or newer on the path).

From the repository root:

```bash
bash run.sh docs           # live preview at http://localhost:4321/attack-agent/
bash run.sh docs build     # build into docs/.vitepress/dist/; fails on broken links
bash run.sh docs preview   # serve the built site
```

Or inside `docs/`: `bun install`, then `bun run dev`, `bun run build` or `bun run preview`.

## Writing pages

- Pages are the Markdown files in this folder, one subfolder per sidebar section (`user-manual/`,
  `developer-manual/`, `api/`, `reference/`). `README.md` is not part of the site.
- Every page needs `title` and `description` in its front matter, and starts with a `# Title`
  heading. The description appears in `llms.txt` and in search results.
- The sidebar is built from the files: `order` in the front matter sets the position within a
  section (each section's `index.md` comes first), `sidebarLabel` overrides the title shown there.
  A new section also needs an entry in `SECTIONS` in `.vitepress/pages.ts`.
- Link between pages with relative `.md` paths (`../api/rest.md#get-health`), so links work both on
  GitHub and on the site. Heading anchors follow GitHub's rules on both.
- Callouts use GitHub syntax (`> [!NOTE]`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION`); diagrams use
  `mermaid` code blocks.
- The build fails on a link to a missing page or to a missing heading.

## How it is put together

| File | Purpose |
|---|---|
| `.vitepress/config.mts` | site settings, sidebar, Mermaid blocks, anchor rules, build checks |
| `.vitepress/pages.ts` | reads the pages: sidebar order, heading anchors, broken-anchor check |
| `.vitepress/llms.ts` | `llms.txt`, `llms-full.txt` and the raw `.md` copy of every page |
| `.vitepress/theme/` | colours (`custom.css`), copy-page button, Mermaid renderer |
| `public/` | files copied as they are (favicon) |

For AI agents the site also serves `llms.txt` (an index), `llms-full.txt` (every page in one file)
and the Markdown source of each page at its `.md` path; the copy icon beside each title copies it.
Search is built in and works in `dev` too.

## Publishing

`.github/workflows/docs.yml` builds the site on every pull request that touches `docs/` and
deploys it on every push to `main` that does. One-time setup: repository **Settings → Pages →
Source: GitHub Actions**.
