import {
  useSyncExternalStore,
  type AnchorHTMLAttributes,
  type MouseEvent,
} from "react";

const EVENT = "masara:navigate";
function subscribe(cb: () => void) {
  window.addEventListener("popstate", cb);
  window.addEventListener(EVENT, cb);
  return () => {
    window.removeEventListener("popstate", cb);
    window.removeEventListener(EVENT, cb);
  };
}
const snapshot = () => location.pathname + location.search;
/** Current `/admin/...` path and query, updated on client navigation. */
export function useLocation() {
  return useSyncExternalStore(subscribe, snapshot);
}
export function navigate(href: string, replace = false) {
  if (href === snapshot()) return;
  history[replace ? "replaceState" : "pushState"](null, "", href);
  window.dispatchEvent(new Event(EVENT));
  if (!replace) window.scrollTo(0, 0);
}
/** In-app link. Modified clicks keep native new-tab behaviour. */
export function Link({
  href = "",
  onClick,
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement>) {
  function click(e: MouseEvent<HTMLAnchorElement>) {
    onClick?.(e);
    if (
      e.defaultPrevented ||
      e.button !== 0 ||
      e.metaKey ||
      e.ctrlKey ||
      e.shiftKey ||
      e.altKey ||
      !href.startsWith("/admin/")
    )
      return;
    e.preventDefault();
    navigate(href);
  }
  return <a href={href} onClick={click} {...props} />;
}
