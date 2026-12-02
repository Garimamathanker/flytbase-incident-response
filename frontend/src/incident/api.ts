/** Types and HTTP calls for the incident service. */
const BASE_URL: string = import.meta.env.VITE_INCIDENT_URL ?? 'http://localhost:4020';
const TIMEOUT_MS = 10_000;

export interface Incident {
  id: string;
  title: string;
  started_by: string;
  status: string;
  version: number;
}

export interface IncidentRow extends Incident {
  participant_count: number;
}

export interface Participant {
  id: string;
  name: string;
}

export interface Snapshot {
  incident: Incident;
  participants: Participant[];
  /** drone id -> attribute -> last message. The payload can have any shape. */
  drones: Record<string, Record<string, { received_at: string; payload: unknown }>>;
}

export const liveUrl = (id: string) => `${BASE_URL.replace(/^http/, 'ws')}/ws/incidents/${encodeURIComponent(id)}`;

async function call<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    throw new Error('Could not reach the incident service. Please try again.');
  }
  const json = await res.json().catch(() => undefined);
  if (!res.ok) throw new Error(typeof json?.detail === 'string' ? json.detail : `Request failed (${res.status})`);
  return json as T;
}

const incidentPath = (id: string) => `/incidents/${encodeURIComponent(id)}`;

export const listIncidents = () => call<IncidentRow[]>('/incidents');
export const startIncident = (name: string, title: string) => call<Snapshot>('/incidents', { name, title });
export const joinIncident = (id: string, sessionId: string, name: string) =>
  call<{ participant: Participant; snapshot: Snapshot }>(`${incidentPath(id)}/join`, { session_id: sessionId, name });
export const leaveIncident = (id: string, sessionId: string) =>
  call<Snapshot>(`${incidentPath(id)}/leave`, { session_id: sessionId });
export const endIncident = (id: string) => call<Snapshot>(`${incidentPath(id)}/end`, undefined, 'POST');
