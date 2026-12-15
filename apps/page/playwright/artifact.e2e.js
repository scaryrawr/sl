import { readFile } from 'node:fs/promises';

import { expect, test } from '@playwright/test';

test('self-contained PR preview animates in an opaque sandbox without network access', async ({ page }) => {
  const html = await readFile(new URL('../lib/site-preview.html', import.meta.url), 'utf8');
  const requests = [];

  await page.route('**/*', async (route) => {
    requests.push(route.request().url());
    await route.abort();
  });
  await page.setContent('<iframe title="PR preview" sandbox="allow-scripts" width="1280" height="900"></iframe>');
  await page.locator('iframe').evaluate((frame, content) => {
    frame.srcdoc = content;
  }, html);

  const preview = page.frameLocator('iframe');

  await preview.getByRole('button', { name: 'Start interactive preview' }).click();
  await expect(preview.getByRole('status')).toHaveText('Preview ready: JavaScript and WebAssembly loaded.');
  await expect(preview.locator('#train-type-select')).toHaveValue('d51');

  const terminal = preview.getByRole('img', { name: 'Animated ASCII art train moving across terminal screen' }).first();
  const frames = new Set();
  let locomotiveVisible = false;

  await expect
    .poll(
      async () => {
        const text = await terminal.textContent();

        frames.add(text);
        locomotiveVisible ||= text.includes('_D _|');

        return locomotiveVisible && frames.size > 20;
      },
      { timeout: 30_000, intervals: [100] }
    )
    .toBe(true);

  await preview.locator('#train-type-select').selectOption('logo');
  await expect(preview.locator('#train-type-select')).toHaveValue('logo');
  await expect(terminal).toContainText('|+-+ |', { timeout: 30_000 });
  expect(requests).toEqual([]);
});
