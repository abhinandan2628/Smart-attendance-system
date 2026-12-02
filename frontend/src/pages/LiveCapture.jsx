import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, Play, ShieldAlert } from 'lucide-react';
import {
  closeSession,
  confirmSessionAttendance,
  createIdempotencyKey,
  formatLocalDateTime,
  getAttendanceRecords,
  getSessions,
  getSettings,
  getStudents,
  recognizeSessionFrame,
} from '../api';
import WebcamCapture from '../components/WebcamCapture';

const LAST_SESSION_KEY = 'smart_attendance_last_active_session';

function getQueueStorageKey(sessionId) {
  return `smart_attendance_review_queue_${sessionId}`;
}

export default function LiveCapture({ onSessionsChanged }) {
  const [searchParams] = useSearchParams();
  const initialSessionId = searchParams.get('sessionId');

  const [activeSessions, setActiveSessions] = useState([]);
  const [selectedSessionId, setSelectedSessionId] = useState('');
  const [classRoster, setClassRoster] = useState([]);
  const [allEnrolledClasses, setAllEnrolledClasses] = useState([]);
  const [existingRecords, setExistingRecords] = useState([]);
  const [settings, setSettings] = useState(null);

  const [reviewItems, setReviewItems] = useState([]);
  const [confirmIdempotencyKey, setConfirmIdempotencyKey] = useState(() =>
    createIdempotencyKey()
  );
  const [scanMessage, setScanMessage] = useState('');
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  const selectedSession =
    activeSessions.find((s) => String(s.id) === String(selectedSessionId)) ||
    null;

  const loadSessionContext = async (sessObj) => {
    if (!sessObj) {
      setClassRoster([]);
      setExistingRecords([]);
      return;
    }
    const [roster, records] = await Promise.all([
      getStudents({
        class_name: sessObj.class_name,
        section: sessObj.section,
      }),
      getAttendanceRecords({ session_id: sessObj.id }),
    ]);
    setClassRoster(roster);
    setExistingRecords(records);
  };

  const loadInitial = async () => {
    setLoading(true);
    setError('');
    try {
      const [sessionsData, settingsData, allEnrolled] = await Promise.all([
        getSessions({ status: 'active' }),
        getSettings(),
        getStudents({ is_enrolled: true }),
      ]);
      setActiveSessions(sessionsData);
      setSettings(settingsData);
      setAllEnrolledClasses(
        Array.from(
          new Set(allEnrolled.map((s) => `${s.class_name} - ${s.section}`))
        )
      );
      if (onSessionsChanged) onSessionsChanged(sessionsData);

      let chosen = null;
      if (initialSessionId) {
        chosen = sessionsData.find(
          (s) => String(s.id) === String(initialSessionId)
        );
      }
      if (!chosen) {
        const savedId = localStorage.getItem(LAST_SESSION_KEY);
        if (savedId) {
          chosen = sessionsData.find((s) => String(s.id) === String(savedId));
        }
      }
      if (!chosen && sessionsData.length > 0) {
        chosen = sessionsData[0];
      }

      if (chosen) {
        setSelectedSessionId(String(chosen.id));
        localStorage.setItem(LAST_SESSION_KEY, String(chosen.id));
        const savedQueue = sessionStorage.getItem(getQueueStorageKey(chosen.id));
        if (savedQueue) {
          try {
            setReviewItems(JSON.parse(savedQueue));
          } catch {
            setReviewItems([]);
          }
        }
        await loadSessionContext(chosen);
      } else {
        setSelectedSessionId('');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialSessionId]);

  const handleSelectSession = async (newId) => {
    setSelectedSessionId(newId);
    if (newId) {
      localStorage.setItem(LAST_SESSION_KEY, String(newId));
      const savedQueue = sessionStorage.getItem(getQueueStorageKey(newId));
      if (savedQueue) {
        try {
          setReviewItems(JSON.parse(savedQueue));
        } catch {
          setReviewItems([]);
        }
      } else {
        setReviewItems([]);
      }
    } else {
      setReviewItems([]);
    }
    setScanMessage('');
    setError('');
    setSuccessMsg('');
    const sessObj = activeSessions.find((s) => String(s.id) === String(newId));
    try {
      await loadSessionContext(sessObj);
    } catch (err) {
      setError(err.message);
    }
  };

  const persistReviewQueue = (sessionId, items) => {
    if (!sessionId) return;
    if (items && items.length > 0) {
      sessionStorage.setItem(getQueueStorageKey(sessionId), JSON.stringify(items));
    } else {
      sessionStorage.removeItem(getQueueStorageKey(sessionId));
    }
  };

  const processRecognitionResponse = (res) => {
    setScanMessage(res.message);
    const items = res.results.map((item) => ({
      ...item,
      selectedStudentDbId: item.student_db_id ? String(item.student_db_id) : '',
      selectedStatus: 'present',
      checked: item.match_status === 'Matched' && !item.already_marked,
    }));
    setReviewItems(items);
    setConfirmIdempotencyKey(createIdempotencyKey());
    persistReviewQueue(selectedSessionId, items);
  };

  const handleCaptureFrame = async (jpegBase64) => {
    if (!selectedSession) return;
    setScanning(true);
    setError('');
    setSuccessMsg('');
    try {
      const res = await recognizeSessionFrame(selectedSession.id, {
        image_base64: jpegBase64,
        demo_simulate: false,
      });
      processRecognitionResponse(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setScanning(false);
    }
  };

  const handleDemoSimulate = async () => {
    if (!selectedSession) return;
    setScanning(true);
    setError('');
    setSuccessMsg('');
    try {
      const res = await recognizeSessionFrame(selectedSession.id, {
        demo_simulate: true,
      });
      processRecognitionResponse(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setScanning(false);
    }
  };

  const updateReviewItem = (index, patch) => {
    setConfirmIdempotencyKey(createIdempotencyKey());
    setReviewItems((prev) => {
      const next = prev.map((item, idx) =>
        idx === index ? { ...item, ...patch } : item
      );
      persistReviewQueue(selectedSessionId, next);
      return next;
    });
  };

  const handleConfirmAttendance = async () => {
    if (!selectedSession) return;
    setError('');
    setSuccessMsg('');

    const chosen = reviewItems.filter(
      (item) => item.checked && item.selectedStudentDbId
    );
    if (chosen.length === 0) {
      setError(
        'Select at least one verified student in the review list before saving.'
      );
      return;
    }

    // Prevent submitting the same student twice from two faces in one batch
    const seen = new Set();
    for (const item of chosen) {
      if (seen.has(item.selectedStudentDbId)) {
        setError(
          'A student is selected more than once in the review list. Uncheck duplicate rows.'
        );
        return;
      }
      seen.add(item.selectedStudentDbId);
    }

    setSaving(true);
    try {
      const payload = {
        records: chosen.map((item) => ({
          student_id: Number(item.selectedStudentDbId),
          status: item.selectedStatus,
          verification_method:
            item.match_status === 'Unrecognized'
              ? 'manual_override'
              : item.verification_method || 'face_recognition',
          confidence_score:
            item.match_status === 'Unrecognized' ? null : item.confidence_score,
          notes:
            item.match_status === 'Needs Review'
              ? 'Teacher reviewed low/ambiguous match'
              : null,
        })),
      };

      const saved = await confirmSessionAttendance(
        selectedSession.id,
        payload,
        confirmIdempotencyKey
      );
      setSuccessMsg(
        `Confirmed and saved attendance for ${saved.length} student(s).`
      );
      setReviewItems([]);
      setConfirmIdempotencyKey(createIdempotencyKey());
      persistReviewQueue(selectedSession.id, []);
      await loadSessionContext(selectedSession);
      const refreshedSessions = await getSessions({ status: 'active' });
      setActiveSessions(refreshedSessions);
      if (onSessionsChanged) onSessionsChanged(refreshedSessions);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleCloseSession = async () => {
    if (!selectedSession) return;
    if (
      !window.confirm(
        `Close session ${selectedSession.session_code}? Any remaining unrecorded students in ${selectedSession.class_name} - ${selectedSession.section} will be marked ABSENT and the session will be locked.`
      )
    ) {
      return;
    }

    setError('');
    setSuccessMsg('');
    try {
      const closed = await closeSession(
        selectedSession.id,
        createIdempotencyKey()
      );
      setSuccessMsg(
        `Session ${closed.session_code} completed (${closed.present_count} Present, ${closed.absent_count} Absent).`
      );
      setReviewItems([]);
      persistReviewQueue(selectedSession.id, []);
      localStorage.removeItem(LAST_SESSION_KEY);
      await loadInitial();
    } catch (err) {
      setError(err.message);
    }
  };

  if (loading) {
    return <div className="card">Loading active attendance sessions...</div>;
  }

  if (activeSessions.length === 0) {
    return (
      <div className="card">
        <div className="empty-state">
          <h3>No Active Attendance Session</h3>
          <p>
            Live webcam capture requires an active session. Start a scheduled
            session or create a new one first.
          </p>
          <Link to="/sessions" className="btn btn-primary">
            <Play size={15} />
            <span>Go to Attendance Sessions</span>
          </Link>
        </div>
      </div>
    );
  }

  const markedStudentIds = new Set(existingRecords.map((r) => r.student_db_id));
  const legacyEnrolled = classRoster.filter(
    (st) => st.is_enrolled && st.enrollment_model !== 'opencv-sface-v1'
  );
  const matchBadgeClass = (status) => {
    if (status === 'Matched') return 'badge-green';
    if (status === 'Needs Review') return 'badge-amber';
    return 'badge-red';
  };

  return (
    <div>
      {settings?.face_recognition_mode === 'demo' && (
        <div className="alert alert-warning">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <AlertTriangle size={17} />
            <span>
              <strong>Demo Simulation Mode Active:</strong> Live camera scanning
              is in simulation mode (configurable in Settings). Simulated
              detections still require manual teacher confirmation.
            </span>
          </div>
        </div>
      )}

      {error && <div className="alert alert-error">{error}</div>}
      {successMsg && <div className="alert alert-success">{successMsg}</div>}

      {selectedSession && selectedSession.enrolled_students === 0 && (
        <div className="alert alert-warning">
          <strong>
            0 Enrolled Faces in {selectedSession.class_name} -{' '}
            {selectedSession.section}:
          </strong>{' '}
          Every scanned face will appear as <em>Unrecognized</em> until students
          in this exact Class &amp; Section are enrolled.
          {allEnrolledClasses.length > 0 && (
            <>
              {' '}
              Your enrolled students are currently in:{' '}
              <strong>{allEnrolledClasses.join(', ')}</strong>.{' '}
              <Link to="/sessions" style={{ fontWeight: 700 }}>
                Create or start a matching session
              </Link>
              .
            </>
          )}
        </div>
      )}

      {legacyEnrolled.length > 0 && (
        <div className="alert alert-warning">
          <strong>Legacy Face Template Detected:</strong>{' '}
          {legacyEnrolled.map((s) => `${s.full_name} (${s.student_id})`).join(', ')}{' '}
          still uses the older enrollment format and cannot be matched by SFace.{' '}
          <Link to="/students" style={{ fontWeight: 700 }}>
            Re-enroll once under Students -&gt; Manage Face
          </Link>
          .
        </div>
      )}

      {/* Active Session Header Bar */}
      <div className="card" style={{ marginBottom: 18 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 14,
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label htmlFor="active-session-select" style={{ fontWeight: 600 }}>
              Active Session:
            </label>
            <select
              id="active-session-select"
              className="select"
              value={selectedSessionId}
              onChange={(e) => handleSelectSession(e.target.value)}
            >
              {activeSessions.map((sess) => (
                <option key={sess.id} value={sess.id}>
                  {sess.session_code} — {sess.subject} ({sess.class_name}-
                  {sess.section})
                </option>
              ))}
            </select>
            {selectedSession && (
              <span className="badge badge-slate">
                Enrolled Roster: {selectedSession.enrolled_students} /{' '}
                {selectedSession.total_students}
              </span>
            )}
          </div>

          {selectedSession && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={handleCloseSession}
            >
              <CheckCircle2 size={15} />
              <span>Close Session &amp; Mark Remaining Absent</span>
            </button>
          )}
        </div>
      </div>

      <div className="grid-2">
        {/* Left Panel: Built-In Browser Webcam */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Built-In Device Camera</h3>
            <span style={{ fontSize: 12, color: '#64748b' }}>
              Roster-only matching ({selectedSession?.class_name}-
              {selectedSession?.section})
            </span>
          </div>

          <WebcamCapture
            actionLabel={scanning ? 'Scanning Frame...' : 'Capture & Scan Face'}
            captureDisabled={scanning}
            onCaptureFrame={handleCaptureFrame}
            extraControls={
              settings?.face_recognition_mode === 'demo' ? (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={handleDemoSimulate}
                  disabled={scanning}
                >
                  Simulate Roster Scan (Demo)
                </button>
              ) : null
            }
          />

          <div
            style={{
              marginTop: 12,
              fontSize: 12,
              color: '#475569',
            }}
          >
            Matches are never saved automatically. Captured faces are matched
            strictly against enrolled students in{' '}
            <strong>
              {selectedSession?.class_name} - {selectedSession?.section}
            </strong>{' '}
            and listed on the right for teacher review.
          </div>
        </div>

        {/* Right Panel: Teacher-Reviewed Recognition Results */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Teacher Verification Queue</h3>
            {reviewItems.length > 0 && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={handleConfirmAttendance}
                disabled={saving}
              >
                <CheckCircle2 size={14} />
                <span>
                  {saving ? 'Saving...' : 'Confirm & Save Attendance'}
                </span>
              </button>
            )}
          </div>

          {scanMessage && (
            <div className="alert alert-info" style={{ marginBottom: 12 }}>
              {scanMessage}
            </div>
          )}

          {reviewItems.length === 0 ? (
            <div className="empty-state">
              <h3>No Frame Scanned Yet</h3>
              <p>
                Click <strong>Start Camera</strong> and{' '}
                <strong>Capture &amp; Scan Face</strong> to identify students
                before confirming attendance.
              </p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {reviewItems.map((item, idx) => {
                const isAlreadyMarked =
                  item.already_marked ||
                  (item.selectedStudentDbId &&
                    markedStudentIds.has(Number(item.selectedStudentDbId)));

                return (
                  <div
                    key={idx}
                    style={{
                      border: '1px solid #e2e8f0',
                      borderRadius: 6,
                      padding: 12,
                      background: '#f8fafc',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 8,
                        marginBottom: 8,
                        flexWrap: 'wrap',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <input
                          type="checkbox"
                          checked={item.checked && !isAlreadyMarked}
                          disabled={isAlreadyMarked || !item.selectedStudentDbId}
                          onChange={(e) =>
                            updateReviewItem(idx, { checked: e.target.checked })
                          }
                        />
                        <strong>Face #{item.face_index}</strong>
                        <span
                          className={`badge ${matchBadgeClass(item.match_status)}`}
                        >
                          {item.match_status}
                        </span>
                        {item.match_status !== 'Unrecognized' && (
                          <span style={{ fontSize: 12, color: '#475569' }}>
                            Confidence: {Math.round(item.confidence_score * 100)}%
                          </span>
                        )}
                      </div>

                      {isAlreadyMarked && (
                        <span className="badge badge-slate">
                          Already Marked ({item.existing_status || 'recorded'})
                        </span>
                      )}
                    </div>

                    <div style={{ fontSize: 12, color: '#475569', marginBottom: 8 }}>
                      {item.full_name && (
                        <div style={{ fontWeight: 700, color: '#0f172a', marginBottom: 3 }}>
                          Candidate: {item.full_name} ({item.student_id} | Roll{' '}
                          {item.roll_number})
                        </div>
                      )}
                      {item.reason}
                    </div>

                    <div
                      style={{
                        display: 'flex',
                        gap: 8,
                        flexWrap: 'wrap',
                        alignItems: 'center',
                      }}
                    >
                      <select
                        className="select"
                        style={{ flex: 1, minWidth: 180 }}
                        value={item.selectedStudentDbId}
                        onChange={(e) => {
                          const val = e.target.value;
                          updateReviewItem(idx, {
                            selectedStudentDbId: val,
                            checked: Boolean(val) && !markedStudentIds.has(Number(val)),
                          });
                        }}
                      >
                        <option value="">
                          {item.match_status === 'Unrecognized'
                            ? '-- Unrecognized (Ignore or pick roster student) --'
                            : '-- Select Student --'}
                        </option>
                        {classRoster.map((st) => (
                          <option key={st.id} value={st.id}>
                            {st.full_name} ({st.student_id} / Roll {st.roll_number})
                            {markedStudentIds.has(st.id) ? ' [Already Marked]' : ''}
                          </option>
                        ))}
                      </select>

                      <select
                        className="select"
                        value={item.selectedStatus}
                        onChange={(e) =>
                          updateReviewItem(idx, {
                            selectedStatus: e.target.value,
                          })
                        }
                      >
                        <option value="present">Present</option>
                        <option value="absent">Absent</option>
                      </select>
                    </div>
                  </div>
                );
              })}

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginTop: 6,
                }}
              >
                <span style={{ fontSize: 12, color: '#64748b' }}>
                  <ShieldAlert
                    size={13}
                    style={{ verticalAlign: 'text-bottom', marginRight: 4 }}
                  />
                  Only checked rows are saved to SQLite.
                </span>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleConfirmAttendance}
                  disabled={saving}
                >
                  {saving ? 'Saving...' : 'Confirm & Save Attendance'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Already Recorded Students for This Session */}
      <div className="card" style={{ marginTop: 18 }}>
        <div className="card-header">
          <h3 className="card-title">
            Confirmed Records in This Session ({existingRecords.length})
          </h3>
        </div>

        {existingRecords.length === 0 ? (
          <div style={{ fontSize: 13, color: '#64748b' }}>
            No students confirmed yet for this session.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Roll No.</th>
                  <th>Name</th>
                  <th>Status</th>
                  <th>Method</th>
                  <th>Confidence</th>
                  <th>Marked At (Local)</th>
                </tr>
              </thead>
              <tbody>
                {existingRecords.map((rec) => (
                  <tr key={rec.id}>
                    <td>{rec.student_code}</td>
                    <td>{rec.roll_number}</td>
                    <td>{rec.student_name}</td>
                    <td>
                      <span
                        className={`badge ${
                          rec.status === 'present' ? 'badge-green' : 'badge-red'
                        }`}
                      >
                        {rec.status}
                      </span>
                    </td>
                    <td>{rec.verification_method}</td>
                    <td>
                      {rec.confidence_score !== null
                        ? `${Math.round(rec.confidence_score * 100)}%`
                        : '-'}
                    </td>
                    <td style={{ fontSize: 12, color: '#475569' }}>
                      {formatLocalDateTime(rec.marked_at)}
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
