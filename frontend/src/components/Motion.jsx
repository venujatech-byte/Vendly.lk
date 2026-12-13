import { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { LazyMotion, MotionConfig, domAnimation, m } from "motion/react";

const Enabled = createContext(false);
const preference = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");

function subscribe(listener) {
  if (!preference) return undefined;
  preference.addEventListener("change", listener);
  return () => preference.removeEventListener("change", listener);
}

export function AppMotion({ enabled, children }) {
  const reduced = useSyncExternalStore(subscribe, () => preference?.matches ?? false, () => true);
  const play = enabled && !reduced;
  return (
    <Enabled.Provider value={play}>
      <LazyMotion features={domAnimation}>
        <MotionConfig reducedMotion={play ? "never" : "always"} transition={play ? undefined : { duration: 0 }}>
          {children}
        </MotionConfig>
      </LazyMotion>
    </Enabled.Provider>
  );
}

export function useMotionEnabled() {
  return useContext(Enabled);
}

const effects = {
  fade: { opacity: 0 },
  drop: { opacity: 0, y: -15 },
  pop: { opacity: 0, scale: 0.975, y: 6 },
  menu: { opacity: 0, y: -5, scale: 0.99 },
  message: { opacity: 0, y: 6 },
  sidebar: { opacity: 0, x: -10 },
};
const ease = [0.22, 0.72, 0.22, 1];
const duration = { fade: 0.44, drop: 0.64, sidebar: 0.58, menu: 0.27, message: 0.32, pop: 0.4 };

// Use the existing HTML element so grids, tables, focus and scroll refs stay intact.
export function Reveal({ as = "div", effect = "drop", position = 0, play = true, dimmed = false, lift = false, ...props }) {
  const enabled = useMotionEnabled();
  const Element = m[as];
  const start = effects[effect];
  const end = { opacity: dimmed ? 0.78 : 1 };
  if ("y" in start) end.y = 0;
  if ("x" in start) end.x = 0;
  if ("scale" in start) end.scale = 1;
  return (
    <Element
      initial={enabled && play ? start : false}
      whileHover={enabled && lift ? { y: -4, transition: { duration: 0.17, ease } } : undefined}
      animate={end}
      transition={enabled ? {
        ease, duration: duration[effect],
        delay: play ? Math.min(position, 10) * 0.075 : 0,
      } : { duration: 0 }}
      {...props}
    />
  );
}

export function PressButton(props) {
  const enabled = useMotionEnabled();
  return (
    <m.button
      whileTap={enabled && !props.disabled ? { scale: 0.96 } : undefined}
      transition={{ type: "spring", stiffness: 400, damping: 30 }}
      {...props}
    />
  );
}

// Let the panel start first. Subsequent filter or data changes respond immediately.
export function useChartMotion(index = 0, delay = 0.42) {
  const enabled = useMotionEnabled();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  return {
    enabled,
    transition: enabled ? {
      duration: mounted ? 0.56 : 0.92,
      delay: mounted ? 0 : delay + Math.min(index, 10) * 0.045,
      ease,
    } : { duration: 0 },
  };
}

export function ChartBar({ height, index, ...props }) {
  const { enabled, transition } = useChartMotion(index);
  return (
    <m.i {...props} initial={enabled ? { height: "0%" } : false} animate={{ height }}
      transition={transition} />
  );
}

export function ProgressBar({ as = "u", width, index = 0 }) {
  const { enabled, transition } = useChartMotion(index, 0.6);
  const Element = m[as];
  return <Element initial={enabled ? { width: "0%" } : false} animate={{ width }} transition={transition} />;
}
