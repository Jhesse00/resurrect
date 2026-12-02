// Client-only presentation helpers. API order and authorization stay unchanged.
export function filterSort<T>(
  rows: readonly T[],
  query: string,
  text: (row: T) => string,
  value: (row: T) => string | number | null,
  direction: "asc" | "desc",
): T[] {
  const needle = query.trim().toLowerCase();
  return rows
    .filter((row) => text(row).toLowerCase().includes(needle))
    .sort((a, b) => {
      const left = value(a),
        right = value(b);
      if (left == null) return right == null ? 0 : 1;
      if (right == null) return -1;
      const order =
        typeof left === "number" && typeof right === "number"
          ? left - right
          : String(left).localeCompare(String(right), undefined, {
              numeric: true,
            });
      return direction === "asc" ? order : -order;
    });
}
export function approvalStatus(
  approval: { decision: string | null; expires_at: number },
  now: number,
) {
  return approval.decision
    ? "decided"
    : approval.expires_at <= now
      ? "expired"
      : "pending";
}
