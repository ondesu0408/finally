import { expect, expectNumber, getPortfolio, holdRequests, openApp, resetState, test, trade, tradeInUi } from './helpers';

test.beforeEach(({ request }) => resetState(request));

test('buying decreases cash and opens a position', async ({ page, request }) => {
  const before = await getPortfolio(request);
  await openApp(page);
  await expectNumber(page.getByTestId('cash-balance'), before.cash_balance);

  const { status, body } = await tradeInUi(page, 'AAPL', 'buy', 5);
  expect(status).toBe(200);
  expect(body.trade).toMatchObject({ ticker: 'AAPL', side: 'buy', quantity: 5 });

  expect(body.portfolio.cash_balance).toBeCloseTo(before.cash_balance - 5 * body.trade.price, 1);
  await expectNumber(page.getByTestId('cash-balance'), body.portfolio.cash_balance);
  await expect(page.getByTestId('position-row-AAPL')).toBeVisible();
  await expectNumber(page.getByTestId('position-qty-AAPL'), 5);
  await expect(page.getByTestId('trade-error')).toBeHidden();
});

test('selling part reduces the position, selling the rest removes it', async ({ page, request }) => {
  await trade(request, 'MSFT', 'buy', 4);
  const before = await getPortfolio(request);
  await openApp(page);
  await expectNumber(page.getByTestId('position-qty-MSFT'), 4);

  const partial = await tradeInUi(page, 'MSFT', 'sell', 1.5);
  expect(partial.body.portfolio.cash_balance).toBeCloseTo(before.cash_balance + 1.5 * partial.body.trade.price, 1);
  await expectNumber(page.getByTestId('cash-balance'), partial.body.portfolio.cash_balance);
  await expectNumber(page.getByTestId('position-qty-MSFT'), 2.5);

  const rest = await tradeInUi(page, 'MSFT', 'sell', 2.5);
  expect(rest.status).toBe(200);
  await expectNumber(page.getByTestId('cash-balance'), rest.body.portfolio.cash_balance);
  await expect(page.getByTestId('position-row-MSFT')).toHaveCount(0);
});

test('a ticker typed before the watchlist loads is not overwritten', async ({ page }) => {
  const release = await holdRequests(page, '**/api/watchlist');
  await page.goto('/');
  await expect(page.getByTestId('connection-status')).toHaveAttribute('data-status', 'connected');
  await page.getByTestId('trade-ticker').fill('MSFT');

  release();
  await expect(page.getByTestId('watchlist-row-AAPL')).toBeVisible();
  await expect(page.getByTestId('trade-ticker')).toHaveValue('MSFT');
});

test.describe('errors', () => {
  test.use({ expectHttp400: true });

  for (const { name, ticker, side, quantity } of [
    { name: 'insufficient cash', ticker: 'AAPL', side: 'buy', quantity: 100000 },
    { name: 'insufficient shares', ticker: 'AAPL', side: 'sell', quantity: 1 },
    { name: 'a ticker without a price', ticker: 'ZZZZ', side: 'buy', quantity: 1 },
  ] as const) {
    test(`shows the API error for ${name}`, async ({ page, request }) => {
      const before = await getPortfolio(request);
      await openApp(page);

      const { status, body } = await tradeInUi(page, ticker, side, quantity);
      expect(status).toBe(400);
      expect(body.detail).toBeTruthy();
      await expect(page.getByTestId('trade-error')).toContainText(body.detail!);
      expect((await getPortfolio(request)).cash_balance).toBe(before.cash_balance);
      await expect(page.getByTestId(`position-row-${ticker}`)).toHaveCount(0);
    });
  }
});
