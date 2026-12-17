# Shape Packing Archival Monograph Redesign Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement Phase 1 task-by-task. **Phase 2 is planned for future execution — do NOT execute Phase 2 in this run.** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the generic dark-slate/card-soup aesthetic with an archival mathematical monograph design system (Option A: warm drafting paper `#f7f6f2`, deep ink `#111315`, `Newsreader` + `IBM Plex Sans/Mono`, crisp `1px` hairline grids, and high-contrast vector geometry), executing **Phase 1 (Global Shell + Homepage)** now and documenting **Phase 2 (Remaining Pages)** for later.

**Architecture:** Keep Astro 5, Tailwind CSS, `site_data.json`, client API hydration (`api.ts`), WASM worker, and the strict `<meta http-equiv="Content-Security-Policy">` in `BaseLayout.astro` intact with zero new npm dependencies. Update `tailwind.config.mjs` semantic tokens (`canvas`, `surface`, `ink`, `blueprint`, `cadmium`, `verify`, `hairline`) and `BaseLayout.astro` typography so Phase 1 components and pages adopt the new system cleanly while Phase 2 pages remain functional until their dedicated pass.

**Tech Stack:** Astro 5, Tailwind CSS 3, TypeScript, Node `node:test` (`npm --prefix site test`).

## Global Constraints

- Zero emojis (`[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]`) and zero em dashes (`—` / `&mdash;`) across all `.astro`/`.ts` files (enforced by `site/tests/global_quality_audit.test.mjs`).
- Zero `shadow-xl`, `shadow-2xl`, `text-transparent bg-clip-text`, or `rounded-2xl` (enforced by `site/tests/global_quality_audit.test.mjs`).
- Preserve all accessibility hooks (`#main-content` skip link, `aria-current`, `aria-live="polite"`, `mobile-nav-toggle`, `hero-plate-panel` tabpanel, `44px` coarse tap targets) and CSP rules (`script-src 'self' 'wasm-unsafe-eval'`).
- Minimal diff (`ponytail` full mode): no new npm packages, no unnecessary abstractions, delete redundant chrome.

---

## Phase 1: Design System, Visualization Plate & Homepage (Execute Now)

### Task 1: Design System Tokens & Global Shell

**Files:**
- Modify: `site/tailwind.config.mjs`
- Modify: `site/src/layouts/BaseLayout.astro`
- Modify: `site/tests/design_system.test.mjs`

- [ ] **Step 1: Update `site/tests/design_system.test.mjs` to assert the new archival light tokens and `Newsreader` + `IBM Plex Sans/Mono` typography**
  - Assert `canvas: '#f7f6f2'`, `surface.DEFAULT: '#ffffff'`, `surface.elevated: '#efede7'`, `surface.hover: '#e6e3db'`, `ink.DEFAULT: '#111315'`, `blueprint.DEFAULT: '#1d4ed8'`, `cadmium.DEFAULT: '#b45309'`, `verify.DEFAULT: '#047857'`, `hairline: 'rgba(17, 19, 21, 0.12)'`.
  - Assert `fontFamily.display[0]` includes `Newsreader`, `fontFamily.sans[0]` includes `IBM Plex Sans`, `fontFamily.mono[0]` includes `IBM Plex Mono`.
  - Assert `BaseLayout.astro` loads `Newsreader`, `IBM+Plex+Sans`, `IBM+Plex+Mono`, does not use `class="dark"` on `<html>`, and omits the `v2.4` header pill while preserving skip link, `mobile-nav`, `aria-current`, `favicon.svg`, and `--blueprint-light` (or `--accent` focus token).

- [ ] **Step 2: Run `npm --prefix site test` to verify `design_system.test.mjs` fails against old tokens**
  - Expected: FAIL on color/font assertions.

- [ ] **Step 3: Update `site/tailwind.config.mjs` with the archival palette & typography**
  - Replace dark-slate hexes with `#f7f6f2`, `#ffffff`, `#efede7`, `#e6e3db`, `ink` scale (`#111315`, `#4b525c`, `#6b7280`), `blueprint` (`#1d4ed8`, light `#2563eb`, dark `#1e40af`), `cadmium` (`#b45309`, light `#d97706`, dark `#92400e`), `verify` (`#047857`, light `#059669`), `hairline: 'rgba(17, 19, 21, 0.12)'`.
  - Update `fontFamily`: `display: ['"Newsreader"', 'Georgia', 'serif']`, `sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif']`, `mono: ['"IBM Plex Mono"', 'monospace']`.

