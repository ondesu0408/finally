const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const signedUsd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  signDisplay: "exceptZero",
});
const signedNumber = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});
const quantity = new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 });

export const formatMoney = (value: number) => usd.format(value);
export const formatSignedMoney = (value: number) => signedUsd.format(value);
export const formatPercent = (value: number) => `${signedNumber.format(value)}%`;
export const formatQuantity = (value: number) => quantity.format(value);

export type Trend = "profit" | "loss" | "flat";

/** Sign of a value once rounded to the two decimals that are shown. */
export function trendOf(value: number): Trend {
  if (value >= 0.005) return "profit";
  if (value <= -0.005) return "loss";
  return "flat";
}

export const trendText: Record<Trend, string> = {
  profit: "text-up",
  loss: "text-down",
  flat: "text-muted",
};
