import { useEffect, useState } from 'react';

// Shorter than a second, so a clock on screen never skips one.
const TICK_MS = 250;

/** Draw the component again and again, because time passes even when no data arrives. */
export function useTick(running = true): void {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setTick((n) => n + 1), TICK_MS);
    return () => window.clearInterval(timer);
  }, [running]);
}