- [ ] **Step 4: Update `site/src/layouts/BaseLayout.astro`**
  - Remove `class="dark"` from `<html>`; set `bg-canvas text-ink`.
  - Update Google Fonts link to `Newsreader:opsz,wght@6..72,500;6..72,600` + `IBM+Plex+Sans:wght@400;500;600;700` + `IBM+Plex+Mono:wght@400;500;600;700`.
  - Simplify header: geometric hex mark + `SHAPE PACKING` wordmark (remove `v2.4` pill and boxed subtitle clutter), crisp 1px `border-hairline` bottom rule, light-ground nav links (`text-ink/70 hover:text-ink`, active `text-ink border-ink/30 bg-surface`), solid `Submit` button (`bg-blueprint hover:bg-blueprint-dark text-white`), and clean light-ground mobile drawer + footer.

- [ ] **Step 5: Run `node --test site/tests/design_system.test.mjs site/tests/global_quality_audit.test.mjs`**
  - Expected: PASS.

---

### Task 2: Archival Geometry Rendering (`render_packing.ts` & `PackingVisual.astro`)

**Files:**
- Modify: `site/src/lib/visualization/render_packing.ts:49-57`
- Modify: `site/src/components/PackingVisual.astro`
- Modify: `site/tests/packing_visual.test.mjs`

- [ ] **Step 1: Update `site/tests/packing_visual.test.mjs`**
  - Update `BLUEPRINT_PALETTE` assertion to the archival drafting-ink palette: `['#1d4ed8', '#0f766e', '#b45309', '#334155', '#0369a1', '#4338ca', '#047857']`.
  - Update `PackingVisual.astro` assertions for crisp light drafting paper (`bg-surface`, `border-hairline`, `fill-opacity="0.22"`, `stroke-width="0.04"`, `compact` prop support that hides noisy `(0, 0)` / `spanX × spanY` / `Plate` / `Export` buttons when `compact={true}` while preserving `Export SVG` / `Export JSON` by default).

- [ ] **Step 2: Run `node --test site/tests/packing_visual.test.mjs` to verify failure**

- [ ] **Step 3: Update `BLUEPRINT_PALETTE` in `site/src/lib/visualization/render_packing.ts` and `PackingVisual.astro`**
  - Add `compact?: boolean` prop (default `false`) to `PackingVisual.astro`.
  - Stage uses crisp `#ffffff` (`bg-surface`) with subtle hairline border, dark-ink crosshairs (`#94a3b8` at `0.35` opacity), dashed container boundary (`#334155`), and shapes rendered with `fill-opacity="0.22"` + crisp `stroke-width="0.035"` so edges read like architectural ink on drafting paper.
  - When `compact={true}`, omit the `"Plate"` header, `(0, 0)` / `spanX × spanY` overlays, and export buttons so homepage hero specimens are pure geometry + `N` / `s` caption line.

- [ ] **Step 4: Run `node --test site/tests/packing_visual.test.mjs`**
  - Expected: PASS.

---

### Task 3: Homepage Telemetry & Live Feed (`LiveClusterStats.astro` & `RecentlyUpdated.astro`)

