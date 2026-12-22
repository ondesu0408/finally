import { DEFAULT_TICKERS, expect, numberIn, openApp, test } from './helpers';

// Runs first (files run in alphabetical order): it asserts the untouched seed data.

test('fresh start shows the default watchlist and $10,000', async ({ page }) => {
  await openApp(page);

  await expect(page.getByTestId('cash-balance')).toContainText('$10,000.00');
  await expect(page.getByTestId('total-value')).toContainText('$10,000.00');
  await expect(page.locator('[data-testid^="watchlist-row-"]')).toHaveCount(DEFAULT_TICKERS.length);
  for (const ticker of DEFAULT_TICKERS) {
    await expect(page.getByTestId(`watchlist-price-${ticker}`)).toHaveText(/\d+\.\d{2}/);
    await expect(page.getByTestId(`watchlist-change-${ticker}`)).toHaveText(/\d+\.\d+\s*%/);
  }
  await expect(page.getByTestId('heatmap-empty')).toBeVisible();
  await expect(page.getByTestId('chat-input')).toBeVisible();
});

test('prices stream and sparklines render', async ({ page }) => {
  await openApp(page);

  const price = page.getByTestId('watchlist-price-AAPL');
  const first = await numberIn(price);
  await expect.poll(() => numberIn(price)).not.toBe(first);
  await expect(page.getByTestId('watchlist-row-AAPL').locator('canvas').first()).toBeVisible();
});

test('clicking a ticker selects it in the main chart and the trade bar', async ({ page }) => {
  await openApp(page);

  await page.getByTestId('watchlist-row-NVDA').click();
  await expect(page.getByTestId('main-chart')).toHaveAttribute('data-ticker', 'NVDA');
  await expect(page.getByTestId('main-chart').locator('canvas').first()).toBeVisible();
  await expect(page.getByTestId('trade-ticker')).toHaveValue('NVDA');
});
