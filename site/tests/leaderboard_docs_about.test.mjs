import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Leaderboard, Docs Hub & About Pages (Task 7)', () => {
  const leaderboardPagePath = path.join(siteDir, 'src', 'pages', 'leaderboard.astro');
  const leaderboardTablePath = path.join(siteDir, 'src', 'components', 'LeaderboardTable.astro');
  const docsPagePath = path.join(siteDir, 'src', 'pages', 'docs.astro');
  const docSlugPagePath = path.join(siteDir, 'src', 'pages', 'docs', '[...slug].astro');
  const aboutPagePath = path.join(siteDir, 'src', 'pages', 'about.astro');

  const task7Files = [
    leaderboardPagePath,
    leaderboardTablePath,
    docsPagePath,
    docSlugPagePath,
    aboutPagePath,
  ];

  it('leaderboard.astro includes clean editorial header and live cluster telemetry', () => {
    const content = fs.readFileSync(leaderboardPagePath, 'utf-8');

    assert.ok(content.includes('Volunteer Leaderboard'), 'Includes Volunteer Leaderboard heading');

    // LiveClusterStats component
    assert.ok(content.includes('<LiveClusterStats'), 'Mounts LiveClusterStats component');
    assert.ok(content.includes('familiesCount={summary.total_families}'), 'Passes dynamic familiesCount to LiveClusterStats');
    assert.ok(content.includes('problemsCount={summary.total_problems}'), 'Passes dynamic problemsCount to LiveClusterStats');
    assert.ok(content.includes('<LeaderboardTable'), 'Mounts LeaderboardTable component');

    // No animate-pulse
    assert.ok(!content.includes('animate-pulse'), 'No animate-pulse in leaderboard header');
  });

  it('LeaderboardTable.astro satisfies architectural plate aesthetic and high-contrast typography', () => {
    const content = fs.readFileSync(leaderboardTablePath, 'utf-8');

    // Table container
    assert.ok(
      content.includes('bg-surface') && content.includes('border-hairline'),
      'Table container uses bg-surface and border-hairline'
    );

    // Accessible column headers (6 columns: Rank, Contributor, Tighter Bounds, Total Verified, Attempts, Status)
    const thMatches = content.match(/<th\b[^>]*>/g) || [];
    assert.equal(thMatches.length, 6, 'Leaderboard table has 6 column headers');
    assert.ok(
      thMatches.every((th) => th.includes('scope="col"')),
      'Every <th> in LeaderboardTable.astro includes scope="col"'
    );

    // Honest labels and controls
    assert.ok(content.includes('>Contributors<'), 'Uses honest Contributors heading');
    assert.ok(content.includes('Tighter Bounds'), 'Includes Tighter Bounds column');
    assert.ok(content.includes('Total Verified'), 'Includes Total Verified column');
    assert.ok(content.includes('is_active === true'), 'Only lights online dot when is_active === true');
    assert.ok(content.includes('id="leaderboard-search"'), 'Includes search filter');
    assert.ok(content.includes('id="leaderboard-sort"'), 'Includes sort selector');
    assert.ok(content.includes('/contribute'), 'Includes /contribute CTA in empty/offline state');
    assert.ok(content.includes('/submit'), 'Includes /submit CTA in empty/offline state');
    assert.ok(!content.includes('rankLabels'), 'Removes dead rankLabels map');
    assert.ok(!content.includes('.innerHTML'), 'Avoids innerHTML assignment');

    // Refresh button
    assert.ok(
      content.includes('bg-surface hover:bg-surface-elevated text-ink border border-hairline'),
      'Refresh button uses archival light surface styling'
    );

    // Monospace columns
    assert.ok(content.includes('font-mono'), 'Uses font-mono');
    assert.ok(content.includes('w-2 h-2 rounded-sm bg-verify'), 'Volunteer indicator dot uses w-2 h-2 rounded-sm bg-verify');

    // Competition tie-ranking badges without medal emojis
    assert.ok(content.includes('`#${rank}`'), 'Renders clean competition tie-rank badges #1, #1, #3');
    assert.ok(!content.includes('(Gold)') && !content.includes('(Silver)') && !content.includes('(Bronze)'), 'No medal text');
    assert.ok(content.includes('id="leaderboard-client-filter"'), 'Includes AI Agent client filter');
    assert.ok(content.includes("'AGENT'"), 'Renders AGENT badge for agent client type');
  });

  it('results-index.json and ResultsTable forward verification_tier safely', () => {
    const apiTs = fs.readFileSync(path.join(siteDir, 'src', 'lib', 'api.ts'), 'utf-8');
    const idxTs = fs.readFileSync(path.join(siteDir, 'src', 'pages', 'results-index.json.ts'), 'utf-8');
    const filtersTs = fs.readFileSync(path.join(siteDir, 'src', 'lib', 'ui', 'results_filters.ts'), 'utf-8');
    assert.ok(apiTs.includes("'agent'"), 'api.ts includes agent ClientType');
    assert.ok(idxTs.includes('verification_tier: p.verification_tier ?? null'), 'results-index forwards verification_tier');
    assert.ok(filtersTs.includes('tierBadge.textContent = String(p.verification_tier)'), 'results_filters renders verification_tier via textContent');
  });

  it('docs.astro and docs/[...slug].astro implement technical documentation cards and high-contrast prose', () => {
    const docsContent = fs.readFileSync(docsPagePath, 'utf-8');

    // Technical docs card styling
    assert.ok(
      docsContent.includes('bg-surface') && docsContent.includes('border-hairline'),
      'Docs grid uses bg-surface and border-hairline'
    );
    assert.ok(
      docsContent.includes('font-mono text-[11px] uppercase tracking-wider text-blueprint'),
      'Category label uses clean monospace blueprint accent'
    );
    assert.ok(!docsContent.toLowerCase().includes('diataxis'), 'Zero mentions of Diataxis in docsContent');

    const slugContent = fs.readFileSync(docSlugPagePath, 'utf-8');

    // Breadcrumbs & sibling strip (F13)
    assert.ok(slugContent.includes('Docs') && slugContent.includes('/'), 'Includes breadcrumbs Docs / <Doc Title>');
    assert.ok(
      slugContent.includes('aria-label="Documentation guides"') &&
        slugContent.includes('allDocs.map') &&
        slugContent.includes("aria-current={isCurrent ? 'page' : undefined}"),
      'Includes horizontal sibling-doc strip with aria-current="page" on active guide'
    );

    // High-contrast light prose typography
    assert.ok(!slugContent.includes('prose-invert'), 'Light archival theme does not use prose-invert');
    assert.ok(slugContent.includes('prose-headings:font-display'), 'Prose headings use font-display');
    assert.ok(slugContent.includes('prose-code:font-mono'), 'Prose code uses font-mono');
    assert.ok(slugContent.includes('Back to Docs Hub'), 'Includes Back to Docs Hub link');
    assert.ok(slugContent.includes('prevDoc') && slugContent.includes('nextDoc'), 'Includes Previous/Next guide navigation (prevDoc / nextDoc)');
    assert.ok(!slugContent.toLowerCase().includes('diataxis'), 'Zero mentions of Diataxis in slugContent');
  });

  it('about.astro contains structured architectural plates for Purpose, Notice, and Platform Guide', () => {
    const content = fs.readFileSync(aboutPagePath, 'utf-8');

    // Project Purpose section
    assert.ok(
      content.includes('bg-surface') && content.includes('border-hairline'),
      'About sections use bg-surface and border-hairline'
    );
    assert.ok(content.includes('Project Purpose'), 'Includes Project Purpose heading');

    // References & Acknowledgments section
    assert.ok(content.includes('References &amp; Acknowledgments') || content.includes('References & Acknowledgments'), 'Includes References & Acknowledgments heading');
    assert.ok(content.includes('Erich Friedman'), 'Cites Erich Friedman');
    assert.ok(content.includes('Packomania'), 'Cites Packomania');
    assert.ok(!content.includes('internal workbench'), 'Removes stale internal workbench copy');

    // How to Use This Platform plate
    assert.ok(content.includes('How to Use This Platform'), 'Includes How to Use This Platform heading');
    assert.ok(content.includes('Results Explorer'), 'Covers Results Explorer');
    assert.ok(content.includes('Volunteer Contributor Grid'), 'Covers Volunteer Grid');
  });

  it('adheres strictly to the zero emoji constraint across all Task 7 files', () => {
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;

    for (const filePath of task7Files) {
      const content = fs.readFileSync(filePath, 'utf-8');
      const hasEmoji = emojiRegex.test(content);
      assert.strictEqual(
        hasEmoji,
        false,
        `File ${path.basename(filePath)} must contain zero emojis`
      );
    }
  });

  it('eradicates all em dashes across all Task 7 files', () => {
    const emDashRegex = /[\u2013\u2014]/;

    for (const filePath of task7Files) {
      const content = fs.readFileSync(filePath, 'utf-8');
      const hasEmDash = emDashRegex.test(content);
      assert.strictEqual(
        hasEmDash,
        false,
        `File ${path.basename(filePath)} must contain zero em/en dashes`
      );
    }
  });

  it('enforces 3-tier radius scale (rounded-md, rounded-lg, rounded-xl) with no rounded-2xl or rounded-full', () => {
    for (const filePath of task7Files) {
      const content = fs.readFileSync(filePath, 'utf-8');

      assert.strictEqual(
        content.includes('rounded-2xl'),
        false,
        `File ${path.basename(filePath)} must not use rounded-2xl`
      );
      assert.strictEqual(
        content.includes('rounded-full'),
        false,
        `File ${path.basename(filePath)} must not use rounded-full`
      );
      assert.strictEqual(
        content.includes('shadow-xl'),
        false,
        `File ${path.basename(filePath)} must not use shadow-xl`
      );
    }
  });
});
