# Shape Packing Site UX & Technical Overhaul Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve all P0–P3 design, accessibility, performance, and structural findings (`F1`–`F28`) from the 2026-12-04 `/impeccable critique` + technical audit across `site/`, implementing consolidated `/results`, simplified `/contribute`, pasted-first `/submit`, mobile navigation, WCAG AA contrast, and full Chromium visual verification.

**Architecture:** Static Astro 5 + Tailwind CSS 3 (`site/`) deployed to GitHub Pages (`/shape-packing`), pre-rendering from `site/src/data/site_data.json` and progressively hydrating against the FastAPI coordinator. Changes preserve all DOM XSS protections (`createElement` + `textContent`, URL validation) and strict CSP headers (`BaseLayout.astro`).

**Tech Stack:** Astro 5.4, Tailwind CSS 3.4 (`@tailwindcss/typography`), TypeScript, Node built-in test runner (`node --test`), Headless Chromium (`/usr/bin/chromium`).

**Spec:** [PRODUCT.md](file:///home/targed/Documents/Git/shape-packing/PRODUCT.md) and the 2026-12-04 `/impeccable critique` + audit synthesis (`F1`–`F28`).

## Global Constraints

- **Zero emojis and zero em dashes (`—` / `&mdash;`)** in all `.astro`, `.ts`, `.js`, `.mjs` files under `site/src/` (enforced by `site/tests/global_quality_audit.test.mjs`).
- **3-tier border radius scale (`rounded-md`, `rounded-lg`, `rounded-xl` + `rounded-sm` small tags)**: never introduce `rounded-full` (except existing small status dots if already allowed, keep `rounded-md`/`rounded-lg`), `rounded-2xl`, `shadow-xl`, `shadow-2xl`, or `text-transparent bg-clip-text`.
- **DOM XSS safety**: never assign `.innerHTML` from API/user input in `submit` or new client scripts (enforced by `site/tests/submit_page.test.mjs`); preserve `validateCoordinatorUrl` and `Bearer` header handling.
- **Keep existing BenchmarkCurve color constants** (`#64748b`, `#0284c7`, `#f59e0b`) in `BenchmarkCurve.astro` and `Google Fonts` links in `BaseLayout.astro` (checked by `site/tests/family_pages.test.mjs` and `site/tests/design_system.test.mjs`).
- **Strict CSP**: do not relax `<meta http-equiv="Content-Security-Policy">` in `site/src/layouts/BaseLayout.astro` (`script-src 'self' 'wasm-unsafe-eval'`).

---

### Task 1: Restore Build & Fix P0/P1 Runtime & HTML Integrity (`harden`)

**Covers:** `F1`, `F5`, `F10`, `F12`, `F13`, `F18`, `F23` (deregister `keepalive`), `F26` (`404.astro`)

**Files:**
- Dependencies: `site/node_modules` (run `npm ci` in `site/`)
- Modify: `site/src/pages/contribute.astro:141-255,513,714-718`
- Modify: `site/src/lib/ui/submit_page.ts:617-634,883-890,958-972`
- Modify: `site/src/pages/problem.astro` & `site/src/lib/ui/problem_viewer.ts:108-145`
- Create: `site/src/pages/404.astro`
- Modify/Test: `site/tests/contribute_cockpit.test.mjs`, `site/tests/submit_page.test.mjs`, `site/tests/problem_viewer.test.mjs` (new unit test file)

**Interfaces:**
- Produces `data-base={base}` on `#web-cruncher` (or `#contribute-root`) in `contribute.astro`.
- Produces `latestReceiptSvg: string` snapshot field in `submit_page.ts` alongside `latestReceiptItem`.
- Produces static fallback JSON `<script type="application/json" id="pv-static-index">` or slim map on `problem.astro` consumed by `problem_viewer.ts` when coordinator fetch fails/returns `!res.ok`.

- [ ] **Step 1: Restore `site/node_modules` and verify baseline failure/fix**

Run inside `site/`:
```bash
npm ci
npm test
npm run build
```
Expected: `npm test` runs all 11 suites with `@tailwindcss/typography` resolved (`design_system.test.mjs` passes); `npm run build` outputs to `site/dist/`.

- [ ] **Step 2: Write failing tests for Task 1 fixes**

Add assertions to `site/tests/contribute_cockpit.test.mjs`:
```js
  it('contribute.astro balances div tags, derives wasmPath from BASE_URL, and uses keepalive on deregister', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');
    const templatePart = content.split('<script>')[0];
    const openDivs = (templatePart.match(/<div\b/g) || []).length;
    const closeDivs = (templatePart.match(/<\/div>/g) || []).length;
    assert.equal(openDivs, closeDivs, `Unbalanced div tags in contribute.astro: ${openDivs} opens vs ${closeDivs} closes`);
    assert.ok(!content.includes('/shape-packing/wasm/packer_rs_bg.wasm'), 'Do not hardcode /shape-packing/ wasm path');
    assert.ok(content.includes('keepalive: true'), 'Use keepalive: true on beforeunload deregister');
  });
```
Add test in `site/tests/submit_page.test.mjs`:
```js
  it('snapshots receipt SVG and respects parsed problemHint before falling back to form', () => {
    const controller = fs.readFileSync(submitControllerPath, 'utf-8');
    assert.ok(controller.includes('latestReceiptSvg'), 'Stores immutable receipt SVG snapshot');
    assert.ok(!controller.includes("buildItemFromSource(raw, 'pasted_input', true)"), 'Does not unconditionally override pasted problem_id');
  });
```

- [ ] **Step 3: Run tests to verify new assertions fail**

Run:
```bash
cd site && node --test tests/contribute_cockpit.test.mjs tests/submit_page.test.mjs
```
Expected: FAIL on unbalanced `<div>` count (56 vs 55), hardcoded wasm path, missing `latestReceiptSvg`, and `useFormProblem=true`.

- [ ] **Step 4: Fix `contribute.astro` unbalanced `<div>`, dynamic WASM base path, and `keepalive` deregister**

In `site/src/pages/contribute.astro`:
1. Close `<div class="space-y-3.5">` (opened at line 143) with `</div>` immediately before `<!-- Start / Stop Actions -->` (around line 249).
2. Add `data-base={base}` on `#web-cruncher` (line 134):
   ```astro
   <div id="web-cruncher" data-base={base} class="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
   ```
3. Replace line 513:
   ```ts
   const siteBase = document.getElementById('web-cruncher')?.getAttribute('data-base') || '';
   const wasmPath = `${window.location.origin}${siteBase}/wasm/packer_rs_bg.wasm`;
   ```
4. In `beforeunload` handler (lines 714–718), pass `keepalive: true` (or invoke `deregisterWorker(..., { keepalive: true })` in `api.ts`).

- [ ] **Step 5: Fix `submit_page.ts` pasted `problemHint` override and `latestReceiptSvg` snapshot**

In `site/src/lib/ui/submit_page.ts`:
1. Add `let latestReceiptSvg: string | null = null;` alongside `let latestReceiptItem`.
2. When `stageBtn` handles pasted text (line ~885), use `parsed.problemHint || (parsed.innerTokenHint && parsed.containerTokenHint)` to pass `useFormProblem = false` when explicit problem metadata exists (otherwise `true`), and call `syncFormFromItem(item)` after creating `item`.
3. In receipt population (when submission succeeds), capture `latestReceiptSvg = renderedSvgSnapshot;` and in `#btn-receipt-svg` click handler serialize `latestReceiptSvg || lastRenderedSvg`.

- [ ] **Step 6: Add static fallback + error/Retry handling on `/problem` and create `site/src/pages/404.astro`**

1. In `site/src/pages/problem.astro`, emit a compact static lookup script (`id="pv-static-problems"`, mapping `id -> { id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts, coordinates }` for solved/priority problems or importing via build JSON) and add `<button id="pv-retry" type="button" class="hidden ...">Retry</button>` beside `#pv-fetch-status`.
2. In `site/src/lib/ui/problem_viewer.ts`:
   - Add `renderErrorState(message: string)` that updates `#pv-subtitle` (`"Unable to load live coordinator record"`), `#pv-svg-stage` with an explicit status card (using safe DOM `createElement` + `textContent`), reveals `#pv-retry` wired to `initProblemViewer()`, and falls back to `#pv-static-problems` if the matching `problemId` exists locally (`"Offline snapshot data (coordinator unreachable)"`).
3. Create `site/src/pages/404.astro` using `<BaseLayout title="Page Not Found | Shape Packing">` with clear navigation links back to `/results`, `/family`, and `/`.

- [ ] **Step 7: Run tests and build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: PASS across all tests and `npm run build` exits 0.

- [ ] **Step 8: Commit Task 1**

```bash
git add site/src/pages/contribute.astro site/src/lib/ui/submit_page.ts site/src/pages/problem.astro site/src/lib/ui/problem_viewer.ts site/src/pages/404.astro site/tests/contribute_cockpit.test.mjs site/tests/submit_page.test.mjs
git commit -m "fix(site): repair build/HTML nesting, receipt SVG snapshot, /problem fallback, and 404"
```

---

### Task 2: Responsive Navigation, Mobile Drawer & Touch Targets (`adapt`)

**Covers:** `F2`, `F9`

**Files:**
- Modify: `site/src/layouts/BaseLayout.astro:45-78`
- Modify: `site/src/components/PackingVisual.astro:151-177`
- Modify: `site/src/components/ResultsTable.astro:197-220`
- Modify: `site/src/components/LivePackingCanvas.astro:21`
- Modify: `site/src/pages/contribute.astro:314,454`
- Modify: `site/src/lib/ui/submit_page.ts:557`
- Test: `site/tests/design_system.test.mjs`, `site/tests/submit_page.test.mjs`

**Interfaces:**
- Consumes `#mobile-nav-toggle` (`aria-expanded`, `aria-controls="mobile-nav"`) and `#mobile-nav` in `BaseLayout.astro`.
- Preserves `/submit`, `/results`, `/family`, `/contribute`, `/docs`, `/leaderboard`, `/about` reachability (primary nav `<= 5` items + secondary footer/drawer links so `submit_page.test.mjs` still sees `/submit` in `BaseLayout.astro`).

- [ ] **Step 1: Write failing test for mobile nav drawer, active `aria-current`, skip link, and touch-target minimums**

Add assertions to `site/tests/design_system.test.mjs`:
```js
  it('BaseLayout.astro provides mobile nav drawer, skip link, aria-current, and <= 5 primary desktop links', () => {
    const content = fs.readFileSync(path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro'), 'utf-8');
    assert.ok(content.includes('id="mobile-nav-toggle"'), 'Includes mobile nav toggle button');
    assert.ok(content.includes('id="mobile-nav"'), 'Includes collapsible mobile nav container');
    assert.ok(content.includes('aria-current={'), 'Sets aria-current on active route link');
    assert.ok(content.includes('href="#main-content"'), 'Includes skip-to-main-content link');
    assert.ok(content.includes('/family'), 'Links /family catalog in navigation');
  });
```

- [ ] **Step 2: Run test to confirm failure**

Run:
```bash
cd site && node --test tests/design_system.test.mjs
```
Expected: FAIL (`mobile-nav-toggle` and `#main-content` missing).

- [ ] **Step 3: Redesign `BaseLayout.astro` navigation (`<= 5` top links, single CTA, mobile menu, skip link, active state)**

In `site/src/layouts/BaseLayout.astro`:
1. Add `<a href="#main-content" class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] px-3 py-2 rounded-md bg-blueprint-dark text-white text-xs font-mono font-semibold">Skip to main content</a>` as first child of `<body>`.
2. Add `id="main-content"` to `<main>`.
3. Compute `const pathname = Astro.url.pathname.replace(/\/$/, '') || '/';` and `const isActive = (pathSuffix: string) => ...`.
4. Render **5 primary desktop links** inside `<nav aria-label="Primary" class="hidden md:flex items-center gap-1.5">`:
   - `Results` (`${base}/results`)
   - `Families` (`${base}/family`)
   - `Leaderboard` (`${base}/leaderboard`)
   - `Docs` (`${base}/docs`)
   - `Contribute` (`${base}/contribute`, single subtle pill or primary action), plus secondary `Submit` & `About` links in footer AND mobile drawer (or make the 5 primary links `Results`, `Families`, `Contribute`, `Submit`, `Docs`, with `Leaderboard` & `About` linked prominently on Home, footer, and inside `#mobile-nav`). Decision: use **5 primary links**: `Results`, `Families`, `Contribute` (Volunteer Grid), `Submit` (single primary accent CTA `bg-blueprint-dark hover:bg-blueprint text-white`), `Docs`, and keep `Leaderboard` + `About` in footer links + Home hub + `#mobile-nav`! Wait: check `submit_page.test.mjs:44` (`layout.includes('/submit')`) — `/submit` stays right in the header!
5. Render `<button id="mobile-nav-toggle" type="button" aria-expanded="false" aria-controls="mobile-nav" aria-label="Toggle navigation menu" class="md:hidden min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-md border border-hairline bg-surface-elevated text-slate-200">` and a collapsible `<nav id="mobile-nav" aria-label="Mobile navigation" class="hidden md:hidden border-t border-hairline bg-canvas px-4 py-3 space-y-1">` containing full links (`Home`, `Results`, `Families`, `Leaderboard`, `Volunteer Grid`, `Submit`, `Docs`, `About`) each `min-h-[44px] flex items-center px-3 py-2 rounded-md`.
6. Add minimal inline script (allowed? Wait: check CSP `script-src 'self' 'wasm-unsafe-eval'`! **IMPORTANT:** Inline `<script>` tags in `.astro` without `is:inline` are bundled by Astro into external JS assets `/shape-packing/_astro/*.js`, which DO satisfy `script-src 'self'`! Never use `is:inline`!).

- [ ] **Step 4: Increase compact button hit targets (`>=24px`, `44px` on `pointer: coarse`)**

Add global coarse-pointer touch target utility or explicit classes in `BaseLayout.astro` + components:
- In `PackingVisual.astro:151-177`, `ResultsTable.astro:197-220`, `contribute.astro:314,454`, `submit_page.ts:557`, `LivePackingCanvas.astro:21`: upgrade `py-0.5 px-2` (`~18-20px` height) to `min-h-[28px] py-1 px-2.5` and `gap-2` between sibling buttons (`>= 8px`).
- Add `@media (pointer: coarse) { button, [role="button"], a.touch-target { min-height: 44px; min-width: 44px; } }` in `BaseLayout.astro` `<style is:global>` (or targeted `.compact-btn` class so inline prose links keep natural height while action buttons expand to 44px on touch screens).

- [ ] **Step 5: Run tests and build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: PASS and exit 0.

- [ ] **Step 6: Commit Task 2**

```bash
git add site/src/layouts/BaseLayout.astro site/src/components/PackingVisual.astro site/src/components/ResultsTable.astro site/src/components/LivePackingCanvas.astro site/src/pages/contribute.astro site/src/lib/ui/submit_page.ts site/tests/design_system.test.mjs
git commit -m "feat(site): add responsive mobile nav, skip link, active states, and touch-safe targets"
```

---

### Task 3: Restructure `/results`, `/family/[slug]`, `/contribute`, and `/submit` (`layout`)

**Covers:** `F11`, `F14`, `F15`, `F16`, `F17`, `F24`

**Files:**
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/components/ResultsTable.astro` & `site/src/lib/ui/results_filters.ts`
- Modify: `site/src/pages/family/[slug].astro` & `site/src/lib/ui/family_live.ts`
- Modify: `site/src/pages/contribute.astro`
- Modify: `site/src/pages/submit.astro` & `site/src/lib/ui/submit_page.ts`
- Modify/Test: `site/tests/results_table.test.mjs`, `site/tests/family_pages.test.mjs`, `site/tests/contribute_cockpit.test.mjs`, `site/tests/submit_page.test.mjs`

**Interfaces:**
- Consumes `ResultsTable` DOM container `#results-table-container` + `#results-empty-state`.
- Produces `#contribute-advanced-settings` `<details>` wrapper in `contribute.astro`.
- Produces `#btn-cancel-batch` and `#submit-batch-progress` in `submit.astro` / `submit_page.ts`.
- Unifies `family_live.ts` to hydrate live coordinator rows/updates directly into `[data-family-problem-id=...]` rows inside `ResultsTable` (removing duplicate second table on `/family/[slug]`).

- [ ] **Step 1: Write/update tests for consolidated `/results`, `/family/[slug]` single table, `/contribute` advanced drawer, and `/submit` reordered workflow**

Update/add test cases:
- `site/tests/results_table.test.mjs`: assert `#results-empty-state` and `#empty-reset-filters` exist, and `All Benchmark & Attempted Results` appears above `#recent-live-drawer` (`RecentlyUpdated` collapsed inside `<details id="recent-live-drawer">`).
- `site/tests/contribute_cockpit.test.mjs`: assert `<details id="contribute-advanced-settings"` wraps `#worker-server-url`, `#worker-batch-size`, `#worker-pacing`, and `#web-cruncher` precedes CLI instructions card.
- `site/tests/submit_page.test.mjs`: assert `Paste Coordinates or Drop Files` section appears before `Attribution` section, and `#submit-batch-progress` + `#btn-cancel-batch` exist.

- [ ] **Step 2: Run affected tests to observe expected failures before implementation**

Run:
```bash
cd site && node --test tests/results_table.test.mjs tests/contribute_cockpit.test.mjs tests/submit_page.test.mjs
```
Expected: FAIL on missing `#results-empty-state`, `#contribute-advanced-settings`, reordered `/submit` sections, and `#btn-cancel-batch`.

- [ ] **Step 3: Implement `/results` layout consolidation & 0-match empty state**

In `site/src/pages/results.astro`:
1. Keep the concise page header + summary KPI strip (`Tighter Bounds`, `Matches Previous Best`, `Attempted`, `Submit Packing ->`).
2. Place `All Benchmark & Attempted Results` (tabs: `All Problems`, `Tighter Bounds`, `Proved Optimal`, `Priority Targets`, `Frontier`, secondary filters, table, pagination) **first** immediately below the header so visitors land directly in the research workbench.
3. Collapse `RecentlyUpdated` into `<details id="recent-live-drawer" class="bg-surface border border-hairline rounded-lg">` (`<summary>Live Coordinator Activity Feed (Click to expand)</summary>`) below the main workbench (since `/` already displays `RecentlyUpdated` expanded and `Tighter Bounds` / `Priority Targets` filter tabs handle the other two datasets in the single table!).
4. In `ResultsTable.astro` and `results_filters.ts`: add an `<tr id="results-empty-state" class="hidden">` row spanning all columns with clear explanation (`"No problems match the current filter combination."`) and `<button type="button" id="empty-reset-filters">Reset all filters</button>`, toggled visible when `totalMatched === 0`.

- [ ] **Step 4: Merge `/family/[slug]` duplicate tables into progressive live hydration**

In `site/src/pages/family/[slug].astro` and `site/src/lib/ui/family_live.ts`:
1. Remove the second stacked `Live Coordinator Instances (N=1..100)` `<table>` from `family/[slug].astro`.
2. Render `#family-live-status` right in the `Benchmark Results Table` header (`data-inner`, `data-container`, `data-slug`, `data-base` attributes on `#family-live-root` wrapping `ResultsTable`).
3. Update `family_live.ts` to query `tr[data-problem-id]` rows inside `#family-live-root` and update Best `s` / Status cells live via `textContent` when `/api/v1/problems?inner=...&container=...` responds (instead of appending a duplicate 100-row table).

- [ ] **Step 5: Reorder `/contribute` & collapse advanced worker settings**

In `site/src/pages/contribute.astro`:
1. Move `#web-cruncher` (the `LivePackingCanvas` + controls cockpit) **first** directly below the header, keeping Option 1 (`Standalone Worker (Fastest)`) & Option 2 (`In-Browser Web Cruncher (Zero Install)`) summary + unifying banner in a compact switcher/reference panel below `#web-cruncher` (keeping all `contribute_cockpit.test.mjs` required copy strings intact).
2. Inside `#web-cruncher` controls, show primary controls (`Volunteer Username`, `Threads`, `Target Tier`, `Target Family`) + plain-language reassurance (`"Runs in local Web Workers. Click Stop anytime; completed batches submit automatically."`).
3. Move `Coordinator URL`, `Max Attempts`, and `Display Pacing` into `<details id="contribute-advanced-settings" class="border border-hairline rounded-md bg-canvas/60 p-3">`.
4. Fix the activity log rows (`appendLog`) so each row renders a plain `<div>` containing the log text plus a single `<button type="button">` (`Inspect`) instead of a clickable `<div>` wrapping a `<button>`.

- [ ] **Step 6: Reorder `/submit` (Paste/Drop first) & add batch submit progress + Cancel**

In `site/src/pages/submit.astro` and `site/src/lib/ui/submit_page.ts`:
1. Reorder left column sections to:
   - **1. Paste Coordinates or Drop Files** (`#submit-raw-input`, `#btn-stage-pasted`, `#submit-dropzone`, `#btn-load-example`)
   - **2. Target Problem & Geometry Settings** (`Family`, `N`, `s` + `Fit`, with `Angle Unit`, `Coordinate Convention`, and `Filter Families` grouped clearly and `r` revealed conditionally; note `"Visual & bounding-span preview; exact SAT overlap verification runs on submit."`)
   - **3. Staging Queue** (with `<div id="submit-batch-progress" class="hidden ...">` + `<button id="btn-cancel-batch" type="button" class="hidden ...">Cancel Batch</button>`)
   - **4. Credit & Source Attribution** (optional metadata, persisting `submit-username` in `localStorage`)
2. In `submit_page.ts`, wire `#btn-cancel-batch` to a boolean `batchCancelled` flag checked before each iteration/rate-limit sleep, updating `#submit-batch-progress` (`Submitting i of N (pausing 6.5s for rate limit)...`).

- [ ] **Step 7: Run tests and build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: All tests pass, `npm run build` exits 0.

- [ ] **Step 8: Commit Task 3**

```bash
git add site/src/pages/results.astro site/src/components/ResultsTable.astro site/src/lib/ui/results_filters.ts site/src/pages/family/[slug].astro site/src/lib/ui/family_live.ts site/src/pages/contribute.astro site/src/pages/submit.astro site/src/lib/ui/submit_page.ts site/tests/
git commit -m "refactor(site): consolidate /results, /family/[slug], /contribute, and /submit workflows"
```

---

### Task 4: Paginate `/results` Client-Side, Add Sorting & Accessible `Plate` Preview Modal (`optimize`)

**Covers:** `F3`, `F4`, `F27` (polling cleanup)

**Files:**
- Modify: `site/src/components/ResultsTable.astro`
- Modify: `site/src/lib/ui/results_filters.ts`
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/components/RecentlyUpdated.astro:120,204-216`
- Modify/Test: `site/tests/results_table.test.mjs`

**Interfaces:**
- Produces client-rendered row pipeline in `results_filters.ts` reading compact JSON (`<script type="application/json" id="results-compact-index">` or slim array without inline SVG strings and without 1.73 MB `data-solution` duplicated on 3,563 `<tr>` DOM nodes; solution coordinate payload stored in a compact map `id -> solution` in JSON or fetched lazily from `/problem` / map lookup when Plate modal opens).
- Produces accessible `<dialog id="solution-preview-modal">` (or fixed `role="dialog" aria-modal="true"`) replacing hover-only `#solution-hover-popover`, triggered on `click`/`Enter`/`Space` on `.solution-popover-trigger` buttons, with `Close` button, `Escape` dismissal, focus return to trigger, and `Export SVG`/`Export JSON` links to `/problem?id=...`.

- [ ] **Step 1: Update `results_table.test.mjs` for paginated JSON index, sortable columns, and accessible `role="dialog"` preview**

Update `site/tests/results_table.test.mjs` assertions so they verify:
- Compact index / pagination without embedding 3,563 eager `<tr>` nodes in static HTML when full `/results` dataset is passed (keeping `limit <= 200` SSR fallback for `/family/[slug]` if desired, OR client hydration for both!).
- Sortable column buttons (`data-sort-key="N"`, `data-sort-key="known"`, `data-sort-key="best"`, `data-sort-key="diff"`, `aria-sort`).
- Accessible modal (`id="solution-preview-modal"`, `role="dialog"`, `aria-modal="true"`) + click/keyboard trigger on `.solution-popover-trigger` (keeping `(0, 0)` origin and `popover-dimensions`).

- [ ] **Step 2: Run `results_table.test.mjs` to confirm expected failure**

Run:
```bash
cd site && node --test tests/results_table.test.mjs
```
Expected: FAIL on missing sort keys and `solution-preview-modal`.

- [ ] **Step 3: Implement lightweight client pagination & sorting in `ResultsTable.astro` + `results_filters.ts`**

1. On `/results` (`results.astro`), render the compact JSON problem index (omitting heavy repeated SVG markup; storing a compact `solutionsById` map or fetching `/api/v1/problems/{id}` with static map fallback only when inspected!) and let `results_filters.ts` filter, sort (`N`, `known_value`, `our_best_metric`, `diff`), slice `[startIdx, endIdx]`, and render **only the active 25–250 `<tr>` rows** into `<tbody>` using `createElement` + `textContent` + `generateShapeBadgeSvg` in JS!
2. Measure built `site/dist/results/index.html` size before vs after (expect dramatic reduction from ~5+ MB HTML down to lightweight JSON + 50 initial rows).

- [ ] **Step 4: Replace hover-only popover with accessible `Plate` modal + optional desktop hover**

In `ResultsTable.astro`:
1. Render `<div id="solution-preview-modal" role="dialog" aria-modal="true" aria-labelledby="popover-title" class="hidden fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 backdrop-blur-sm p-4">` containing the existing card markup (`#popover-badge-icon`, `#popover-title`, `#popover-status-badge`, `(0, 0)`, `#popover-dimensions`, `#popover-svg-container`, `#popover-metric`) PLUS:
   - `<button id="modal-close-preview" type="button" aria-label="Close preview">`
   - `<a id="modal-inspect-link" href="#">Open Problem Inspector &rarr;</a>`
2. On `.solution-popover-trigger` click, open the modal, move focus to `#modal-close-preview`, trap/handle `Escape` key and backdrop click, and restore focus to the triggering button on close!

- [ ] **Step 5: Clean up `RecentlyUpdated.astro` poll timer**

In `site/src/components/RecentlyUpdated.astro`, store `pollTimer` ID, pause polling when `document.hidden` is true (`visibilitychange`), and call `window.clearTimeout(pollTimer)` on `pagehide` / `beforeunload`.

- [ ] **Step 6: Verify tests, build, and HTML payload reduction**

Run:
```bash
cd site && npm test && npm run build && ls -lh dist/results/index.html
```
Expected: All tests pass, `astro build` exits 0, `dist/results/index.html` size significantly reduced and initial DOM row count equals `pageSize` (default `50`).

- [ ] **Step 7: Commit Task 4**

```bash
git add site/src/components/ResultsTable.astro site/src/lib/ui/results_filters.ts site/src/pages/results.astro site/src/components/RecentlyUpdated.astro site/tests/results_table.test.mjs
git commit -m "perf(site): client-paginate /results, add sorting, accessible Plate modal, and poll cleanup"
```

---

### Task 5: WCAG AA Contrast & Semantic Token Unification (`colorize`)

**Covers:** `F7`, `F25`

**Files:**
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/components/LivePackingCanvas.astro`
- Modify: `site/src/components/ResultsTable.astro`
- Modify: `site/src/components/RecentlyUpdated.astro`
- Modify: `site/src/pages/index.astro`
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/pages/contribute.astro`
- Modify: `site/src/pages/submit.astro`
- Modify: `site/src/lib/ui/submit_page.ts`
- Modify: `site/src/pages/problem.astro`
- Modify: `site/src/pages/family/index.astro`
- Modify: `site/src/pages/family/[slug].astro`
- Modify: `site/tests/contribute_cockpit.test.mjs`

- [ ] **Step 1: Update `contribute_cockpit.test.mjs` contrast expectation**

Update line 68–72 of `site/tests/contribute_cockpit.test.mjs` so `Start Crunching` checks for WCAG AA compliant `bg-emerald-700 hover:bg-emerald-600 text-white font-bold` (`>=4.5:1` contrast) and `Option 1` Download button checks `bg-blueprint-dark hover:bg-blueprint text-white`.

- [ ] **Step 2: Remediate `<4.5:1` contrast pairings across all pages & components**

Apply systematic replacements verified against `tailwind.config.mjs` backgrounds (`#0b0f17` canvas, `#111827` surface, `#1a2234` surface-elevated):
1. `text-slate-500` on dark backgrounds -> `text-slate-400` (`6.19:1` on `#1a2234`, `7.48:1` on `#0b0f17`) across all interactive/readable labels and hints (`submit.astro`, `contribute.astro`, `results.astro`, `ResultsTable.astro`, `LiveClusterStats.astro`, `RecentlyUpdated.astro`, `problem.astro`, `submit_page.ts`).
2. `text-blueprint` text/links on `#111827` -> `text-blueprint-light` (`7.41:1` vs `4.33:1`) in `results.astro`, `ResultsTable.astro`, `family/index.astro`.
3. White-text solid buttons: `bg-emerald-600` -> `bg-emerald-700 hover:bg-emerald-600` (`5.47:1` with white) in `contribute.astro` & `submit.astro`; `bg-blueprint` -> `bg-blueprint-dark hover:bg-blueprint` (`5.86:1` with white) in `index.astro`, `contribute.astro`, `submit.astro`, `LivePackingCanvas.astro`.
4. `LivePackingCanvas.astro:150,354`: brighten `#475569` axis/idle canvas labels to `#94a3b8`.

- [ ] **Step 3: Unify raw Tailwind status colors onto semantic tokens (`cadmium`, `verify`, `blueprint`)**

Replace raw `amber-*`/`emerald-*`/`sky-*` status badges and borders in `results.astro`, `ResultsTable.astro`, `results_filters.ts`, `family/index.astro`, `family/[slug].astro`, `submit.astro`, and `submit_page.ts` with semantic tokens (`cadmium`, `verify`, `blueprint`, keeping `text-cadmium-light`/`text-verify-light`/`text-blueprint-light` for `>=4.5:1` legibility). Preserve `#64748b`, `#0284c7`, `#f59e0b` inside `BenchmarkCurve.astro` as required by `family_pages.test.mjs`.

- [ ] **Step 4: Run tests and build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: All tests pass, `npm run build` exits 0.

- [ ] **Step 5: Commit Task 5**

```bash
git add site/src/ site/tests/contribute_cockpit.test.mjs
git commit -m "fix(site): remediate WCAG AA contrast failures and unify semantic color tokens"
```

---

### Task 6: Dynamic Counts, Copy Clarity, Context Links & Docs Navigation (`clarify`)

**Covers:** `F20`, `F21`, `F22`, `F23` (`Solutions` label + inline URL error), `F26` (docs Prev/Next, `/family` search reset)

**Files:**
- Modify: `site/src/pages/leaderboard.astro:13,33`
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/components/LeaderboardTable.astro`
- Modify: `site/src/components/RecentlyUpdated.astro:194-199`
- Modify: `site/src/components/PackingVisual.astro:151-177` & `site/src/lib/visualization/packing_export.ts`
- Modify: `site/src/pages/index.astro:160-218,252,278`
- Modify: `site/src/pages/problem.astro:104-109`
- Modify: `site/src/pages/contribute.astro:296-297,492-496` (+ hydrate `?family=` param)
- Modify: `site/src/pages/submit.astro` & `site/src/lib/ui/submit_page.ts` (hydrate `?family=` & `&n=` params)
- Modify: `site/src/pages/family/index.astro:126-128`
- Modify: `site/src/pages/family/[slug].astro:40-46`
- Modify: `site/src/pages/docs/[...slug].astro:48-63`
- Modify/Test: `site/tests/leaderboard_docs_about.test.mjs`, `site/tests/family_pages.test.mjs`

- [ ] **Step 1: Add tests for dynamic leaderboard counts, `/family/[slug]` breadcrumb, and `/docs/[...slug]` Prev/Next nav**

Add assertions:
- `site/tests/leaderboard_docs_about.test.mjs`: assert `leaderboard.astro` passes `familiesCount={summary.total_families}` and `problemsCount={summary.total_problems}` to `<LiveClusterStats`, and `docs/[...slug].astro` includes Previous/Next guide navigation (`prevDoc` / `nextDoc`).
- `site/tests/family_pages.test.mjs`: assert `family/[slug].astro` breadcrumb links to `/family` and `family/index.astro` includes `#clear-family-search`.

- [ ] **Step 2: Run tests to verify failure**

Run:
```bash
cd site && node --test tests/leaderboard_docs_about.test.mjs tests/family_pages.test.mjs
```
Expected: FAIL.

- [ ] **Step 3: Fix dynamic counts & copy accuracy**

1. `site/src/pages/leaderboard.astro`: pass `familiesCount={summary.total_families}` and `problemsCount={summary.total_problems}` to `<LiveClusterStats />` and use `summary.total_attempts ?? summary.total_slurm_attempts`.
2. `site/src/pages/index.astro`: replace `summary.total_new_bests || 33` with `summary.total_new_bests ?? 0`, replace `"80 distinct polygon families"` with `` `${summary.total_families} distinct shape families` ``, and wrap highlight cards (`Newly Improved Bounds` & `Most Promising Target Shapes`) with `<a href={`${base}/problem?id=...`}>`.
3. `site/src/pages/contribute.astro`: rename telemetry card `"Solutions"` -> `"New Records"` (`#metric-records`), add inline `#worker-server-url-error` (`role="alert"`) below `#worker-server-url` for invalid URL feedback, and read `URLSearchParams` `?family=` on boot to pre-select `#worker-family`.
4. `site/src/pages/problem.astro` & `site/src/lib/ui/problem_viewer.ts`: update `#pv-contribute-link` and `#pv-submit-link` hrefs dynamically with `?family=${encodeURIComponent(slug)}` and `?family=${encodeURIComponent(slug)}&n=${prob.n}`; hydrate `?family=` / `?n=` in `submit_page.ts` on load.
5. `site/src/components/RecentlyUpdated.astro`: distinguish `res.ok && res.data.length === 0` (`"Live: 0 recent solutions"`) from `!res.ok` (`"Offline: Snapshot Mode"`).
6. `site/src/components/LiveClusterStats.astro` & `LeaderboardTable.astro`: show disabled + `"Refreshing..."` feedback during async refresh fetches; in `packing_export.ts` flash `"Exported"` + `aria-live="polite"` status on `Export SVG` / `Export JSON`.
7. `site/src/pages/family/[slug].astro`: update breadcrumb to `Results / Families / {family.slug}` linking `${base}/family`; in `family/index.astro` add `#clear-family-search` button in `#no-results` and add quick tier pills (`All`, `Benchmark`, `Frontier`).
8. `site/src/pages/docs/[...slug].astro`: sort `docs` collection by `data.order`, render a compact doc sidebar / Previous & Next guide navigation bar.

- [ ] **Step 4: Run tests and build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: All tests pass, `npm run build` exits 0.

- [ ] **Step 5: Commit Task 6**

```bash
git add site/src/ site/tests/leaderboard_docs_about.test.mjs site/tests/family_pages.test.mjs
git commit -m "feat(site): sync dynamic counts, clarify labels, wire deep links, and add docs navigation"
```

---

### Task 7: Focus Rings, Keyboard A11y, Reduced Motion, HiDPI & Chromium Visual Verification (`polish`)

**Covers:** `F6`, `F8`, `F9` (`BenchmarkCurve` hit targets), `F19`, `F26` (tabs + reduced motion), `F28`

**Files:**
- Modify: `site/src/layouts/BaseLayout.astro`
- Modify: `site/src/pages/index.astro`
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/pages/contribute.astro`
- Modify: `site/src/pages/submit.astro` & `site/src/lib/ui/submit_page.ts`
- Modify: `site/src/pages/family/[slug].astro`
- Modify: `site/src/components/BenchmarkCurve.astro`
- Modify: `site/src/components/LivePackingCanvas.astro`
- Modify: `site/src/pages/docs/[...slug].astro`
- Modify: `site/src/components/RecentlyUpdated.astro`
- Modify: `site/src/lib/api.js` / `site/src/lib/api.ts` (clean up or clarify if unused)

- [ ] **Step 1: Add global `:focus-visible` and `@media (prefers-reduced-motion: reduce)` CSS**

In `site/src/layouts/BaseLayout.astro` `<style is:global>`:
- Add crisp visible `:focus-visible` outline (`outline: 2px solid #38bdf8; outline-offset: 2px;`) for links, buttons, tabs, summaries, inputs, and selects.
- Replace all `focus:outline-none focus:border-blueprint` across `submit.astro`, `results.astro`, `contribute.astro`, and `family/index.astro` with `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blueprint-light focus-visible:ring-offset-2 focus-visible:ring-offset-canvas`.
- Add `@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; } }` (Wait: per Impeccable audit rule, avoid blanket `0.01ms` kill! Specifically target CSS transform/transitions with `transition-duration: 0ms; transform: none;` on `.transition-*` elements while preserving state/opacity feedback!).

- [ ] **Step 2: Keyboard-enable `/submit` dropzone, queue rows, `#submit-raw-input` label, and `role="tablist"` groups**

1. `site/src/pages/submit.astro`: add `<label for="submit-raw-input" class="sr-only">Packing coordinates input</label>` above `#submit-raw-input`; add `role="button" tabindex="0" aria-label="Upload packing files or click to browse"` on `#submit-dropzone` (and handle `Enter`/`Space` in `submit_page.ts`).
2. `site/src/lib/ui/submit_page.ts`: add `tabindex="0"` + `keydown` (`Enter`/`Space`) selection and/or dedicated `Preview` `<button>` in staging queue rows.
3. `site/src/pages/index.astro` & `site/src/lib/ui/results_filters.ts`: add `ArrowLeft`/`ArrowRight` + `Home`/`End` keyboard roving/activation and `aria-controls` on `[role="tablist"]` buttons.

- [ ] **Step 3: Fix heading hierarchy (`h1` -> `h2`), `BenchmarkCurve` hit targets, HiDPI canvas & hygiene**

1. Promote skipped `h3` headings under `h1` to `h2` in `contribute.astro:48,95`, `BenchmarkCurve.astro:118` (making its title `<h2>` when inside `family/[slug].astro`), and `index.astro:227,250`.
2. In `BenchmarkCurve.astro`, add `r="10" fill="transparent"` hit-target circles + `tabindex="0"` with a live SVG/HTML point readout strip updated on `mouseenter`/`focus` so keyboard and touch users can read coordinates without tiny `r="2.5"` hover.
3. In `LivePackingCanvas.astro`, scale canvas backing store by `Math.min(window.devicePixelRatio || 1, 2)` and check `Worker && WebAssembly` support before initialization.
4. In `docs/[...slug].astro`, display a clear fallback notice on Mermaid parse errors instead of silent `console.warn`; remove unused `escapeHtml` in `RecentlyUpdated.astro` and unused imports.

- [ ] **Step 4: Run full Node test suite and Astro production build**

Run:
```bash
cd site && npm test && npm run build
```
Expected: All Node tests pass with 0 failures; `astro build` succeeds with 0 errors.

- [ ] **Step 5: Verify rendered Desktop (`1440x900`) and Mobile (`390x844`) layouts in Headless Chromium**

Start `astro preview` in background, verify HTTP 200, capture desktop (`1440x900`) and mobile (`390x844`) screenshots of `/shape-packing/`, `/shape-packing/results`, `/shape-packing/contribute`, `/shape-packing/submit`, and `/shape-packing/problem?id=3_in_3_6` into scratch directory, stop the preview server cleanly, and inspect every screenshot via `read_file` to verify zero horizontal overflow, clean mobile drawer, proper contrast, and clear above-the-fold hierarchy.

- [ ] **Step 6: Final verification & commit**

Run:
```bash
cd site && npm test && npm run build
git add site/
git commit -m "polish(site): focus rings, keyboard a11y, HiDPI canvas, heading hierarchy, and visual polish"
```

---

## Self-Review Coverage Map

- **Build & integrity (`F1, F5, F10, F12, F13, F18, F23, F26`)** -> Task 1
- **Mobile header, nav consolidation, active/skip links, touch targets (`F2, F9`)** -> Task 2
- **Consolidated `/results`, single `/family/[slug]` table, simplified `/contribute`, paste-first `/submit` (`F11, F14, F15, F16, F17, F24`)** -> Task 3
- **Client-paginated sortable `/results` + accessible `Plate` modal + poll cleanup (`F3, F4, F27`)** -> Task 4
- **WCAG AA contrast + semantic tokens (`F7, F25`)** -> Task 5
- **Dynamic counts, copy accuracy, context links, docs Prev/Next (`F20, F21, F22, F23, F26`)** -> Task 6
- **Focus rings, dropzone/tablists/chart keyboard a11y, heading levels, HiDPI, Chromium check (`F6, F8, F9, F19, F26, F28`)** -> Task 7
