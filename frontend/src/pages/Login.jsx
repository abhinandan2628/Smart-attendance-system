import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { loginTeacher, saveAuth } from '../api';

export default function Login({ onLoginSuccess }) {
  const [email, setEmail] = useState('teacher@college.edu');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const data = await loginTeacher(email, password);
      saveAuth(data.access_token, data.user);
      onLoginSuccess(data.user);
    } catch (err) {
      setError(err.message || 'Login failed. Please check your credentials.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-shell">
      <div className="login-card">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            color: '#0f766e',
            fontWeight: 700,
            fontSize: 12,
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            marginBottom: 6,
          }}
        >
          <ShieldCheck size={16} />
          <span>1st-Year College Mini-Project</span>
        </div>

        <h1 style={{ margin: '0 0 6px', fontSize: 22 }}>
          Smart Attendance System
        </h1>
        <p style={{ margin: '0 0 20px', color: '#475569', fontSize: 13 }}>
          Face Recognition with Built-In Browser Camera &amp; Teacher Review
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-field" style={{ marginBottom: 14 }}>
            <label htmlFor="login-email">Teacher Email</label>
            <input
              id="login-email"
              type="email"
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teacher@college.edu"
              required
            />
          </div>

          <div className="form-field" style={{ marginBottom: 18 }}>
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              required
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: '100%' }}
            disabled={loading}
          >
            {loading ? 'Signing in...' : 'Sign In as Teacher'}
          </button>
        </form>

        <div
          style={{
            marginTop: 18,
            padding: '10px 12px',
            background: '#f8fafc',
            border: '1px solid #e2e8f0',
            borderRadius: 6,
            fontSize: 12,
            color: '#475569',
          }}
        >
          Default local teacher login is documented in <code>README.md</code>{' '}
          (<code>teacher@college.edu</code> / <code>teachpass123</code>).
        </div>
      </div>
    </div>
  );
}
