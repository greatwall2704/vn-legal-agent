import * as React from "react"

const MOBILE_BREAKPOINT = 768

// Read the state through useSyncExternalStore instead of setState inside an effect (as the react-hooks rules require).
function subscribe(onChange: () => void) {
  const mql = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT - 1}px)`)
  mql.addEventListener("change", onChange)
  return () => mql.removeEventListener("change", onChange)
}

function getSnapshot() {
  return window.innerWidth < MOBILE_BREAKPOINT
}

export function useIsMobile() {
  const isMobile = React.useSyncExternalStore(subscribe, getSnapshot, () => undefined)
  return !!isMobile
}
