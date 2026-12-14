/** Days for the link for guests (MARK-12 AC-7). */

/** The owner's day in ``days`` days, as the module keeps a last day (``YYYY-MM-DD`` of the owner's clock, AC-7). */
export function dayIn(days: number, now: Date = new Date()): string {
  const then = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days)
  return `${then.getFullYear()}-${String(then.getMonth() + 1).padStart(2, '0')}-${String(then.getDate()).padStart(2, '0')}`
}
