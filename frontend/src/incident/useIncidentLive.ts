/** Live snapshots of one incident, with automatic reconnect. */
import { useCallback, useEffect, useState } from 'react';
import { liveUrl, type Snapshot } from './api';

export type LiveStatus = 'connecting' | 'connected' | 'reconnecting' | 'not found';

const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 10_000;
const CLOSE_NOT_FOUND = 4404;

export function useIncidentLive(incidentId: string) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [status, setStatus] = useState<LiveStatus>('connecting');

  // HTTP answers and socket messages can overtake each other; never go back to an older version.
  const apply = useCallback((next: Snapshot) => {
    setSnapshot((prev) => (prev && next.incident.version < prev.incident.version ? prev : next));
  }, []);

  useEffect(() => {
    let stopped = false;
    let retryMs = FIRST_RETRY_MS;
    let timer: number | undefined;
    let ws: WebSocket;

    const connect = () => {
      ws = new WebSocket(liveUrl(incidentId));
      ws.onmessage = (event) => {
        if (stopped) return;
        let next: Snapshot;
        try {
          next = JSON.parse(event.data) as Snapshot;
        } catch {
          return;
        }
        // Reset here, not on open: the first snapshot proves the connection is useful.
        retryMs = FIRST_RETRY_MS;
        setStatus('connected');
        apply(next);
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

    setSnapshot(null);
    setStatus('connecting');
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      ws.close();
    };
  }, [incidentId, apply]);

  return { snapshot, status, apply };
}
