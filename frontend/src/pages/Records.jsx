import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Pencil, X } from 'lucide-react';
import {
  createIdempotencyKey,
  formatLocalDateTime,
  getAttendanceRecords,
  getSessions,
  updateAttendanceRecord,
} from '../api';

export default function Records() {
  const [searchParams] = useSearchParams();
  const initialSessionId = searchParams.get('sessionId') || '';

  const [records, setRecords] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  // Filters
  const [dateFilter, setDateFilter] = useState('');
  const [classFilter, setClassFilter] = useState('');
  const [sectionFilter, setSectionFilter] = useState('');
  const [sessionFilter, setSessionFilter] = useState(initialSessionId);
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');

  // Manual edit modal
  const [editTarget, setEditTarget] = useState(null);
  const [editStatus, setEditStatus] = useState('present');
  const [editNotes, setEditNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setError('');
    try {
      const [recsData, sessData] = await Promise.all([
        getAttendanceRecords({
          date: dateFilter,
          class_name: classFilter,
          section: sectionFilter,
          session_id: sessionFilter,
          status: statusFilter,
          search: search.trim(),
        }),
        getSessions(),
      ]);
      setRecords(recsData);
      setSessions(sessData);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dateFilter, classFilter, sectionFilter, sessionFilter, statusFilter]);

  const openEditModal = (rec) => {
    setEditTarget(rec);
    setEditStatus(rec.status);
    setEditNotes(rec.notes || '');
  };

  const handleSaveEdit = async (e) => {
    e.preventDefault();
    if (!editTarget || saving) return;
    setSaving(true);
    setError('');
    setFeedback('');
    try {
      await updateAttendanceRecord(
        editTarget.id,
        {
          status: editStatus,
          notes: editNotes,
        },
        createIdempotencyKey()
      );
      setFeedback(
        `Updated attendance for ${editTarget.student_name} to ${editStatus.toUpperCase()}.`
      );
      setEditTarget(null);
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const uniqueClasses = Array.from(new Set(sessions.map((s) => s.class_name)));
  const uniqueSections = Array.from(new Set(sessions.map((s) => s.section)));

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {feedback && <div className="alert alert-success">{feedback}</div>}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Attendance Records</h3>
          <span style={{ fontSize: 12, color: '#64748b' }}>
            {records.length} record(s) displayed
          </span>
        </div>

        {/* Filter Bar */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadData();
          }}
          className="toolbar"
        >
          <input
            type="text"
            className="input"
            placeholder="Search student or subject..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <input
            type="date"
            className="input"
            value={dateFilter}
            onChange={(e) => setDateFilter(e.target.value)}
          />
          <select
            className="select"
            value={classFilter}
            onChange={(e) => setClassFilter(e.target.value)}
          >
            <option value="">All Classes</option>
            {uniqueClasses.map((cls) => (
              <option key={cls} value={cls}>
                {cls}
              </option>
            ))}
          </select>
          <select
            className="select"
            value={sectionFilter}
            onChange={(e) => setSectionFilter(e.target.value)}
          >
            <option value="">All Sections</option>
            {uniqueSections.map((sec) => (
              <option key={sec} value={sec}>
                Section {sec}
              </option>
            ))}
          </select>
          <select
            className="select"
            value={sessionFilter}
            onChange={(e) => setSessionFilter(e.target.value)}
          >
            <option value="">All Sessions</option>
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.session_code} ({s.subject})
              </option>
            ))}
          </select>
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="present">Present</option>
            <option value="absent">Absent</option>
          </select>
          <button type="submit" className="btn">
            Apply
          </button>
          {(dateFilter ||
            classFilter ||
            sectionFilter ||
            sessionFilter ||
            statusFilter ||
            search) && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setDateFilter('');
                setClassFilter('');
                setSectionFilter('');
                setSessionFilter('');
                setStatusFilter('');
                setSearch('');
              }}
            >
              Reset
            </button>
          )}
        </form>

        {loading ? (
          <div>Loading attendance records...</div>
        ) : records.length === 0 ? (
          <div className="empty-state">
            <h3>No Attendance Records Found</h3>
            <p>
              Take live attendance during an active session or clear your active
              filters.
            </p>
            <Link to="/sessions" className="btn btn-primary">
              Go to Attendance Sessions
            </Link>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Session</th>
                  <th>Class &amp; Sec</th>
                  <th>Subject</th>
                  <th>Student</th>
                  <th>Status</th>
                  <th>Method</th>
                  <th>Confidence</th>
                  <th>Marked At (Local)</th>
                  <th>Notes</th>
                  <th>Edit</th>
                </tr>
              </thead>
              <tbody>
                {records.map((rec) => (
                  <tr key={rec.id}>
                    <td>{rec.session_date}</td>
                    <td>{rec.session_code}</td>
                    <td>
                      {rec.class_name} - {rec.section}
                    </td>
                    <td>{rec.subject}</td>
                    <td>
                      <div>
                        <strong>{rec.student_name}</strong>
                      </div>
                      <div style={{ fontSize: 12, color: '#64748b' }}>
                        {rec.student_code} | Roll {rec.roll_number}
                      </div>
                    </td>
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
                    <td style={{ maxWidth: 180, fontSize: 12, color: '#475569' }}>
                      {rec.notes || '-'}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => openEditModal(rec)}
                      >
                        <Pencil size={13} />
                        <span>Edit</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Manual Status Edit Modal */}
      {editTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card" style={{ maxWidth: 440 }}>
            <div className="modal-header">
              <h3 style={{ margin: 0, fontSize: 16 }}>
                Edit Attendance — {editTarget.student_name}
              </h3>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setEditTarget(null)}
              >
                <X size={15} />
              </button>
            </div>

            <form onSubmit={handleSaveEdit}>
              <div className="form-field" style={{ marginBottom: 12 }}>
                <label>Status</label>
                <select
                  className="select"
                  value={editStatus}
                  onChange={(e) => setEditStatus(e.target.value)}
                >
                  <option value="present">Present</option>
                  <option value="absent">Absent</option>
                </select>
              </div>

              <div className="form-field" style={{ marginBottom: 16 }}>
                <label>Teacher Note (Optional)</label>
                <input
                  className="input"
                  placeholder="Reason for manual status change..."
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                />
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setEditTarget(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={saving}
                >
                  {saving ? 'Updating...' : 'Save Change'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
