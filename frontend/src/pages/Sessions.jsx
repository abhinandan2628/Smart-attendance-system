import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, CheckCircle2, Play, Plus } from 'lucide-react';
import {
  closeSession,
  createIdempotencyKey,
  createSession,
  formatLocalDateTime,
  getLocalTodayIso,
  getSessions,
  getStudents,
  startSession,
} from '../api';

export default function Sessions({ onSessionsChanged }) {
  const navigate = useNavigate();
  const [sessions, setSessions] = useState([]);
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const today = getLocalTodayIso();
  const [form, setForm] = useState({
    class_name: '',
    section: '',
    subject: '',
    session_date: today,
    start_immediately: true,
  });
  const [creating, setCreating] = useState(false);
  const [pendingActionId, setPendingActionId] = useState(null);

  const loadSessions = async () => {
    setLoading(true);
    setError('');
    try {
      const [sessData, studentData] = await Promise.all([
        getSessions(),
        getStudents(),
      ]);
      setSessions(sessData);
      setStudents(studentData);
      if (onSessionsChanged) onSessionsChanged(sessData);

      // Default to the first registered student's class & section if form is empty
      setForm((prev) => {
        if (!prev.class_name && !prev.section && studentData.length > 0) {
          const preferred =
            studentData.find((s) => s.is_enrolled) || studentData[0];
          return {
            ...prev,
            class_name: preferred.class_name,
            section: preferred.section,
          };
        }
        return prev;
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSessions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Build unique Class + Section groups from registered students
  const rosterGroups = Object.values(
    students.reduce((acc, st) => {
      const key = `${st.class_name.toLowerCase()}||${st.section.toLowerCase()}`;
      if (!acc[key]) {
        acc[key] = {
          class_name: st.class_name,
          section: st.section,
          total: 0,
          enrolled: 0,
        };
      }
      acc[key].total += 1;
      if (st.is_enrolled) acc[key].enrolled += 1;
      return acc;
    }, {})
  );

  const matchingRosterStudents = students.filter(
    (st) =>
      st.class_name.trim().toLowerCase() ===
        form.class_name.trim().toLowerCase() &&
      st.section.trim().toLowerCase() === form.section.trim().toLowerCase()
  );
  const matchingEnrolledCount = matchingRosterStudents.filter(
    (s) => s.is_enrolled
  ).length;
  const enrolledGroups = rosterGroups.filter((g) => g.enrolled > 0);

  const handleCreateSession = async (e) => {
    e.preventDefault();
    if (creating) return;
    setError('');
    setFeedback('');
    setCreating(true);
    try {
      const created = await createSession(form, createIdempotencyKey());
      setFeedback(
        `Session ${created.session_code} (${created.subject}) created as ${created.status}.`
      );
      setForm((prev) => ({ ...prev, subject: '' }));
      await loadSessions();
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const handleStartSession = async (sess) => {
    if (pendingActionId === sess.id) return;
    setPendingActionId(sess.id);
    setError('');
    setFeedback('');
    try {
      const started = await startSession(sess.id, createIdempotencyKey());
      setFeedback(`Session ${started.session_code} is now active.`);
      await loadSessions();
    } catch (err) {
      setError(err.message);
    } finally {
      setPendingActionId(null);
    }
  };

  const handleCloseSession = async (sess) => {
    if (pendingActionId === sess.id) return;
    if (
      !window.confirm(
        `Close session ${sess.session_code} (${sess.subject})? Remaining unrecorded students in ${sess.class_name} - ${sess.section} will be marked ABSENT and the session will be locked.`
      )
    ) {
      return;
    }
    setPendingActionId(sess.id);
    setError('');
    setFeedback('');
    try {
      const closed = await closeSession(sess.id, createIdempotencyKey());
      setFeedback(
        `Session ${closed.session_code} closed (${closed.present_count} Present, ${closed.absent_count} Absent).`
      );
      await loadSessions();
    } catch (err) {
      setError(err.message);
    } finally {
      setPendingActionId(null);
    }
  };

  const badgeClass = (status) => {
    if (status === 'active') return 'badge-green';
    if (status === 'scheduled') return 'badge-amber';
    return 'badge-slate';
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {feedback && <div className="alert alert-success">{feedback}</div>}

      {/* Create New Session Card */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <h3 className="card-title">Create Attendance Session</h3>
        </div>

        {/* Quick-select registered Class & Section chips */}
        {rosterGroups.length > 0 && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              flexWrap: 'wrap',
              marginBottom: 12,
            }}
          >
            <span style={{ fontSize: 12, fontWeight: 600, color: '#475569' }}>
              Registered Classes:
            </span>
            {rosterGroups.map((grp) => (
              <button
                key={`${grp.class_name}-${grp.section}`}
                type="button"
                className="btn btn-sm"
                onClick={() =>
                  setForm((prev) => ({
                    ...prev,
                    class_name: grp.class_name,
                    section: grp.section,
                  }))
                }
              >
                {grp.class_name} - {grp.section} ({grp.enrolled}/{grp.total}{' '}
                enrolled)
              </button>
            ))}
          </div>
        )}

        <form onSubmit={handleCreateSession}>
          <div className="form-grid" style={{ marginBottom: 12 }}>
            <div className="form-field">
              <label>Class *</label>
              <input
                className="input"
                list="class-suggestions"
                placeholder="e.g., Btech CSML"
                value={form.class_name}
                onChange={(e) =>
                  setForm({ ...form, class_name: e.target.value })
                }
                required
              />
              <datalist id="class-suggestions">
                {Array.from(new Set(students.map((s) => s.class_name))).map(
                  (cls) => (
                    <option key={cls} value={cls} />
                  )
                )}
              </datalist>
            </div>

            <div className="form-field">
              <label>Section *</label>
              <input
                className="input"
                list="section-suggestions"
                placeholder="e.g., D"
                value={form.section}
                onChange={(e) => setForm({ ...form, section: e.target.value })}
                required
              />
              <datalist id="section-suggestions">
                {Array.from(new Set(students.map((s) => s.section))).map(
                  (sec) => (
                    <option key={sec} value={sec} />
                  )
                )}
              </datalist>
            </div>

            <div className="form-field">
              <label>Subject *</label>
              <input
                className="input"
                placeholder="e.g., Python Programming"
                value={form.subject}
                onChange={(e) => setForm({ ...form, subject: e.target.value })}
                required
              />
            </div>

            <div className="form-field">
              <label>Session Date *</label>
              <input
                type="date"
                className="input"
                value={form.session_date}
                onChange={(e) =>
                  setForm({ ...form, session_date: e.target.value })
                }
                required
              />
            </div>
          </div>

          {/* Live Roster Preview Banner */}
          {form.class_name.trim() && form.section.trim() && (
            <div
              className={`alert ${
                matchingEnrolledCount > 0 ? 'alert-info' : 'alert-warning'
              }`}
              style={{ marginBottom: 12 }}
            >
              {matchingEnrolledCount > 0 ? (
                <span>
                  <strong>Matching Roster:</strong>{' '}
                  {matchingRosterStudents.length} student(s) in{' '}
                  <strong>
                    {form.class_name} - {form.section}
                  </strong>
                  , with <strong>{matchingEnrolledCount}</strong> enrolled for
                  face recognition.
                </span>
              ) : (
                <span>
                  <strong>0 Enrolled Faces in {form.class_name} - {form.section}:</strong>{' '}
                  Face recognition only matches students enrolled in the
                  session&apos;s exact Class &amp; Section.
                  {enrolledGroups.length > 0 && (
                    <>
                      {' '}
                      Your enrolled students are in:{' '}
                      <strong>
                        {enrolledGroups
                          .map((g) => `${g.class_name} - ${g.section}`)
                          .join(', ')}
                      </strong>
                      .
                    </>
                  )}
                </span>
              )}
            </div>
          )}

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <input
                type="checkbox"
                checked={form.start_immediately}
                onChange={(e) =>
                  setForm({ ...form, start_immediately: e.target.checked })
                }
              />
              <span style={{ fontSize: 13 }}>
                Start session immediately (blocks duplicate active sessions)
              </span>
            </label>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={creating}
            >
              <Plus size={16} />
              <span>{creating ? 'Creating...' : 'Create Session'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* Sessions Table */}
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">All Attendance Sessions</h3>
        </div>

        {loading ? (
          <div>Loading sessions...</div>
        ) : sessions.length === 0 ? (
          <div className="empty-state">
            <h3>No Attendance Sessions Created</h3>
            <p>
              Fill in the form above to schedule or start your first class
              attendance session.
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Session Code</th>
                  <th>Date</th>
                  <th>Class &amp; Section</th>
                  <th>Subject</th>
                  <th>Enrolled Roster</th>
                  <th>Marked</th>
                  <th>Timing (Local)</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((sess) => (
                  <tr key={sess.id}>
                    <td>
                      <strong>{sess.session_code}</strong>
                    </td>
                    <td>{sess.session_date}</td>
                    <td>
                      {sess.class_name} - {sess.section}
                    </td>
                    <td>{sess.subject}</td>
                    <td>
                      {sess.enrolled_students} / {sess.total_students} enrolled
                    </td>
                    <td>
                      {sess.present_count} P / {sess.absent_count} A
                    </td>
                    <td style={{ fontSize: 12, color: '#475569' }}>
                      <div>Start: {formatLocalDateTime(sess.started_at)}</div>
                      {sess.closed_at && (
                        <div>Close: {formatLocalDateTime(sess.closed_at)}</div>
                      )}
                    </td>
                    <td>
                      <span className={`badge ${badgeClass(sess.status)}`}>
                        {sess.status}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {sess.status === 'scheduled' && (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={pendingActionId === sess.id}
                            onClick={() => handleStartSession(sess)}
                          >
                            <Play size={13} />
                            <span>Start</span>
                          </button>
                        )}
                        {sess.status === 'active' && (
                          <>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() =>
                                navigate(`/live-capture?sessionId=${sess.id}`)
                              }
                            >
                              <Camera size={13} />
                              <span>Live Capture</span>
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              disabled={pendingActionId === sess.id}
                              onClick={() => handleCloseSession(sess)}
                            >
                              <CheckCircle2 size={13} />
                              <span>Close Session</span>
                            </button>
                          </>
                        )}
                        {sess.status === 'completed' && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              navigate(`/records?sessionId=${sess.id}`)
                            }
                          >
                            View Records
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
