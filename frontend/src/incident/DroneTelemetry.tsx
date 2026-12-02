import type { Snapshot } from './api';

/** Turn any value into [path, text] rows, however deeply it is nested. */
function rows(value: unknown, path = ''): [string, string][] {
  if (value !== null && typeof value === 'object') {
    const entries = Object.entries(value);
    if (entries.length > 0) return entries.flatMap(([key, v]) => rows(v, path ? `${path}.${key}` : key));
  }
  return [[path || 'value', typeof value === 'string' ? value : JSON.stringify(value) ?? '']];
}

interface Props {
  id: string;
  attributes: Snapshot['drones'][string];
}

/** Shows whatever telemetry exists. No attribute or field name is known here (FR-3.3). */
export function DroneTelemetry({ id, attributes }: Props) {
  return (
    <article className="panel" aria-labelledby={`drone-${id}`}>
      <h3 id={`drone-${id}`}>{id}</h3>
      {Object.entries(attributes).map(([attribute, message]) => (
        <section key={attribute} aria-label={`${id} ${attribute}`}>
          <h4>{attribute}</h4>
          <dl>
            {rows(message.payload).map(([path, text]) => (
              <div key={path}>
                <dt>{path}</dt>
                <dd>{text}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </article>
  );
}
