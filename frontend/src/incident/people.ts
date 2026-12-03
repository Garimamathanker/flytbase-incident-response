import type { IncidentEvent, Participant } from './api';

/** Names may repeat. Two current people with one name get a short id, so a direct message goes to the right one. */
export function uniqueNames(participants: Participant[]): Map<string, string> {
  const count = new Map<string, number>();
  for (const { name } of participants) count.set(name, (count.get(name) ?? 0) + 1);
  return new Map(participants.map((p) => [p.id, count.get(p.name)! > 1 ? `${p.name} #${p.id.slice(0, 4)}` : p.name]));
}

/** Name of someone who may have left: everyone has a join event. */
export function nameOf(id: string, events: IncidentEvent[]): string {
  return events.find((e) => e.actor?.id === id)?.actor?.name ?? 'Unknown';
}
