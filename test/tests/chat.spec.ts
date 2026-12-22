import type { Page } from '@playwright/test';
import { expect, expectNumber, holdRequests, openApp, resetState, test, trade } from './helpers';

test.beforeEach(({ request }) => resetState(request));

/** Sends a message and waits for its reply. Earlier tests' messages stay in the history. */
async function send(page: Page, text: string) {
  const replies = page.getByTestId('chat-message-assistant');
  const history = await (await page.request.get('/api/chat/history')).json();
  const count = history.filter((message: { role: string }) => message.role === 'assistant').length;
  await expect(replies).toHaveCount(count);

  await page.getByTestId('chat-input').fill(text);
  await page.getByTestId('chat-send').click();
  await expect(page.getByTestId('chat-message-user').last()).toContainText(text);
  await expect(replies).toHaveCount(count + 1);
  return replies.last();
}

const lastAction = (page: Page) => page.getByTestId('chat-action').last();

test('answers a plain message', async ({ page }) => {
  await openApp(page);
  const reply = await send(page, 'Hello there');
  await expect(reply).toContainText("Hello! I'm FinAlly, your AI trading assistant.");
  await expect(page.getByTestId('chat-input')).toHaveValue('');
});

test('buy executes a trade and confirms it inline', async ({ page }) => {
  await openApp(page);
  const reply = await send(page, 'Please buy some Apple');
  await expect(reply).toContainText('Buying 1 share of AAPL.');
  await expect(lastAction(page)).toHaveAttribute('data-status', 'ok');
  await expect(lastAction(page)).toContainText('AAPL');
  await expectNumber(page.getByTestId('position-qty-AAPL'), 1);
});

test('sell executes a trade and confirms it inline', async ({ page, request }) => {
  await trade(request, 'AAPL', 'buy', 3);
  await openApp(page);
  const reply = await send(page, 'Sell one');
  await expect(reply).toContainText('Selling 1 share of AAPL.');
  await expect(lastAction(page)).toHaveAttribute('data-status', 'ok');
  await expectNumber(page.getByTestId('position-qty-AAPL'), 2);
});

test('a failed action is shown as an error', async ({ page }) => {
  await openApp(page);
  await send(page, 'Sell one');
  await expect(lastAction(page)).toHaveAttribute('data-status', 'error');
  await expect(lastAction(page)).toContainText('AAPL');
  await expect(page.getByTestId('position-row-AAPL')).toHaveCount(0);
});

test('watch adds a ticker to the watchlist', async ({ page }) => {
  await openApp(page);
  const reply = await send(page, 'Watch PayPal');
  await expect(reply).toContainText('Adding PYPL to your watchlist.');
  await expect(lastAction(page)).toHaveAttribute('data-status', 'ok');
  await expect(lastAction(page)).toContainText('PYPL');
  await expect(page.getByTestId('watchlist-price-PYPL')).toHaveText(/\d+\.\d{2}/);
});

test('history, including actions, is restored after a reload', async ({ page }) => {
  await openApp(page);
  const text = `Buy after reload ${Date.now()}`;
  await send(page, text);
  await expect(lastAction(page)).toHaveAttribute('data-status', 'ok');
  const replies = await page.getByTestId('chat-message-assistant').count();

  await page.reload();
  await expect(page.getByTestId('chat-message-user').last()).toContainText(text);
  await expect(page.getByTestId('chat-message-assistant')).toHaveCount(replies);
  await expect(page.getByTestId('chat-message-assistant').last()).toContainText('Buying 1 share of AAPL.');
  await expect(lastAction(page)).toHaveAttribute('data-status', 'ok');
});

test('shows a loading indicator until the reply arrives', async ({ page }) => {
  const release = await holdRequests(page, '**/api/chat');
  await openApp(page);

  await page.getByTestId('chat-input').fill('Hello');
  await page.getByTestId('chat-send').click();
  await expect(page.getByTestId('chat-loading')).toBeVisible();
  release();
  await expect(page.getByTestId('chat-loading')).toBeHidden();
  await expect(page.getByTestId('chat-message-assistant').last()).toContainText("I'm FinAlly");
});

test('the panel collapses and expands', async ({ page }) => {
  await openApp(page);
  await page.getByTestId('chat-toggle').click();
  await expect(page.getByTestId('chat-input')).toBeHidden();
  await page.getByTestId('chat-toggle').click();
  await expect(page.getByTestId('chat-input')).toBeVisible();
});

test('a message sent before the history loads joins the older messages', async ({ page, request }) => {
  const older = `Hello older ${Date.now()}`;
  expect((await request.post('/api/chat', { data: { message: older } })).ok()).toBe(true);
  const release = await holdRequests(page, '**/api/chat/history');
  await openApp(page);
  const text = `Hello early ${Date.now()}`;
  await page.getByTestId('chat-input').fill(text);
  await page.getByTestId('chat-send').click();

  const historyLoaded = page.waitForResponse('**/api/chat/history');
  release();
  await (await historyLoaded).finished();
  await expect(page.getByTestId('chat-message-assistant').last()).toContainText("I'm FinAlly");
  await expect(page.getByTestId('chat-message-user').filter({ hasText: text })).toHaveCount(1);
  await expect(page.getByTestId('chat-message-user').filter({ hasText: older })).toHaveCount(1);
});
