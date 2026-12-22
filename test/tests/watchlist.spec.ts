import { expect, openApp, resetState, test, trade } from './helpers';

test.beforeEach(({ request }) => resetState(request));

test('adds a ticker, streams its price, and removes it', async ({ page }) => {
  await openApp(page);

  await page.getByTestId('watchlist-add-input').fill('pypl');
  await page.getByTestId('watchlist-add-button').click();
  await expect(page.getByTestId('watchlist-row-PYPL')).toBeVisible();
  await expect(page.getByTestId('watchlist-price-PYPL')).toHaveText(/\d+\.\d{2}/);

  await page.reload();
  await expect(page.getByTestId('watchlist-row-PYPL')).toBeVisible();

  await page.getByTestId('watchlist-remove-PYPL').click();
  await expect(page.getByTestId('watchlist-row-PYPL')).toHaveCount(0);

  await openApp(page);
  await expect(page.getByTestId('watchlist-row-PYPL')).toHaveCount(0);
});

test('a held ticker keeps its live price after leaving the watchlist', async ({ page, request }) => {
  await trade(request, 'TSLA', 'buy', 2);
  await openApp(page);

  await page.getByTestId('watchlist-remove-TSLA').click();
  await expect(page.getByTestId('watchlist-row-TSLA')).toHaveCount(0);

  const row = page.getByTestId('position-row-TSLA');
  const before = await row.innerText();
  await expect.poll(() => row.innerText()).not.toBe(before);
});

test.describe('errors', () => {
  test.use({ expectHttp400: true });

  test('rejects an invalid ticker', async ({ page }) => {
    await openApp(page);
    const rows = page.locator('[data-testid^="watchlist-row-"]');
    await expect(rows).toHaveCount(10);

    await page.getByTestId('watchlist-add-input').fill('BAD1');
    await page.getByTestId('watchlist-add-button').click();
    await expect(page.getByTestId('watchlist-error')).toHaveText(/\S/);
    await expect(rows).toHaveCount(10);
  });
});
