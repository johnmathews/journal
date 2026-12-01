/**
 * Leave the single-page app and load `path` afresh. A full page load is the
 * one reset that empties every Pinia store and every module-level cache, so
 * sign-out and an expired session use it: the next person to sign in on the
 * tab starts with nothing from the last one. `path` is relative to the app's
 * base URL, like a router path.
 */
export function hardNavigate(path: string): void {
  const base = import.meta.env.BASE_URL.replace(/\/$/, '')
  window.location.assign(`${base}${path}`)
}

/** Load the current page afresh. */
export function reloadPage(): void {
  window.location.reload()
}
