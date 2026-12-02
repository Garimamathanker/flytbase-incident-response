import { useEffect, useState } from 'react';
import { listIncidents, type IncidentRow } from './api';

const REFRESH_MS = 5000;

export function IncidentList({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<IncidentRow[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const next = await listIncidents();
        if (!active) return;
        setRows(next);
        setError('');
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Could not load the list');
      }
      if (active) timer = window.setTimeout(load, REFRESH_MS);
    };
    void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, []);

  return (
    <section className="panel" aria-labelledby="list-heading">
      <h2 id="list-heading">All incidents</h2>
      {error && <p role="alert">{error}</p>}
      {!rows && !error && <p>Loading…</p>}
      {rows?.length === 0 && <p>No incidents yet.</p>}
      <ul className="incident-list">
        {rows?.map((row) => (
          <li key={row.id}>
            <button type="button" className="btn" onClick={() => onOpen(row.id)}>
              <strong>{row.title}</strong>
              <span>
                {row.status}, started by {row.started_by}, participants: {row.participant_count}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
