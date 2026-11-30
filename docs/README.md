# Documentation site

[Astro Starlight](https://starlight.astro.build) site, published to GitHub Pages.

Requirements: [Bun](https://bun.sh) and Node.js 22.12 or newer.

```bash
cd docs
bun install
bun run dev        # preview at http://localhost:4321/attack-agent/
bun run build      # build into docs/dist/; fails on broken links
bun run preview    # serve the built site, including search
```

- Pages live in `src/content/docs/`. `sidebar.order` in the front matter sets the menu order.
- Link between pages with relative `.md` paths (`../api/rest.md#get-health`), so links work both on
  GitHub and on the site. `remark-md-links.mjs` converts them during the build.
- Callouts use GitHub syntax (`> [!NOTE]`); diagrams use `mermaid` code blocks.
- Every page needs a `description` in its front matter; it appears in `llms.txt`.
- For AI agents the build also produces `llms.txt` (index), `llms-full.txt` (everything) and a raw
  `.md` copy of each page.
- Colours and layout are in `src/styles/custom.css`.
- Search works in the built site, not in `bun run dev`.
- `.github/workflows/docs.yml` builds and deploys on every push to `main` that touches `docs/`.
  One-time setup: repository **Settings → Pages → Source: GitHub Actions**.
