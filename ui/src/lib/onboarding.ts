const SKIP_PREFIX = "opsflow-onboarding-skipped:";
const TOUR_SEEN_KEY = "opsflow-product-tour-seen";

export function isOnboardingSkipped(tenantId?: string | null): boolean {
  if (!tenantId || typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(`${SKIP_PREFIX}${tenantId}`) === "1";
  } catch {
    return false;
  }
}

export function markOnboardingSkipped(tenantId?: string | null): void {
  if (!tenantId || typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${SKIP_PREFIX}${tenantId}`, "1");
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

export function clearOnboardingSkip(tenantId?: string | null): void {
  if (!tenantId || typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(`${SKIP_PREFIX}${tenantId}`);
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

export function hasSeenProductTour(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(TOUR_SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

export function markProductTourSeen(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TOUR_SEEN_KEY, "1");
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}
