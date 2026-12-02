import { Navigate, Route, Routes } from 'react-router-dom';
import AppShell from './layout/AppShell';
import Overview from './pages/Overview';
import Sprint from './pages/Sprint';
import WorkItems from './pages/WorkItems';
import People from './pages/People';
import Reports from './pages/Reports';
import Assistant from './pages/Assistant';
import Reviews from './pages/Reviews';
import Integrations from './pages/Integrations';
import Admin from './pages/Admin';

export default function App() {
  return <AppShell><Routes>
    <Route path="/" element={<Overview />} />
    <Route path="/sprint" element={<Sprint />} />
    <Route path="/work-items" element={<WorkItems />} />
    <Route path="/people" element={<People />} />
    <Route path="/reports" element={<Reports />} />
    <Route path="/assistant" element={<Assistant />} />
    <Route path="/reviews" element={<Reviews />} />
    <Route path="/integrations" element={<Integrations />} />
    <Route path="/admin" element={<Admin />} />
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></AppShell>;
}
