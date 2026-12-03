/** Types and HTTP calls for the incident service. */
const BASE_URL: string = import.meta.env.VITE_INCIDENT_URL ?? 'http://localhost:4020';
const TIMEOUT_MS = 10_000;

export interface Incident {
  id: string;
  title: string;
  started_by: string;
  status: string;
  version: number;
  /** Server times. ended_at is null while the incident is active. */
  started_at: string;
  ended_at: string | null;
}

export interface IncidentRow extends Incident {
  participant_count: number;
}

export interface Participant {
  id: string;
  name: string;
}

export interface TelemetryMessage {
  /** Server time when the incident service got it. */
  received_at: string;
  payload: unknown;
  /** True if it may be an old value that was sent again, so received_at does not say how old it is. */
  replayed?: boolean;
}

export interface Snapshot {
  /** Server time when this snapshot was made. */
  server_time: string;
  incident: Incident;
  participants: Participant[];
  /** drone id -> attribute -> last message. The payload can have any shape. */
  drones: Record<string, Record<string, TelemetryMessage>>;
}

/** One entry of the incident log. `seq` only goes up, but may skip numbers (other people's direct messages). */
interface EventBase {
  seq: number;
  /** null when the server was not told who did it. */
  actor: Participant | null;
  at: string;
}
export type ChatEvent = EventBase & { type: 'chat'; data: { text: string; to: string | null } };
export type MarkerEvent = EventBase & {
  type: 'marker';
  data: { id: string; lat: number; lon: number; label: string; created_by: Participant };
};
export type IncidentEvent = ChatEvent | MarkerEvent | (EventBase & { type: 'join' | 'leave' | 'end' });

/** What to send. Frozen once made: a retry must send exactly the same thing. */
export type Outgoing =
  | { kind: 'chat'; text: string; to: string | null }
  | { kind: 'markers'; lat: number; lon: number; label: string };

/** The server answered and said no, so nothing was stored. Any other error means we do not know. */
export class RefusedError extends Error {}

export const liveUrl = (id: string, sessionId: string, lastSeq: number) =>
  `${BASE_URL.replace(/^http/, 'ws')}/ws/incidents/${encodeURIComponent(id)}?` +
  new URLSearchParams({ session_id: sessionId, last_seq: String(lastSeq) }).toString();

async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    throw new Error('Could not reach the incident service. Please try again.');
  }
  const json = await res.json().catch(() => undefined);
  if (!res.ok) {
    const message = typeof json?.detail === 'string' ? json.detail : `Request failed (${res.status})`;
    throw res.status >= 400 && res.status < 500 ? new RefusedError(message) : new Error(message);
  }
  if (json === undefined) throw new Error('The answer from the incident service was cut off. Please try again.');
  return json as T;
}

const incidentPath = (id: string) => `/incidents/${encodeURIComponent(id)}`;

export const listIncidents = () => call<IncidentRow[]>('/incidents');
export const startIncident = (name: string, title: string) => call<Snapshot>('/incidents', { name, title });
export const joinIncident = (id: string, sessionId: string, name: string) =>
  call<{ participant: Participant; snapshot: Snapshot }>(`${incidentPath(id)}/join`, { session_id: sessionId, name });
export const leaveIncident = (id: string, sessionId: string) =>
  call<Snapshot>(`${incidentPath(id)}/leave`, { session_id: sessionId });
export const endIncident = (id: string, sessionId: string | null) =>
  call<Snapshot>(`${incidentPath(id)}/end`, sessionId ? { session_id: sessionId } : {});
export const listEvents = (id: string, sessionId: string) =>
  call<IncidentEvent[]>(`${incidentPath(id)}/events?${new URLSearchParams({ session_id: sessionId })}`);
export const sendEvent = (id: string, sessionId: string, clientEventId: string, { kind, ...content }: Outgoing) =>
  call<IncidentEvent>(`${incidentPath(id)}/${kind}`, { session_id: sessionId, client_event_id: clientEventId, ...content });
