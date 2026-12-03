// The normal Vite dev server, plus the bug if its environment flag is on.
import { createServer } from 'vite';

const on = (flag) => ['1', 'true', 'yes', 'on'].includes((process.env[flag] ?? '').trim().toLowerCase());

// [file, text in the product, text with the bug]
const DUPLICATE_JOIN = [
  ['JoinForm.tsx', 'disabled={busy || !ready', 'disabled={!ready'],
  ['JoinForm.tsx', 'void run(() => onJoin(name.trim()));', 'void onJoin(name.trim());'],
  [
    'IncidentLive.tsx',
    'const sessionId = useSessionId();',
    'const tabSession = useSessionId(); const [clickSession, setClickSession] = useState<string | null>(null); const sessionId = clickSession ?? tabSession;',
  ],
  ['IncidentLive.tsx', 'await joinIncident(incidentId, sessionId, name);', 'await joinIncident(incidentId, newSession, name);'],
  ['IncidentLive.tsx', 'if (!sessionId) return;', 'if (!sessionId) return; const newSession = newId();'],
  [
    'IncidentLive.tsx',
    'saveParticipantId(sessionId, incidentId, result.participant.id);',
    "saveParticipantId(newSession, incidentId, result.participant.id); sessionStorage.setItem('incident-session-id', newSession); setClickSession(newSession);",
  ],
  ['IncidentLive.tsx', 'import { readParticipantId, ', 'import { newId, readParticipantId, '],
];

function bugPlugin(edits) {
  return {
    name: 'bugs',
    enforce: 'pre',
    transform(code, id) {
      const path = id.split('?')[0];
      for (const [file, good, bad] of edits) {
        if (!path.endsWith(`/src/incident/${file}`)) continue;
        // Better no page than a bug that is silently missing.
        if (code.split(good).length !== 2) throw new Error(`bugs: not found exactly once in ${file}: ${good}`);
        code = code.replace(good, () => bad);
      }
      return { code, map: null };
    },
  };
}

const server = await createServer({
  configFile: 'vite.config.ts',
  plugins: on('BUG_DUPLICATE_JOIN') ? [bugPlugin(DUPLICATE_JOIN)] : [],
  server: { host: true, port: 5173 },
});
await server.listen();
server.printUrls();
