import { expect, openApp, resetState, test, trade, tradeInUi } from './helpers';

test.beforeEach(({ request }) => resetState(request));

test('heatmap sizes tiles by weight and colors them by P&L', async ({ page, request }) => {
  await trade(request, 'AAPL', 'buy', 2);
  await trade(request, 'MSFT', 'buy', 10);
  await openApp(page);

  const small = page.getByTestId('heatmap-tile-AAPL');
  const large = page.getByTestId('heatmap-tile-MSFT');
  await expect(small).toBeVisible();
  await expect(large).toBeVisible();
  await expect(page.getByTestId('heatmap-empty')).toHaveCount(0);

  const area = async (tile: typeof small) => {
    const box = (await tile.boundingBox())!;
    return box.width * box.height;
  };
  expect(await area(large)).toBeGreaterThan(await area(small));

  // Attribute and color are read together, since prices keep moving. Retried until P&L is non-flat.
  await expect(async () => {
    const { pnl, red, green } = await large.evaluate((tile) => {
      const context = document.createElement('canvas').getContext('2d')!;
      context.fillStyle = getComputedStyle(tile).backgroundColor;
      context.fillRect(0, 0, 1, 1);
      const [red, green] = context.getImageData(0, 0, 1, 1).data;
      return { pnl: (tile as HTMLElement).dataset.pnl, red, green };
    });
    expect(['profit', 'loss']).toContain(pnl);
    if (pnl === 'profit') expect(green).toBeGreaterThan(red);
    else expect(red).toBeGreaterThan(green);
  }).toPass({ timeout: 15_000 });
});

test('P&L chart gains a data point after a trade', async ({ page }) => {
  await openApp(page);
  const chart = page.getByTestId('pnl-chart');
  const points = async () => Number(await chart.getAttribute('data-points'));

  await tradeInUi(page, 'AAPL', 'buy', 1);
  await expect.poll(points).toBeGreaterThan(0);
  const before = await points();

  await tradeInUi(page, 'AAPL', 'buy', 1);
  await expect.poll(points).toBeGreaterThan(before);
  await expect(chart.locator('canvas').first()).toBeVisible();
});
