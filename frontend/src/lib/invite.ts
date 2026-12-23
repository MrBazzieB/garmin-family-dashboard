// An invite link is opened before its owner has an account, so the code has to
// survive signing up or signing in. Kept for this tab only.
const KEY = "family-invite"

export function takeInviteFromUrl(): string | null {
  const code = location.hash.slice(1)
  if (code) {
    sessionStorage.setItem(KEY, code)
    history.replaceState(history.state, "", location.pathname)
  }
  return pendingInvite()
}

export const pendingInvite = (): string | null => sessionStorage.getItem(KEY)
export const clearInvite = () => sessionStorage.removeItem(KEY)
