import { useState, type FormEvent } from 'react';
import type { IncidentEvent, MarkerEvent, Outgoing } from './api';
import { PendingStatus } from './PendingStatus';
import type { Outbox } from './useOutbox';

interface Props {
  events: IncidentEvent[];
  outbox: Outbox;
  onSend: (content: Outgoing) => void;
  cannotSend: string;
}

const EMPTY = { lat: '', lon: '', label: '' };
const inRange = (text: string, limit: number) => text.trim() !== '' && Math.abs(Number(text)) <= limit;

export function MarkerPanel({ events, outbox, onSend, cannotSend }: Props) {
  const [draft, setDraft] = useState(EMPTY);
  const markers = events.filter((e): e is MarkerEvent => e.type === 'marker');
  const set = (part: Partial<typeof EMPTY>) => setDraft((d) => ({ ...d, ...part }));
  const ready = !cannotSend && inRange(draft.lat, 90) && inRange(draft.lon, 180) && draft.label.trim() !== '';

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!ready) return;
    onSend({ kind: 'markers', lat: Number(draft.lat), lon: Number(draft.lon), label: draft.label.trim() });
    setDraft(EMPTY);
  };

  return (
    <section className="panel" aria-labelledby="markers-heading">
      <h2 id="markers-heading">Markers ({markers.length})</h2>
      <div className="incident-scroll" role="group" aria-label="Marker list" tabIndex={0}>
        {markers.length === 0 && <p className="muted">No markers yet.</p>}
        <ul aria-labelledby="markers-heading">
          {markers.map(({ data }) => (
            <li key={data.id}>
              <p className="incident-text">{data.label}</p>
              <p className="muted">
                {data.lat}, {data.lon} · by {data.created_by.name}
              </p>
            </li>
          ))}
        </ul>
        <ul aria-label="Markers not confirmed yet" aria-live="polite">
          {outbox.items.map(
            (item) =>
              item.content.kind === 'markers' && (
                <li key={item.clientEventId}>
                  <p className="incident-text">{item.content.label}</p>
                  <p className="muted">
                    {item.content.lat}, {item.content.lon}
                  </p>
                  <PendingStatus item={item} outbox={outbox} />
                </li>
              ),
          )}
        </ul>
      </div>
      {cannotSend && <p className="muted">{cannotSend}</p>}
      <form className="incident-form" onSubmit={submit} aria-label="Add a marker">
        <label>
          Latitude
          <input type="number" step="any" min={-90} max={90} value={draft.lat} onChange={(e) => set({ lat: e.target.value })} />
        </label>
        <label>
          Longitude
          <input type="number" step="any" min={-180} max={180} value={draft.lon} onChange={(e) => set({ lon: e.target.value })} />
        </label>
        <label className="incident-wide">
          Marker label
          <input value={draft.label} onChange={(e) => set({ label: e.target.value })} maxLength={200} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={!ready}>
          Add marker
        </button>
      </form>
    </section>
  );
}
