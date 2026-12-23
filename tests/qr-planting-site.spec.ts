import { test, expect } from '@playwright/test';

/**
 * Tree planting site vs cacao origin on the QR page (Kirsten, 2026-12-23).
 *
 * lineage.farm/state is where the bag's CACAO was grown; lineage.planting_site
 * (lineage-assets#50) is where the TREE was planted. The page must label them
 * separately so the map never contradicts the farm shown above it.
 * The manifest fetch is stubbed, so this runs against any PLAYWRIGHT_BASE_URL.
 */

const BASE_MANIFEST = {
  "qr_id": "2024PF_20250505_28",
  "asset_type": "tree",
  "schema_version": "v0",
  "minted_at": "2025-05-05",
  "status": "ASSIGNED_TO_TREE",
  "current_holder": null,
  "tree_guardian_name": "Kiki's Cocoa",
  "events": [
    {
      "type": "minted",
      "at": "2025-05-05",
      "by": "",
      "notes": "QR generated and registered on Agroverse QR codes sheet"
    },
    {
      "type": "planted",
      "at": "2026-09-03",
      "by": "",
      "notes": "Tree planted in the field"
    }
  ],
  "scan_target": "https://truesight.me/qr/?id=2024PF_20250505_28",
  "qr_image_url": "https://raw.githubusercontent.com/TrueSightDAO/lineage-assets/main/pngs/2024PF_20250505_28.png",
  "current_landing_page": "https://agroverse.shop/shipments/agl4",
  "lineage": {
    "farm": "Oscar Farm",
    "state": "Bahia",
    "country": "Brazil",
    "harvest_year": "2024",
    "sku": "Ceremonial Cacao Kraft Pouch - 20250219006 + Cacao Mass Bar CP340992761BR  San Francisco",
    "planted_at": "2026-09-03",
    "latitude": "-3.094517",
    "longitude": "-52.094956",
    "seedling_photo_url": "https://raw.githubusercontent.com/TrueSightDAO/sunmint/main/images/20260902_bomsucesso_tree03.jpg",
    "location_text": "https://github.com/TrueSightDAO/tokenomics/tree/main/python_scripts/agroverse_qr_code_generator/package_qr_codes/compiled_Oscar_Farm_2024PF_20250505_28.png",
    "linked_tree": "Edgar_20260903083528_005"
  }
};

function withSite(site: object | null) {
  const m = JSON.parse(JSON.stringify(BASE_MANIFEST));
  if (site) m.lineage.planting_site = site;
  return m;
}

async function open(page, manifest) {
  await page.route('**/lineage-assets/main/qrs/*.json*', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(manifest) })
  );
  await page.goto('/qr/?id=2024PF_20250505_28', { waitUntil: 'domcontentloaded', timeout: 45_000 });
  await expect(page.locator('.qr-lineage-grid')).toBeVisible({ timeout: 20_000 });
}

function cell(page, label: string) {
  return page.locator('.qr-lineage-cell', { has: page.locator('.label', { hasText: new RegExp('^' + label + '$') }) }).locator('.value');
}

test('with a planting site: tree place and cacao origin are separate', async ({ page }) => {
  await open(page, withSite({ plot_id: 'PL-002', farm: 'Fazenda Bom Sucesso', region: 'Altamira, Para' }));
  await expect(cell(page, 'Tree planted at')).toHaveText('Fazenda Bom Sucesso');
  await expect(cell(page, 'Region')).toHaveText('Altamira, Para, Brazil');
  await expect(cell(page, 'Cacao from')).toHaveText('Oscar Farm, Bahia, Brazil');
  await expect(cell(page, 'Farm')).toHaveCount(0);
  await expect(cell(page, 'State')).toHaveCount(0);
  // location_text is a GitHub link to the QR image, not a place: hidden.
  await expect(cell(page, 'Location')).toHaveCount(0);
  await expect(page.locator('.qr-related-link .label', { hasText: 'Cacao farm profile' })).toBeVisible();
});

test('without a planting site: the old Farm/State/Country cells remain', async ({ page }) => {
  await open(page, withSite(null));
  await expect(cell(page, 'Farm')).toHaveText('Oscar Farm');
  await expect(cell(page, 'State')).toHaveText('Bahia');
  await expect(cell(page, 'Tree planted at')).toHaveCount(0);
  await expect(page.locator('.qr-related-link .label', { hasText: /^Farm profile$/ })).toBeVisible();
});
