/** Live snapshots and events of one incident, with automatic reconnect. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { listEvents, liveUrl, type IncidentEvent, type Snapshot } from './api';

export type LiveStatus = 'connecting' | 'connected' | 'reconnecting' | 'not found';

const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 10_000;
const CLOSE_NOT_FOUND = 4404;

/** Sorted by seq, each seq once. */
function merge(known: IncidentEvent[], added: IncidentEvent[]): IncidentEvent[] {
  const seen = new Set(known.map((e) => e.seq));
  const fresh = added.filter((e) => !seen.has(e.seq));
  return fresh.length === 0 ? known : [...known, ...fresh].sort((a, b) => a.seq - b.seq);
}

export function useIncidentLive(incidentId: string, sessionId: string | null) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [events, setEvents] = useState<IncidentEvent[]>([]);
  const [status, setStatus] = useState<LiveStatus>('connecting');

  // Server time minus performance.now(), in ms. The browser's date is never used, as it may be wrong.
  const clockOffset = useRef(-Infinity);
  /** Server time now, in ms. Goes on counting when no snapshots arrive. */
  const serverNow = useCallback(() => performance.now() + clockOffset.current, []);

  // HTTP answers and socket messages can overtake each other; never go back to an older version.
  const apply = useCallback((next: Snapshot) => {
    // The largest offset comes from the fastest answer. A late one must not make old data look newer.
    clockOffset.current = Math.max(clockOffset.current, Date.parse(next.server_time) - performance.now());
    setSnapshot((prev) => (prev && next.incident.version < prev.incident.version ? prev : next));
  }, []);

  /** For the answer to our own send. The socket usually brings the same event too. */
  const addEvent = useCallback((event: IncidentEvent) => setEvents((prev) => merge(prev, [event])), []);

  useEffect(() => {
    if (!sessionId) return;
    let stopped = false;
    let retryMs = FIRST_RETRY_MS;
    let timer: number | undefined;
    let ws: WebSocket | undefined;
    // Everything up to here has arrived. addEvent must not raise it: our own event's answer can
    // come before someone else's earlier event, which a reconnect would then skip.
    let lastSeq = 0;

    const received = (added: IncidentEvent[]) => {
      for (const e of added) lastSeq = Math.max(lastSeq, e.seq);
      setEvents((prev) => merge(prev, added));
    };

    const connect = () => {
      ws = new WebSocket(liveUrl(incidentId, sessionId, lastSeq));
      let firstSnapshot = true;
      ws.onmessage = (message) => {
        if (stopped) return;
        let next: Snapshot | { event: IncidentEvent };
        try {
          next = JSON.parse(message.data) as Snapshot | { event: IncidentEvent };
        } catch {
          return;
        }
        // Reset here, not on open: the first message proves the connection is useful.
        retryMs = FIRST_RETRY_MS;
        setStatus('connected');
        if ('event' in next) received([next.event]);
        else {
          // Start again on every connection, in case the server's clock was corrected.
          if (firstSnapshot) clockOffset.current = -Infinity;
          firstSnapshot = false;
          apply(next);
        }
      };
      ws.onclose = (event) => {
        if (stopped) return;
        if (event.code === CLOSE_NOT_FOUND) {
          setStatus('not found');
          return;
        }
        setStatus('reconnecting');
        timer = window.setTimeout(connect, retryMs);
        retryMs = Math.min(retryMs * 2, MAX_RETRY_MS);
      };
    };

    const begin = async () => {
      try {
        const history = await listEvents(incidentId, sessionId);
        if (!stopped) received(history);
      } catch {
        // The socket then starts from last_seq 0, which brings the whole history.
      }
      if (!stopped) connect();
    };

    setSnapshot(null);
    setEvents([]);
    setStatus('connecting');
    void begin();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      ws?.close();
    };
  }, [incidentId, sessionId, apply]);

  return { snapshot, events, status, apply, addEvent, serverNow };
}
