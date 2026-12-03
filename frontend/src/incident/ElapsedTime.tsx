import type { Incident } from './api';
import { useTick } from './useTick';

const twoDigits = (n: number) => String(n).padStart(2, '0');

/** Time since the incident started, as hours:minutes:seconds. Stands still once it has ended. */
export function ElapsedTime({ incident, serverNow }: { incident: Incident; serverNow: () => number }) {
  useTick(incident.ended_at === null);
  const until = incident.ended_at === null ? serverNow() : Date.parse(incident.ended_at);
  const seconds = Math.max(0, Math.floor((until - Date.parse(incident.started_at)) / 1000));
  const text = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(twoDigits).join(':');
  return (
    <p>
      Elapsed: <span data-testid="elapsed">{text}</span>
    </p>
  );
}
