import type { TelemetryMessage } from './api';
import { freshness } from './freshness';
import { useTick } from './useTick';

interface Props {
  id: string;
  attributes: Record<string, TelemetryMessage>;
  connected: boolean;
  serverNow: () => number;
}

export function FreshnessLabel({ id, attributes, connected, serverNow }: Props) {
  useTick();
  const state = freshness(attributes, connected, serverNow());
  return (
    <span className={`incident-freshness ${state.toLowerCase()}`} data-testid={`freshness-${id}`}>
      {state}
    </span>
  );
}
