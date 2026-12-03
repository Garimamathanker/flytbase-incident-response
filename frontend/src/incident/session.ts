/** One session id per browser tab, kept in sessionStorage so a reload stays the same participant. */
import { useEffect, useState } from 'react';

const KEY = 'incident-session-id';
// Long enough for the old page to give up its lock during a reload.
const LOCK_WAIT_MS = 1500;

export function newId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
}

/** Hold a lock on the id for the life of this page. False means another tab already has it. */
function claim(id: string): Promise<boolean> {
  if (!navigator.locks) return Promise.resolve(true);
  return new Promise((resolve) => {
    navigator.locks
      .request(`${KEY}:${id}`, { signal: AbortSignal.timeout(LOCK_WAIT_MS) }, () => {
        resolve(true);
        return new Promise(() => undefined);
      })
      .catch(() => resolve(false));
  });
}

async function load(): Promise<string> {
  let id = sessionStorage.getItem(KEY);
  // "Duplicate tab" copies sessionStorage. The copy must become its own participant.
  if (!id || !(await claim(id))) {
    id = newId();
    sessionStorage.setItem(KEY, id);
    await claim(id);
  }
  return id;
}

let session: Promise<string> | undefined;

/** null until ready. */
export function useSessionId(): string | null {
  const [id, setId] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    session ??= load();
    void session.then((value) => active && setId(value));
    return () => {
      active = false;
    };
  }, []);
  return id;
}

// Snapshots never contain session ids, so remember which participant this tab became.
const participantKey = (sessionId: string, incidentId: string) => `incident-participant:${sessionId}:${incidentId}`;

export const readParticipantId = (sessionId: string, incidentId: string) =>
  sessionStorage.getItem(participantKey(sessionId, incidentId));
export const saveParticipantId = (sessionId: string, incidentId: string, id: string) =>
  sessionStorage.setItem(participantKey(sessionId, incidentId), id);
