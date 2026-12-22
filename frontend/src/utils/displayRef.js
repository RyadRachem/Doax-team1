/**
 * Short label for a recruitment id. Backend ids are long (`req_` + a 26-char ULID):
 * show `#` + the last 6 characters instead. Short demo ids are shown unchanged.
 */
export function displayRef(id) {
  const value = String(id || '');
  return value.length > 14 ? `#${value.slice(-6).toUpperCase()}` : value;
}

/** Joins the non-empty parts with " · " (live requests have no department or contract type). */
export function joinMeta(...parts) {
  return parts.filter((p) => p !== null && p !== undefined && String(p).trim() !== '').join(' · ');
}
