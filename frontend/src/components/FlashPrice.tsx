import { formatMoney } from "@/lib/format";
import type { PriceUpdate } from "@/lib/types";

const flashClass = { up: "animate-flash-up", down: "animate-flash-down", flat: "" };

/**
 * A price that flashes green or red on each change. Keying by tick remounts the
 * span, which restarts the 500ms fade even when ticks arrive back to back.
 */
export function FlashPrice({ update, fallback }: { update?: PriceUpdate; fallback?: number | null }) {
  const price = update?.price ?? fallback;
  if (price == null) return <span className="text-muted">--</span>;
  return (
    <span key={update?.timestamp} className={`rounded-xs px-1 ${update ? flashClass[update.direction] : ""}`}>
      {formatMoney(price)}
    </span>
  );
}
