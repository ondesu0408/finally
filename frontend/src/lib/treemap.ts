export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Tile<T> extends Rect {
  item: T;
}

/**
 * Lay out items (largest first) in a rectangle with areas proportional to weight:
 * halve the weight, cut across the longer side, repeat.
 */
export function treemap<T>(items: T[], weight: (item: T) => number, rect: Rect): Tile<T>[] {
  if (items.length === 0) return [];
  if (items.length === 1) return [{ ...rect, item: items[0] }];

  const total = items.reduce((sum, item) => sum + weight(item), 0);
  let count = 1;
  let first = weight(items[0]);
  while (count < items.length - 1 && first + weight(items[count]) <= total / 2) {
    first += weight(items[count]);
    count += 1;
  }

  const { x, y, width, height } = rect;
  const share = first / total;
  const [a, b] =
    width >= height
      ? [
          { x, y, width: width * share, height },
          { x: x + width * share, y, width: width * (1 - share), height },
        ]
      : [
          { x, y, width, height: height * share },
          { x, y: y + height * share, width, height: height * (1 - share) },
        ];
  return [...treemap(items.slice(0, count), weight, a), ...treemap(items.slice(count), weight, b)];
}
