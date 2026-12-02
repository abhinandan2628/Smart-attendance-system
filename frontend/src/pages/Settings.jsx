import { useEffect, useState } from 'react';
import { ShieldCheck, Sliders } from 'lucide-react';
import { getSettings, updateSettings } from '../api';

export default function Settings() {
  const [settings, setSettings] = useState(null);
  const [mode, setMode] = useState('opencv');
  const [matchThreshold, setMatchThreshold] = useState(0.52);
  const [reviewThreshold, setReviewThreshold] = useState(0.36);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  useEffect(() => {
    const loadSettings = async () => {
      setLoading(true);
      setError('');
      try {
        const data = await getSettings();
        setSettings(data);
        setMode(data.face_recognition_mode);
        setMatchThreshold(data.match_threshold);
        setReviewThreshold(data.review_threshold);
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    loadSettings();
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setFeedback('');
    try {
      const updated = await updateSettings({
        face_recognition_mode: mode,
        match_threshold: Number(matchThreshold),
        review_threshold: Number(reviewThreshold),
      });
      setSettings(updated);
      setFeedback('System settings updated.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="card">Loading system settings...</div>;
  }

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Sliders size={18} color="#0f766e" />
            <h3 className="card-title">System Status &amp; Recognition Mode</h3>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {feedback && <div className="alert alert-success">{feedback}</div>}

        {settings && (
          <div style={{ marginBottom: 18 }}>
            <div className="table-wrap">
              <table>
                <tbody>
                  <tr>
                    <td>
                      <strong>Backend Health</strong>
                    </td>
                    <td>
                      <span className="badge badge-green">
                        {settings.backend_status.toUpperCase()}
                      </span>
                    </td>
                  </tr>
                  <tr>
                    <td>
                      <strong>OpenCV Face Detector</strong>
                    </td>
                    <td>
                      {settings.opencv_available ? (
                        <span className="badge badge-green">
                          Ready (OpenCV {settings.opencv_version})
                        </span>
                      ) : (
                        <span className="badge badge-red">Unavailable</span>
                      )}
                    </td>
                  </tr>
                  <tr>
                    <td>
                      <strong>Active Recognition Mode</strong>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          settings.face_recognition_mode === 'opencv'
                            ? 'badge-green'
                            : 'badge-amber'
                        }`}
                      >
                        {settings.face_recognition_mode === 'opencv'
                          ? 'OpenCV Local Face Model'
                          : 'Demo Simulation Mode'}
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}

        <form onSubmit={handleSave}>
          <div className="form-field" style={{ marginBottom: 12 }}>
            <label>Face Recognition Mode</label>
            <select
              className="select"
              value={mode}
              onChange={(e) => setMode(e.target.value)}
            >
              <option value="opencv">
                OpenCV Haar + Local Face Model (Real Webcam Recognition)
              </option>
              <option value="demo">
                Demo Simulation Mode (For Laptops Without a Webcam)
              </option>
            </select>
          </div>

          <div className="form-grid" style={{ marginBottom: 16 }}>
            <div className="form-field">
              <label>High-Confidence Match Threshold (0.25 - 0.98)</label>
              <input
                type="number"
                step="0.01"
                min="0.25"
                max="0.98"
                className="input"
                value={matchThreshold}
                onChange={(e) => setMatchThreshold(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label>Needs-Review Threshold (0.15 - 0.95)</label>
              <input
                type="number"
                step="0.01"
                min="0.15"
                max="0.95"
                className="input"
                value={reviewThreshold}
                onChange={(e) => setReviewThreshold(e.target.value)}
              />
            </div>
          </div>

          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </form>
      </div>

      {/* Student Biometric Privacy Policy */}
      <div className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={18} color="#0f766e" />
            <h3 className="card-title">Student Biometric Privacy Policy</h3>
          </div>
        </div>

        <p style={{ marginTop: 0, color: '#334155' }}>
          {settings?.privacy_notice}
        </p>

        <ul style={{ paddingLeft: 18, color: '#475569', marginBottom: 0 }}>
          <li style={{ marginBottom: 8 }}>
            <strong>Consent First:</strong> The enrollment modal requires ticking
            an explicit consent checkbox before the device webcam can be started.
          </li>
          <li style={{ marginBottom: 8 }}>
            <strong>No Raw Embeddings Exposed:</strong> Stored{' '}
            <code>embedding_blob</code> vectors stay strictly in the SQLite
            backend and are never sent to the browser.
          </li>
          <li style={{ marginBottom: 8 }}>
            <strong>Roster-Bounded Matching:</strong> Live scans compare faces
            exclusively against students enrolled in that active session&apos;s
            class and section.
          </li>
          <li style={{ marginBottom: 8 }}>
            <strong>Human-in-the-Loop Confirmation:</strong> Attendance is never
            saved automatically; the teacher verifies and clicks Confirm &amp;
            Save Attendance.
          </li>
          <li>
            <strong>Right to Delete:</strong> Clicking{' '}
            <strong>Delete Biometric Data</strong> or deleting a student removes
            their <code>biometric_enrollments</code> row immediately.
          </li>
        </ul>
      </div>
    </div>
  );
}
