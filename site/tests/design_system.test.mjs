import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Design System Foundations', () => {
  it('tailwind.config.mjs includes required design tokens', async () => {
    const configModule = await import('../tailwind.config.mjs');
    const config = configModule.default;
    const themeExtend = config.theme?.extend;

    assert.ok(themeExtend, 'theme.extend is defined');
    
    // Check Option A colors
    assert.equal(themeExtend.colors.canvas, '#f6f8fb');
    assert.equal(themeExtend.colors.surface.DEFAULT, '#ffffff');
    assert.equal(themeExtend.colors.surface.elevated, '#edf1f7');
    assert.equal(themeExtend.colors.surface.hover, '#e2e8f0');
    assert.equal(themeExtend.colors.ink.DEFAULT, '#0f172a');
    assert.equal(themeExtend.colors.ink.secondary, '#475569');
    assert.equal(themeExtend.colors.ink.muted, '#5b6678');
    assert.equal(themeExtend.colors.blueprint.DEFAULT, '#1d4ed8');
    assert.equal(themeExtend.colors.blueprint.light, '#2563eb');
    assert.equal(themeExtend.colors.cadmium.DEFAULT, '#a16207');
    assert.equal(themeExtend.colors.cadmium.light, '#b45309');
    assert.equal(themeExtend.colors.verify.DEFAULT, '#047857');
    assert.equal(themeExtend.colors.frontier.DEFAULT, '#4338ca');
    assert.equal(themeExtend.colors.hairline, 'rgba(15, 23, 42, 0.10)');

    // Check fonts
    assert.ok(themeExtend.fontFamily.display[0].includes('Newsreader'));
    assert.ok(themeExtend.fontFamily.sans[0].includes('IBM Plex Sans'));
    assert.ok(themeExtend.fontFamily.mono[0].includes('IBM Plex Mono'));

    // Check border radii
    assert.equal(themeExtend.borderRadius.sm, '4px');
    assert.equal(themeExtend.borderRadius.md, '6px');
    assert.equal(themeExtend.borderRadius.lg, '8px');
    assert.equal(themeExtend.borderRadius.xl, '12px');
  });

  it('BaseLayout.astro includes Google Fonts and no emojis', () => {
    const baseLayoutPath = path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro');
    const content = fs.readFileSync(baseLayoutPath, 'utf-8');

    // Google Fonts link
    assert.ok(content.includes('family=IBM+Plex+Mono'));
    assert.ok(content.includes('family=IBM+Plex+Sans'));
    assert.ok(content.includes('family=Newsreader'));

    // Architectural theme elements
    assert.ok(!content.includes('<html lang="en" class="dark">'), 'Light archival theme should not force class="dark"');
    assert.ok(content.includes('bg-canvas'));
    assert.ok(content.includes('border-hairline'));

    // Emoji check regex
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;
    assert.ok(!emojiRegex.test(content), 'BaseLayout.astro should not contain emojis');
  });

  it('LiveClusterStats.astro includes no emojis and uses hairline borders', () => {
    const statsPath = path.join(siteDir, 'src', 'components', 'LiveClusterStats.astro');
    const content = fs.readFileSync(statsPath, 'utf-8');

    assert.ok(content.includes('border-hairline'));
    assert.ok(content.includes('bg-surface'));

    // Emoji check regex
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;
    assert.ok(!emojiRegex.test(content), 'LiveClusterStats.astro should not contain emojis');
  });

  it('BaseLayout.astro includes responsive mobile nav, active route state, skip link, favicon, CSS token, and family link', () => {
    const baseLayoutPath = path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro');
    const content = fs.readFileSync(baseLayoutPath, 'utf-8');
    const faviconPath = path.join(siteDir, 'public', 'favicon.svg');

    assert.ok(fs.existsSync(faviconPath), 'site/public/favicon.svg exists');
    assert.ok(content.includes('favicon.svg'), 'BaseLayout.astro links favicon.svg');
    assert.ok(content.includes('--canvas: #f6f8fb;'), 'BaseLayout.astro defines --canvas CSS token');
    assert.ok(content.includes('--blueprint-light: #2563eb;'), 'BaseLayout.astro defines --blueprint-light CSS token');
    assert.ok(content.includes('--frontier: #4338ca;'), 'BaseLayout.astro defines --frontier CSS token');
    assert.ok(content.includes("title.includes('| Shape Packing')"), 'BaseLayout.astro deduplicates title suffix');
    assert.ok(content.includes('var(--blueprint-light)'), ':focus-visible uses var(--blueprint-light)');
    assert.ok(!content.includes('v2.4'), 'Header removes arbitrary v2.4 badge clutter');

    assert.ok(content.includes('id="mobile-nav-toggle"'), 'BaseLayout.astro should include mobile-nav-toggle button');
    assert.ok(content.includes('id="mobile-nav"'), 'BaseLayout.astro should include mobile-nav drawer');
    const mobileNavStart = content.indexOf('id="mobile-nav"');
    const mobileNavEnd = content.indexOf('</nav>', mobileNavStart);
    const mobileNavBlock = content.slice(mobileNavStart, mobileNavEnd);
    assert.ok(mobileNavBlock.includes('Contribute'), 'Mobile nav standardizes Contribute label');
    assert.ok(!mobileNavBlock.includes('Volunteer Grid'), 'Mobile nav does not use mismatched Volunteer Grid label');

    assert.ok(content.includes('aria-current='), 'BaseLayout.astro should include aria-current on active route links');
    assert.ok(content.includes('href="#main-content"'), 'BaseLayout.astro should include skip-to-content link');
    assert.ok(content.includes('id="main-content"'), 'BaseLayout.astro should include id="main-content" on <main>');
    assert.ok(content.includes('/family'), 'BaseLayout.astro should include /family link in navigation');
  });

  it('LiveClusterStats.astro and index.astro include ARIA live region, tap targets, tighter_bounds, and hero tabpanel wiring', () => {
    const statsPath = path.join(siteDir, 'src', 'components', 'LiveClusterStats.astro');
    const statsContent = fs.readFileSync(statsPath, 'utf-8');
    assert.ok(statsContent.includes('id="cluster-status-text" aria-live="polite"'), 'cluster-status-text has aria-live="polite"');
    assert.ok(statsContent.includes('min-h-[24px] inline-flex items-center'), 'Header links enforce 24px min tap height');
    assert.ok(statsContent.includes('res.data.tighter_bounds'), 'Displays live tighter_bounds when present');
    assert.ok(statsContent.includes('familiesCount = 199'), 'Defaults familiesCount to 199');
    assert.ok(statsContent.includes('problemsCount = 19755'), 'Defaults problemsCount to 19755');
    assert.ok(statsContent.includes('stat-first-solves'), 'Displays first solves alongside tighter bounds');
    assert.ok(statsContent.includes('Coordinator Live'), 'Labels attempts source as Coordinator Live');
    assert.ok(statsContent.includes('Historical Slurm'), 'Labels snapshot attempts source as Historical Slurm');
    assert.ok(statsContent.includes('aria-hidden="true"'), 'Marks status dot decorative with aria-hidden');
    assert.ok(!statsContent.includes('rounded-full'), 'Enforces 3-tier radius without rounded-full');
    assert.ok(
      statsContent.includes('New coordinator bests (incl. first solves)'),
      'Clarifies Records Broken subtitle'
    );

    const indexPath = path.join(siteDir, 'src', 'pages', 'index.astro');
    const indexContent = fs.readFileSync(indexPath, 'utf-8');
    assert.ok(indexContent.includes('aria-controls="hero-plate-panel"'), 'Hero tabs wire aria-controls="hero-plate-panel"');
    assert.ok(
      indexContent.includes('id="hero-plate-panel" role="tabpanel"'),
      'Hero plate container exposes id="hero-plate-panel" and role="tabpanel"'
    );
    assert.ok(indexContent.includes('/results?tab=priority'), 'Explore Queue links to ?tab=priority');
    assert.ok(indexContent.includes('/results?tab=NEW_BEST'), 'View All Bounds links to ?tab=NEW_BEST');
    assert.ok(indexContent.includes('/api/v1/results/live'), 'Home refreshes Promising Open Targets live');

    const recentPath = path.join(siteDir, 'src', 'components', 'RecentlyUpdated.astro');
    const recentContent = fs.readFileSync(recentPath, 'utf-8');
    assert.ok(recentContent.includes('UTC'), 'RecentlyUpdated displays full UTC date and time');
    assert.ok(recentContent.includes('is_current_record'), 'RecentlyUpdated badges current records');
    assert.ok(recentContent.includes('isSafeHttpUrl'), 'RecentlyUpdated validates source_url safely');

    const canvasPath = path.join(siteDir, 'src', 'components', 'LivePackingCanvas.astro');
    const canvasContent = fs.readFileSync(canvasPath, 'utf-8');
    assert.ok(canvasContent.includes('#1d4ed8'), 'LivePackingCanvas uses Option A blueprint stroke');
    assert.ok(canvasContent.includes('#475569'), 'LivePackingCanvas uses Option A ink-secondary text');
    assert.ok(!canvasContent.includes('#38bdf8'), 'LivePackingCanvas removes neon #38bdf8 stroke');
    assert.ok(!canvasContent.includes('#94a3b8'), 'LivePackingCanvas removes low-contrast #94a3b8 text');
  });
});
