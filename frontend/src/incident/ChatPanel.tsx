import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { ChatEvent, IncidentEvent, Outgoing, Participant } from './api';
import { PendingStatus } from './PendingStatus';
import type { Outbox, OutboxItem } from './useOutbox';

interface Props {
  events: IncidentEvent[];
  participants: Participant[];
  personName: (id: string) => string;
  myId: string | null;
  outbox: Outbox;
  onSend: (content: Outgoing) => void;
  /** Why sending is off; empty when it is allowed. */
  cannotSend: string;
}

type PendingChat = OutboxItem & { content: { kind: 'chat'; text: string; to: string | null } };
const isPendingChat = (item: OutboxItem): item is PendingChat => item.content.kind === 'chat';

/**
 * Our message can come over the socket before the answer to our request. Events do not carry the
 * client_event_id, so leave out one matching event per pending message: otherwise it shows twice.
 */
function withoutPending(chats: ChatEvent[], pending: PendingChat[], myId: string | null): ChatEvent[] {
  const hidden = new Set<number>();
  for (const { content, afterSeq } of pending) {
    const match = chats.find(
      (e) =>
        e.seq > afterSeq &&
        !hidden.has(e.seq) &&
        e.actor?.id === myId &&
        e.data.text === content.text &&
        e.data.to === content.to,
    );
    if (match) hidden.add(match.seq);
  }
  return chats.filter((e) => !hidden.has(e.seq));
}

export function ChatPanel({ events, participants, personName, myId, outbox, onSend, cannotSend }: Props) {
  const [text, setText] = useState('');
  const [to, setTo] = useState('');
  const log = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);

  const pending = outbox.items.filter(isPendingChat);
  const chats = withoutPending(
    events.filter((e): e is ChatEvent => e.type === 'chat'),
    pending,
    myId,
  );
  const others = participants.filter((p) => p.id !== myId);
  // Never fall back to Everyone: a private message would become public.
  const recipientLeft = to !== '' && !others.some((p) => p.id === to);

  useEffect(() => {
    if (atBottom.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [chats.length, pending.length]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (cannotSend || recipientLeft || !text.trim()) return;
    onSend({ kind: 'chat', text: text.trim(), to: to || null });
    setText('');
  };

  const heading = (from: string, toId: string | null) =>
    toId ? `${from} to ${toId === myId ? 'you' : personName(toId)} (direct)` : `${from} to everyone`;

  return (
    <section className="panel" aria-labelledby="chat-heading">
      <h2 id="chat-heading">Chat</h2>
      <div
        ref={log}
        className="incident-scroll"
        role="log"
        aria-label="Chat messages"
        tabIndex={0}
        onScroll={({ currentTarget: el }) => {
          atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        }}
      >
        {chats.length + pending.length === 0 && <p className="muted">No messages yet.</p>}
        <ul>
          {chats.map((e) => (
            <li key={e.seq}>
              <p className="muted">
                {heading(e.actor?.id === myId ? 'You' : e.actor?.name ?? 'Unknown', e.data.to)},{' '}
                <time dateTime={e.at}>{new Date(e.at).toLocaleTimeString()}</time>
                {e.actor?.id === myId && ' · Sent'}
              </p>
              <p className="incident-text">{e.data.text}</p>
            </li>
          ))}
          {pending.map((item) => (
            <li key={item.clientEventId}>
              <p className="muted">{heading('You', item.content.to)}</p>
              <p className="incident-text">{item.content.text}</p>
              <PendingStatus item={item} outbox={outbox} />
            </li>
          ))}
        </ul>
      </div>
      {cannotSend && <p className="muted">{cannotSend}</p>}
      <form className="incident-form" onSubmit={submit} aria-label="Send a message">
        <label>
          Send to
          <select value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">Everyone</option>
            {others.map((p) => (
              <option key={p.id} value={p.id}>
                {personName(p.id)}
              </option>
            ))}
            {recipientLeft && <option value={to}>{personName(to)} (left)</option>}
          </select>
        </label>
        <label className="incident-wide">
          Message
          <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} rows={2} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={!!cannotSend || recipientLeft || !text.trim()}>
          Send
        </button>
      </form>
      {recipientLeft && !cannotSend && <p role="alert">This person has left. Choose someone else.</p>}
    </section>
  );
}
