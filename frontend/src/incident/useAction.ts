import { useRef, useState } from 'react';

/** Run one request at a time. `busy` stays true until the answer arrives. */
export function useAction() {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const run = async (action: () => Promise<void>) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong');
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  return { busy, error, run };
}
