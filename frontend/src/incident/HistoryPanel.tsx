import type { IncidentEvent } from './api';

function describe(event: IncidentEvent, personName: (id: string) => string): string {
  switch (event.type) {
    case 'join':
      return 'joined';
    case 'leave':
      return 'left';
    case 'end':
      return 'ended the incident';
    case 'chat':
      return event.data.to
        ? `sent a direct message to ${personName(event.data.to)}: ${event.data.text}`
        : `said to everyone: ${event.data.text}`;
    case 'marker':
      return `added marker ${event.data.label} at ${event.data.lat}, ${event.data.lon}`;
    default:
      return (event as { type: string }).type; // a newer server may log something new
  }
}

interface Props {
  events: IncidentEvent[];
  personName: (id: string) => string;
}

export function HistoryPanel({ events, personName }: Props) {
  return (
    <section className="panel" aria-labelledby="history-heading">
      <h2 id="history-heading">History</h2>
      {events.length === 0 && <p className="muted">Nothing has happened yet.</p>}
      <div className="incident-scroll" role="group" aria-label="Event list" tabIndex={0}>
        <ol aria-labelledby="history-heading">
          {events.map((e) => (
            <li key={e.seq} data-seq={e.seq}>
              <p className="incident-text">
                <strong>{e.actor?.name ?? 'Unknown'}</strong> {describe(e, personName)}
              </p>
              <time className="muted" dateTime={e.at}>
                {new Date(e.at).toLocaleString()}
              </time>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
