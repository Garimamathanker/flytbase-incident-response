import { useSearchParams } from 'react-router-dom';
import { IncidentList } from './IncidentList';
import { IncidentLive } from './IncidentLive';
import { StartIncidentForm } from './StartIncidentForm';
import './incident.css';

/** /incident shows the list; /incident?id=... shows one incident. */
export function IncidentPage() {
  const [params, setParams] = useSearchParams();
  const id = params.get('id');
  const open = (incidentId: string) => setParams({ id: incidentId });

  return (
    <main className="incident-page">
      {id ? (
        <IncidentLive key={id} incidentId={id} onBack={() => setParams({})} />
      ) : (
        <>
          <h1>Incidents</h1>
          <StartIncidentForm onStarted={open} />
          <IncidentList onOpen={open} />
        </>
      )}
    </main>
  );
}