**Files:**
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/components/RecentlyUpdated.astro`
- Modify: `site/tests/design_system.test.mjs` (if needed for `LiveClusterStats` light-ground classes)

- [ ] **Step 1: Refactor `LiveClusterStats.astro` into a single hairline-divided typographic strip**
  - Replace the 5 nested `bg-surface-elevated` cards with a single `border-y border-hairline bg-surface` strip using `grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-hairline`.
  - Keep all existing element IDs (`cluster-indicator`, `cluster-status-text`, `cluster-last-updated`, `btn-refresh-stats`, `stat-records-title`, `stat-records-broken`, `stat-records-subtitle`, `stat-total-attempts`, `stat-active-workers`), `aria-live="polite"`, and live polling script unchanged.

- [ ] **Step 2: Refactor `RecentlyUpdated.astro` into a clean full-width archival table**
  - Remove outer card box wrapper; use crisp section header + `border-y border-hairline bg-surface` table with `text-ink`, `text-ink-muted`, `text-cadmium` for solved metric, and `text-verify` for improvements. Keep all IDs and polling logic intact.

- [ ] **Step 3: Run `node --test site/tests/design_system.test.mjs site/tests/global_quality_audit.test.mjs`**
  - Expected: PASS.

---

### Task 4: Homepage Editorial Redesign (`site/src/pages/index.astro`)

**Files:**
- Modify: `site/src/pages/index.astro`

- [ ] **Step 1: Redesign `site/src/pages/index.astro`**
  - **Hero:** Open layout on `bg-canvas` (no outer card box), 12-column split:
    - Left (7 cols): `Newsreader` `h1` (`text-4xl sm:text-5xl lg:text-6xl font-medium tracking-tight text-ink`), concise description, and **2 actions**: primary `Explore Benchmark Results` (`bg-blueprint text-white`) + secondary `Run Live WASM Solver` (`border border-hairline bg-surface text-ink`). No eyebrow pill, no third GitHub button.
    - Right (5 cols): Clean `Geometry Plate` frame (`bg-surface border border-hairline p-4`) with minimal underline tab buttons (`aria-controls="hero-plate-panel"`, `role="tab"`, `role="tabpanel"`) and `<PackingVisual compact={true} ... />`.
  - **Telemetry Strip:** `<LiveClusterStats ... />`
  - **Newly Improved Bounds:** Clean 4-column hairline-divided grid (`border border-hairline bg-surface divide-y sm:divide-y-0 sm:divide-x divide-hairline`) instead of nested amber cards.
  - **Promising Open Targets:** Clean 4-column hairline-divided row.
  - **Live Stream:** `<RecentlyUpdated ... />`
  - **Removed:** Redundant `Featured Vector Packing Visualizations` 4-up grid and `01 / 02 / 03` `Navigation Hub Cards`.

- [ ] **Step 2: Run `node --prefix site --test tests/design_system.test.mjs tests/global_quality_audit.test.mjs tests/packing_visual.test.mjs`**
  - Expected: PASS.

---

### Task 5: Phase 1 Build, Test & Browser Verification

- [ ] **Step 1: Run `npm --prefix site run build` and `npm --prefix site test`**
  - Note: Phase 2 tests (`contribute_cockpit`, `family_pages`, `leaderboard_docs_about`) only inspect their own files, so all 75 tests should still pass!
- [ ] **Step 2: Start `astro preview` on a local port and capture/inspect rendered desktop (`1440x900`) and mobile (`390x844`) views** via the `browser` subagent (or report if any issues appear) to verify contrast, spacing, equal edges, zero horizontal overflow, and crisp SVG rendering.

---

## Phase 2: Remaining Pages & Full-Site Propagation (Plan Only — Do NOT Execute Yet)

### Task 6: Operate Tools (`/results`, `/contribute`, `/submit`, `/problem`, `/family/*`)
- **Files:** `site/src/pages/results.astro`, `site/src/components/ResultsTable.astro`, `site/src/pages/contribute.astro`, `site/src/components/LivePackingCanvas.astro`, `site/src/pages/submit.astro`, `site/src/pages/problem.astro`, `site/src/pages/family/index.astro`, `site/src/pages/family/[slug].astro`, `site/src/components/BenchmarkCurve.astro`, plus their `site/tests/*.test.mjs` files.
- **Scope:** Remove dark-slate classes (`bg-slate-*`, `text-slate-*`, `bg-canvas` dark assumptions), drop repetitive eyebrow pills, replace nested cards with crisp `1px` hairline rules on `#f7f6f2` / `#ffffff`, update `LivePackingCanvas` and `BenchmarkCurve` strokes/backgrounds for light archival contrast, and update the corresponding `.test.mjs` class assertions while preserving all functional/XSS/a11y checks.

### Task 7: Read & Reference Pages (`/leaderboard`, `/docs`, `/about`, `/404`)
- **Files:** `site/src/pages/leaderboard.astro`, `site/src/components/LeaderboardTable.astro`, `site/src/pages/docs.astro`, `site/src/pages/docs/[...slug].astro`, `site/src/pages/about.astro`, `site/src/pages/404.astro`, plus `site/tests/leaderboard_docs_about.test.mjs`.
- **Scope:** Apply `Newsreader` + `IBM Plex Sans/Mono` editorial hierarchy, remove eyebrow pills and nested cards, ensure `@tailwindcss/typography` prose on `/docs/[...slug]` uses light-mode `prose` (removing `prose-invert`), and update `leaderboard_docs_about.test.mjs`.

### Task 8: Final Full-Site Build, Test & Visual Audit
- Run `npm --prefix site test`, `npm --prefix site run build`, and browser visual verification across all routes at `1440x900` and `390x844`.
