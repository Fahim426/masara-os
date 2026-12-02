import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

/** Accessible popover menu: arrow keys move, Escape closes and restores focus. */
export function Menu({
  label,
  trigger,
  className = "",
  align = "end",
  children,
}: {
  label: string;
  trigger: ReactNode;
  className?: string;
  align?: "start" | "end" | "up";
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = (focus = true) => {
    setOpen(false);
    if (focus) button.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) close(false);
    };
    document.addEventListener("pointerdown", outside);
    root.current
      ?.querySelector<HTMLElement>("[role=menuitem]:not([aria-disabled=true])")
      ?.focus();
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  function keys(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const items = [
      ...(root.current?.querySelectorAll<HTMLElement>("[role=menuitem]") || []),
    ];
    const i = items.indexOf(document.activeElement as HTMLElement);
    const next =
      e.key === "Home"
        ? 0
        : e.key === "End"
          ? items.length - 1
          : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) %
            items.length;
    items[next]?.focus();
  }
  return (
    <div className={"menu " + className} ref={root} onKeyDown={keys}>
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
        className="menu-trigger"
      >
        {trigger}
      </button>
      {open && (
        <div
          role="menu"
          id={id}
          aria-label={label}
          className={"menu-list " + align}
        >
          {children(() => close())}
        </div>
      )}
    </div>
  );
}
