import type { Outbox, OutboxItem } from './useOutbox';

/** Sending or failed, with Retry. Nothing here ever says "Sent": confirmed items leave the outbox. */
export function PendingStatus({ item, outbox }: { item: OutboxItem; outbox: Outbox }) {
  if (item.state === 'sending') return <p className="muted">Sending…</p>;
  return (
    <div className="incident-failed">
      <p className="incident-error">
        Failed: {item.error}
        {!item.refused && ' It may have arrived; Retry will not send it twice.'}
      </p>
      <button type="button" className="btn btn-small" onClick={() => outbox.retry(item.clientEventId)}>
        Retry
      </button>
      {item.refused && (
        <button type="button" className="btn btn-small" onClick={() => outbox.remove(item.clientEventId)}>
          Discard
        </button>
      )}
    </div>
  );
}
