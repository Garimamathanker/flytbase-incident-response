/** How old a drone's data is, in words. A drone is always in exactly one state. */
import type { TelemetryMessage } from './api';

export const LIVE_MAX_AGE_S = 5;
export const DELAYED_MAX_AGE_S = 15;

export type Freshness = 'Live' | 'Delayed' | 'Stale' | 'Disconnected' | 'Unavailable';

/** `connected` is our own socket to the incident service. `serverNowMs` is server time. */
export function freshness(attributes: Record<string, TelemetryMessage>, connected: boolean, serverNowMs: number): Freshness {
  if (!connected) return 'Disconnected';
  const messages = Object.values(attributes);
  if (messages.length === 0) return 'Unavailable';
  // Some attributes are sent rarely, so the newest one counts. Without any sure time the age is
  // Infinity. A time that cannot be read gives NaN. Both end up as Stale.
  const times = messages.filter((m) => !m.replayed).map((m) => Date.parse(m.received_at));
  const ageS = (serverNowMs - Math.max(...times)) / 1000;
  if (ageS <= LIVE_MAX_AGE_S) return 'Live';
  if (ageS <= DELAYED_MAX_AGE_S) return 'Delayed';
  return 'Stale';
}
