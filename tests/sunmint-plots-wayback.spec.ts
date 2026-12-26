import { test, expect } from '@playwright/test';

/**
 * Plot explorer "Archive pictures" section (sunmint/plots/).
 *
 * The section reads /sunmint/plots/wayback.json (built by
 * scripts/build_wayback_index.py) and draws every dated Esri Wayback
 * capture of the opened plot, oldest first, with the plot boundary on top.
 */

// Dona Rosa: small plot with 4 dated captures (2002 -> 2026) at index build time.
const PLOT_ID = 'DR-P1';

test.describe('SunMint plots: archive pictures', () => {
  test('a deep-linked plot shows its dated archive pictures, oldest first', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(String(err)));

    await page.goto(`/sunmint/plots/?plot=${PLOT_ID}`, { waitUntil: 'domcontentloaded', timeout: 45_000 });

    const sec = page.locator('.dsec', { has: page.locator('h3', { hasText: 'Archive pictures' }) });
    await expect(sec).toBeVisible({ timeout: 30_000 });
    const cards = sec.locator('figure.wbcard');
    await expect.poll(() => cards.count(), { timeout: 30_000 }).toBeGreaterThan(1);

    // Each card draws Wayback tiles plus the plot outline.
    const first = cards.first();
    await expect(first.locator('svg image').first()).toHaveAttribute('href', /wayback\.maptiles\.arcgis\.com/);
    await expect(first.locator('svg polygon')).toHaveCount(1);

    // Oldest first: caption years never decrease.
    const years = (await sec.locator('figcaption').allInnerTexts())
      .map((t) => parseInt((/(\d{4})/.exec(t) || ['', '0'])[1], 10));
    expect(years.length).toBeGreaterThan(1);
    expect([...years].sort((a, b) => a - b)).toEqual(years);

    // Tap to enlarge toggles the card.
    await first.click();
    await expect(first).toHaveClass(/big/);

    expect(pageErrors).toEqual([]);
  });
});
