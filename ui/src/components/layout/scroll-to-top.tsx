import { useEffect, useLayoutEffect } from "react";
import { useLocation } from "react-router-dom";

/**
 * Reset the page scroll position on every route change.
 *
 * React Router keeps the browser scroll position during client-side navigation;
 * without this, returning to a long page (for example via Back) reopens it at
 * the previous scrolled offset. We also disable the browser's native scroll
 * restoration so Back/Forward behaves the same as a fresh navigation.
 */
export function ScrollToTop() {
  const { pathname } = useLocation();

  useEffect(() => {
    if ("scrollRestoration" in window.history) {
      window.history.scrollRestoration = "manual";
    }
  }, []);

  useLayoutEffect(() => {
    window.scrollTo(0, 0);
    const frame = window.requestAnimationFrame(() => {
      window.scrollTo(0, 0);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [pathname]);

  return null;
}
