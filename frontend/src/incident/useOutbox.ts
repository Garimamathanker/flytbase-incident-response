/** Chat and markers the server has not confirmed yet. Each keeps its client_event_id, so retries never duplicate. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefusedError, sendEvent, type IncidentEvent, type Outgoing } from './api';
import { newId } from './session';

export interface OutboxItem {
  clientEventId: string;
  content: Outgoing;
  /** Last event known when this was written; its own event must come later. */
  afterSeq: number;
  state: 'sending' | 'failed';
  error: string;
  /** The server said no: not stored, and not retried by itself. */
  refused: boolean;
}

export function useOutbox(
  incidentId: string,
  sessionId: string | null,
  connected: boolean,
  onConfirmed: (event: IncidentEvent) => void,
) {
  const [items, setItems] = useState<OutboxItem[]>([]);
  // The ref is the truth; the state only redraws. Retries must see the newest list.
  const list = useRef<OutboxItem[]>([]);
  const inFlight = useRef(new Set<string>());
  const connection = useRef({ connected: false, count: 0 });

  const update = useCallback((change: (items: OutboxItem[]) => OutboxItem[]) => {
    list.current = change(list.current);
    setItems(list.current);
  }, []);

  const deliver = useCallback(
    async (id: string) => {
      const item = list.current.find((i) => i.clientEventId === id);
      if (!item || !sessionId || inFlight.current.has(id)) return;
      const patch = (p: Partial<OutboxItem>) =>
        update((all) => all.map((i) => (i.clientEventId === id ? { ...i, ...p } : i)));
      inFlight.current.add(id);
      patch({ state: 'sending', error: '', refused: false });
      const startedOn = connection.current.count;
      let again = false;
      try {
        const event = await sendEvent(incidentId, sessionId, id, item.content);
        onConfirmed(event);
        update((all) => all.filter((i) => i.clientEventId !== id));
      } catch (e) {
        const refused = e instanceof RefusedError;
        patch({ state: 'failed', refused, error: e instanceof Error ? e.message : 'Something went wrong' });
        // The reconnect happened while this try was still hanging, so the retry below skipped it.
        again = !refused && connection.current.connected && connection.current.count !== startedOn;
      } finally {
        inFlight.current.delete(id);
      }
      if (again) await deliver(id);
    },
    [incidentId, sessionId, onConfirmed, update],
  );

  const retryFailed = useCallback(async () => {
    for (const item of list.current.filter((i) => i.state === 'failed' && !i.refused)) {
      await deliver(item.clientEventId);
    }
  }, [deliver]);

  useEffect(() => {
    connection.current.connected = connected;
    if (!connected) return;
    connection.current.count += 1;
    void retryFailed();
  }, [connected, retryFailed]);

  // A short network loss may leave the socket open, so there is no reconnect to wait for.
  useEffect(() => {
    const onOnline = () => void retryFailed();
    window.addEventListener('online', onOnline);
    return () => window.removeEventListener('online', onOnline);
  }, [retryFailed]);

  const add = (content: Outgoing, afterSeq: number) => {
    const clientEventId = newId();
    update((all) => [...all, { clientEventId, content, afterSeq, state: 'sending', error: '', refused: false }]);
    void deliver(clientEventId);
  };
  const remove = (id: string) => update((all) => all.filter((i) => i.clientEventId !== id));

  return { items, add, retry: (id: string) => void deliver(id), remove };
}

export type Outbox = ReturnType<typeof useOutbox>;
