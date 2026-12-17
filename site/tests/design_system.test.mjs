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
    
    // Check colors
    assert.equal(themeExtend.colors.canvas, '#f7f6f2');
    assert.equal(themeExtend.colors.surface.DEFAULT, '#ffffff');
    assert.equal(themeExtend.colors.surface.elevated, '#efede7');
    assert.equal(themeExtend.colors.surface.hover, '#e6e3db');
    assert.equal(themeExtend.colors.ink.DEFAULT, '#111315');
    assert.equal(themeExtend.colors.blueprint.DEFAULT, '#1d4ed8');
    assert.equal(themeExtend.colors.cadmium.DEFAULT, '#b45309');
    assert.equal(themeExtend.colors.verify.DEFAULT, '#047857');
    assert.equal(themeExtend.colors.hairline, 'rgba(17, 19, 21, 0.12)');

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
    assert.ok(content.includes('--blueprint-light: #1d4ed8;'), 'BaseLayout.astro defines --blueprint-light CSS token');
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
  });
});
