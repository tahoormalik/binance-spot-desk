export const money = (value: number | null | undefined) =>
  value == null ? "Unavailable" : value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const pct = (value: number | null | undefined) =>
  value == null ? "Unavailable" : `${(value * 100).toFixed(2)}%`;

export const price = (value: number | null | undefined) =>
  value == null ? "Unavailable" : value.toLocaleString(undefined, { maximumFractionDigits: 6 });
