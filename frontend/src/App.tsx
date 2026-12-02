import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { CockpitPage } from './pages/CockpitPage';
import { IncidentPage } from './incident/IncidentPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<CockpitPage />} />
        <Route path="/incident" element={<IncidentPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
