import { useEffect, useRef, useState } from 'react';
import { endIncident, joinIncident, leaveIncident, type Outgoing } from './api';
import { ChatPanel } from './ChatPanel';
import { DroneTelemetry } from './DroneTelemetry';
import { ElapsedTime } from './ElapsedTime';
import { HistoryPanel } from './HistoryPanel';
import { JoinForm } from './JoinForm';
import { MarkerPanel } from './MarkerPanel';
import { nameOf, uniqueNames } from './people';
import { readParticipantId, saveParticipantId, useSessionId } from './session';
import { useAction } from './useAction';
import { useIncidentLive, type LiveStatus } from './useIncidentLive';
import { useOutbox } from './useOutbox';

const STATUS_TEXT: Record<LiveStatus, string> = {
  connecting: 'Connecting…',
  connected: 'Connected',
  reconnecting: 'Connection lost. Reconnecting…',
  'not found': 'Incident not found',
};

export function IncidentLive({ incidentId, onBack }: { incidentId: string; onBack: () => void }) {
  const sessionId = useSessionId();
  const { snapshot, events, status, apply, addEvent, serverNow } = useIncidentLive(incidentId, sessionId);
  const outbox = useOutbox(incidentId, sessionId, status === 'connected', addEvent);
  const [joinedAs, setJoinedAs] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const heading = useRef<HTMLHeadingElement>(null);

  // The button that opened this view is gone, so give keyboard users a place to continue from.
  useEffect(() => heading.current?.focus(), []);

  const myId = joinedAs ?? (sessionId && readParticipantId(sessionId, incidentId));
  const joined = !!snapshot?.participants.some((p) => p.id === myId);
  const active = snapshot?.incident.status === 'active' && status !== 'not found';

  const participants = snapshot?.participants ?? [];
  const labels = uniqueNames(participants);
  const personName = (id: string) => labels.get(id) ?? nameOf(id, events);
  const cannotSend = status === 'not found' ? 'Incident not found.' : !active ? 'This incident has ended.' : !joined ? 'Join this incident to send.' : '';
  const lastSeq = events[events.length - 1]?.seq ?? 0;
  const send = (content: Outgoing) => outbox.add(content, lastSeq);

  const join = async (name: string) => {
    if (!sessionId) return;
    const result = await joinIncident(incidentId, sessionId, name);
    saveParticipantId(sessionId, incidentId, result.participant.id);
    setJoinedAs(result.participant.id);
    apply(result.snapshot);
  };
  const leave = () => run(async () => apply(await leaveIncident(incidentId, sessionId!)));
  const end = () => run(async () => apply(await endIncident(incidentId, sessionId)));

  return (
    <>
      <button type="button" className="btn btn-small" onClick={onBack}>
        Back to incidents
      </button>
      <header className="incident-header">
        <h1 ref={heading} tabIndex={-1}>
          {snapshot?.incident.title ?? 'Incident'}
        </h1>
        {snapshot && <p>Status: {snapshot.incident.status}</p>}
        {snapshot && <ElapsedTime incident={snapshot.incident} serverNow={serverNow} />}
        <p role="status" aria-label="Connection" className={`incident-connection ${status === 'connected' ? 'ok' : ''}`}>
          {STATUS_TEXT[status]}
        </p>
        {active && (
          <div className="incident-actions">
            {joined && (
              <button type="button" className="btn" onClick={leave} disabled={busy}>
                Leave
              </button>
            )}
            <button type="button" className="btn btn-danger" onClick={end} disabled={busy}>
              End incident
            </button>
          </div>
        )}
      </header>
      {error && <p role="alert">{error}</p>}
      {snapshot && (
        <>
          <section className="panel" aria-labelledby="participants-heading">
            <h2 id="participants-heading">Participants ({snapshot.participants.length})</h2>
            {active && !joined && <JoinForm ready={!!sessionId} onJoin={join} />}
            {snapshot.participants.length === 0 && <p>Nobody has joined.</p>}
            <ul aria-labelledby="participants-heading">
              {snapshot.participants.map((p) => (
                <li key={p.id}>
                  <span>{labels.get(p.id)}</span>
                  {p.id === myId && <span className="muted"> (you)</span>}
                </li>
              ))}
            </ul>
          </section>
          {/* The forms stay mounted while disconnected, not joined or ended, so drafts are kept. */}
          <div className="incident-panels">
            <ChatPanel
              events={events}
              participants={participants}
              personName={personName}
              myId={myId}
              outbox={outbox}
              onSend={send}
              cannotSend={cannotSend}
            />
            <MarkerPanel events={events} outbox={outbox} onSend={send} cannotSend={cannotSend} />
            <HistoryPanel events={events} personName={personName} />
          </div>
          <section aria-labelledby="drones-heading">
            <h2 id="drones-heading">Drones</h2>
            {Object.keys(snapshot.drones).length === 0 && <p>No drone data.</p>}
            <div className="incident-drones">
              {Object.entries(snapshot.drones).map(([id, attributes]) => (
                <DroneTelemetry key={id} id={id} attributes={attributes} connected={status === 'connected'} serverNow={serverNow} />
              ))}
            </div>
          </section>
        </>
      )}
    </>
  );
}
