import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { tick } from "@/test/fixtures";
import { FlashPrice } from "./FlashPrice";

it("flashes by direction and restarts on every tick", () => {
  const { rerender } = render(<FlashPrice update={tick("AAPL", 190, { timestamp: 1 })} />);
  expect(screen.getByText("$190.00").className).not.toContain("flash");

  rerender(<FlashPrice update={tick("AAPL", 191, { timestamp: 2, direction: "up" })} />);
  const first = screen.getByText("$191.00");
  expect(first).toHaveClass("animate-flash-up");

  rerender(<FlashPrice update={tick("AAPL", 192, { timestamp: 3, direction: "up" })} />);
  expect(screen.getByText("$192.00")).not.toBe(first);

  rerender(<FlashPrice update={tick("AAPL", 189, { timestamp: 4, direction: "down" })} />);
  expect(screen.getByText("$189.00")).toHaveClass("animate-flash-down");
});

it("shows a placeholder until a price arrives", () => {
  render(<FlashPrice fallback={null} />);
  expect(screen.getByText("--")).toBeInTheDocument();
});
