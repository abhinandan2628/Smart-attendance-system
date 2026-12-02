import { Link } from 'react-router-dom';
import { LogOut, Radio } from 'lucide-react';

export default function Navbar({
  title,
  user,
  activeSession,
  backendOnline,
  onLogout,
}) {
  return (
    <>
      <header className="topbar">
        <h2 className="topbar-title">{title}</h2>

        <div className="topbar-meta">
          {activeSession ? (
            <Link to="/live-capture" className="badge badge-green">
              <Radio size={13} />
              <span>
                Active: {activeSession.subject} ({activeSession.class_name}-
                {activeSession.section})
              </span>
            </Link>
          ) : (
            <span className="badge badge-slate">No Active Session</span>
          )}

          {user && (
            <span style={{ fontSize: 13, color: '#475569', fontWeight: 500 }}>
              {user.full_name}
            </span>
          )}

          <button type="button" className="btn btn-sm" onClick={onLogout}>
            <LogOut size={14} />
            <span>Logout</span>
          </button>
        </div>
      </header>

      {backendOnline === false && (
        <div
          className="alert alert-error"
          style={{ margin: '14px 28px 0', borderRadius: 6 }}
        >
          <strong>Backend Offline:</strong> Unable to reach the FastAPI server.
          Start the Python backend (
          <code>uvicorn main:app --reload --port 8000</code>) and refresh.
        </div>
      )}
    </>
  );
}
