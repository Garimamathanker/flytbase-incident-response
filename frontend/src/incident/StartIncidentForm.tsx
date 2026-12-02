import { useState, type FormEvent } from 'react';
import { startIncident } from './api';
import { useAction } from './useAction';

export function StartIncidentForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const { busy, error, run } = useAction();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => onStarted((await startIncident(name.trim(), title.trim())).incident.id));
  };

  return (
    <section className="panel" aria-labelledby="start-heading">
      <h2 id="start-heading">Start an incident</h2>
      <form className="incident-form" onSubmit={submit}>
        <label>
          Your name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required autoComplete="name" />
        </label>
        <label>
          Incident title
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy || !name.trim() || !title.trim()}>
          Start incident
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
