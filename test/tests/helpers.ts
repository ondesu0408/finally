import { test as base, expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';

export { expect };

export const DEFAULT_TICKERS = ['AAPL', 'GOOGL', 'MSFT', 'AMZN', 'TSLA', 'NVDA', 'META', 'JPM', 'V', 'NFLX'];

export type Trade = { ticker: string; side: string; quantity: number; price: number };
export type Portfolio = {
  cash_balance: number;
  total_value: number;
  positions: { ticker: string; quantity: number }[];
};

/**
 * Fails any test whose page logs an uncaught exception or a console error.
 * Chromium itself logs every 4xx response, so tests that provoke a 400 set `expectHttp400`.
 */
export const test = base.extend<{ expectHttp400: boolean; consoleGuard: void }>({
  expectHttp400: [false, { option: true }],
  consoleGuard: [
    async ({ page, expectHttp400 }, use) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(`pageerror: ${error.message}`));
      page.on('console', (message) => {
        if (message.type() !== 'error') return;
        if (expectHttp400 && /status of 400/.test(message.text())) return;
        errors.push(`${message.text()} (${message.location().url})`);
      });
      await use();
      expect(errors, 'browser console errors').toEqual([]);
    },
    { auto: true },
  ],
});

/** Closes all positions and restores the default watchlist, whatever earlier tests left behind. */
export async function resetState(request: APIRequestContext) {
  for (const { ticker, quantity } of (await getPortfolio(request)).positions) {
    await trade(request, ticker, 'sell', quantity);
  }
  const response = await request.get('/api/watchlist');
  const current = ((await response.json()) as { ticker: string }[]).map((row) => row.ticker);
  for (const ticker of current.filter((t) => !DEFAULT_TICKERS.includes(t))) {
    expect((await request.delete(`/api/watchlist/${ticker}`)).ok()).toBe(true);
  }
  for (const ticker of DEFAULT_TICKERS.filter((t) => !current.includes(t))) {
    expect((await request.post('/api/watchlist', { data: { ticker } })).ok()).toBe(true);
  }
}

export async function getPortfolio(request: APIRequestContext): Promise<Portfolio> {
  const response = await request.get('/api/portfolio');
  expect(response.ok()).toBe(true);
  return response.json();
}

/** Trades through the API, for test setup. */
export async function trade(request: APIRequestContext, ticker: string, side: 'buy' | 'sell', quantity: number) {
  const response = await request.post('/api/portfolio/trade', { data: { ticker, side, quantity } });
  expect(response.ok(), await response.text()).toBe(true);
}

/** Opens the app and waits until prices are streaming. */
export async function openApp(page: Page) {
  await page.goto('/');
  await expect(page.getByTestId('connection-status')).toHaveAttribute('data-status', 'connected');
  await expect(page.getByTestId('watchlist-price-AAPL')).toHaveText(/\d+\.\d{2}/);
}

/** Trades through the trade bar and returns the API response. */
export async function tradeInUi(page: Page, ticker: string, side: 'buy' | 'sell', quantity: number) {
  await page.getByTestId('trade-ticker').fill(ticker);
  await page.getByTestId('trade-quantity').fill(String(quantity));
  const responsePromise = page.waitForResponse('**/api/portfolio/trade');
  await page.getByTestId(`trade-${side}`).click();
  const response = await responsePromise;
  return { status: response.status(), body: (await response.json()) as { trade: Trade; portfolio: Portfolio; detail?: string } };
}

/** The first number shown in an element, ignoring currency symbols and thousands separators. */
export async function numberIn(locator: Locator): Promise<number> {
  const match = (await locator.innerText()).match(/\d[\d,]*(\.\d+)?/);
  return match ? Number(match[0].replaceAll(',', '')) : NaN;
}

export async function expectNumber(locator: Locator, expected: number) {
  await expect.poll(() => numberIn(locator)).toBeCloseTo(expected, 2);
}

/** Holds back requests to `url` until the returned function is called. */
export async function holdRequests(page: Page, url: string): Promise<() => void> {
  let release!: () => void;
  const released = new Promise<void>((resolve) => (release = resolve));
  await page.route(url, async (route) => {
    await released;
    await route.continue();
  });
  return release;
}
