import { useState, type FormEvent } from 'react';
import { useAction } from './useAction';

interface Props {
  ready: boolean;
  onJoin: (name: string) => Promise<void>;
}

export function JoinForm({ ready, onJoin }: Props) {
  const [name, setName] = useState('');
  const { busy, error, run } = useAction();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(() => onJoin(name.trim()));
  };

  return (
    <>
      <form className="incident-form" onSubmit={submit} aria-label="Join this incident">
        <label>
          Your name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required autoComplete="name" />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy || !ready || !name.trim()}>
          Join
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
