import { useEffect, useState } from 'react';
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import {
  checkHealth,
  clearAuth,
  getSavedUser,
  getSessions,
  getToken,
} from './api';
import Navbar from './components/Navbar';
import Sidebar from './components/Sidebar';
import Dashboard from './pages/Dashboard';
import LiveCapture from './pages/LiveCapture';
import Login from './pages/Login';
import Records from './pages/Records';
import Reports from './pages/Reports';
import Sessions from './pages/Sessions';
import Settings from './pages/Settings';
import Students from './pages/Students';

const PAGE_TITLES = {
  '/': 'Dashboard',
  '/students': 'Students',
  '/sessions': 'Attendance Sessions',
  '/live-capture': 'Live Capture',
  '/records': 'Attendance Records',
  '/reports': 'Reports',
  '/settings': 'Settings',
};

function ProtectedShell({ user, onLogout }) {
  const location = useLocation();
  const [backendOnline, setBackendOnline] = useState(true);
  const [activeSession, setActiveSession] = useState(null);

  const refreshGlobalStatus = async () => {
    try {
      await checkHealth();
      setBackendOnline(true);
      const activeList = await getSessions({ status: 'active' });
      setActiveSession(activeList.length > 0 ? activeList[0] : null);
    } catch (err) {
      if (err.isOffline) {
        setBackendOnline(false);
      }
    }
  };

  useEffect(() => {
    refreshGlobalStatus();
  }, [location.pathname]);

  const pageTitle = PAGE_TITLES[location.pathname] || 'Smart Attendance System';

  return (
    <div className="app-layout">
      <Sidebar />
      <div className="main-area">
        <Navbar
          title={pageTitle}
          user={user}
          activeSession={activeSession}
          backendOnline={backendOnline}
          onLogout={onLogout}
        />
        <main className="page-content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/students" element={<Students />} />
            <Route
              path="/sessions"
              element={
                <Sessions
                  onSessionsChanged={(allSessions) => {
                    const active = allSessions.find(
                      (s) => s.status === 'active'
                    );
                    setActiveSession(active || null);
                  }}
                />
              }
            />
            <Route
              path="/live-capture"
              element={
                <LiveCapture
                  onSessionsChanged={(activeList) => {
                    setActiveSession(
                      activeList.length > 0 ? activeList[0] : null
                    );
                  }}
                />
              }
            />
            <Route path="/records" element={<Records />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(() =>
    getToken() ? getSavedUser() : null
  );

  useEffect(() => {
    const handleAuthExpired = () => {
      setUser(null);
    };
    window.addEventListener('auth-expired', handleAuthExpired);
    return () => window.removeEventListener('auth-expired', handleAuthExpired);
  }, []);

  const handleLogout = () => {
    clearAuth();
    setUser(null);
  };

  return (
    <BrowserRouter>
      {!user ? (
        <Login onLoginSuccess={(loggedInUser) => setUser(loggedInUser)} />
      ) : (
        <ProtectedShell user={user} onLogout={handleLogout} />
      )}
    </BrowserRouter>
  );
}
