import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router";

/** Page links. On narrow screens the row scrolls: hidden links fade at the edge and the active one is kept in view. */
export function NavLinks({ items, id }: { items: readonly (readonly [to: string, label: string])[]; id?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const [more, setMore] = useState({ left: false, right: false });

  function measure() {
    const el = ref.current;
    if (!el) return;
    const left = el.scrollLeft > 1;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setMore((m) => (m.left === left && m.right === right ? m : { left, right }));
  }

  useEffect(() => {
    function reveal(always: boolean) {
      const el = ref.current;
      const active = el?.querySelector<HTMLElement>("a.active");
      if (el && active) {
        const a = active.getBoundingClientRect();
        const box = el.getBoundingClientRect();
        const hidden = a.left < box.left || a.right > box.right;
        if (always || hidden) el.scrollLeft += a.left + a.width / 2 - (box.left + box.width / 2);
      }
      measure();
    }
    reveal(true);
    // Leave the row where the user scrolled it, unless the resize hid the active link.
    const onResize = () => reveal(false);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [pathname]);

  return (
    <div ref={ref} id={id} onScroll={measure} className={`nav-links${more.left ? " more-left" : ""}${more.right ? " more-right" : ""}`}>
      {items.map(([to, label]) => (
        <NavLink key={to} to={to} end={to === "/"}>
          {label}
        </NavLink>
      ))}
    </div>
  );
}
