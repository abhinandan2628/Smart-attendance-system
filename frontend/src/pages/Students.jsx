import { useEffect, useState } from 'react';
import { Camera, History, Pencil, Plus, Trash2, X } from 'lucide-react';
import {
  createIdempotencyKey,
  createStudent,
  deleteStudent,
  formatLocalDateTime,
  getStudentAttendance,
  getStudents,
  updateStudent,
} from '../api';
import EnrollModal from '../components/EnrollModal';

const EMPTY_FORM = {
  student_id: '',
  roll_number: '',
  full_name: '',
  class_name: '',
  section: '',
  email: '',
};

export default function Students() {
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  // Search & filter states
  const [search, setSearch] = useState('');
  const [classFilter, setClassFilter] = useState('');
  const [sectionFilter, setSectionFilter] = useState('');
  const [enrolledFilter, setEnrolledFilter] = useState('');

  // Add/Edit form modal state
  const [showFormModal, setShowFormModal] = useState(false);
  const [editingStudent, setEditingStudent] = useState(null);
  const [formData, setFormData] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  // Face enrollment modal state
  const [enrollTarget, setEnrollTarget] = useState(null);

  // Student attendance history modal state
  const [historyData, setHistoryData] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  const loadStudents = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getStudents({
        search: search.trim(),
        class_name: classFilter.trim(),
        section: sectionFilter.trim(),
        is_enrolled: enrolledFilter,
      });
      setStudents(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStudents();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classFilter, sectionFilter, enrolledFilter]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    loadStudents();
  };

  const openAddModal = () => {
    setEditingStudent(null);
    setFormData(EMPTY_FORM);
    setFormError('');
    setShowFormModal(true);
  };

  const openEditModal = (student) => {
    setEditingStudent(student);
    setFormData({
      student_id: student.student_id,
      roll_number: student.roll_number,
      full_name: student.full_name,
      class_name: student.class_name,
      section: student.section,
      email: student.email || '',
    });
    setFormError('');
    setShowFormModal(true);
  };

  const handleFormSubmit = async (e) => {
    e.preventDefault();
    setFormError('');
    setSaving(true);
    try {
      if (editingStudent) {
        await updateStudent(editingStudent.id, formData);
        setFeedback(`Updated student ${formData.full_name}.`);
      } else {
        await createStudent(formData, createIdempotencyKey());
        setFeedback(`Added student ${formData.full_name} (${formData.student_id}).`);
      }
      setShowFormModal(false);
      await loadStudents();
    } catch (err) {
      setFormError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteStudent = async (student) => {
    if (
      !window.confirm(
        `Delete ${student.full_name} (${student.student_id})? This also permanently removes their biometric enrollment and attendance records.`
      )
    ) {
      return;
    }
    setError('');
    setFeedback('');
    try {
      const res = await deleteStudent(student.id);
      setFeedback(res.message);
      await loadStudents();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleViewHistory = async (student) => {
    setHistoryLoading(true);
    setError('');
    try {
      const res = await getStudentAttendance(student.id);
      setHistoryData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setHistoryLoading(false);
    }
  };

  // Distinct class & section options derived from loaded list
  const uniqueClasses = Array.from(new Set(students.map((s) => s.class_name)));
  const uniqueSections = Array.from(new Set(students.map((s) => s.section)));

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {feedback && <div className="alert alert-success">{feedback}</div>}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Student Roster &amp; Face Enrollment</h3>
          <button type="button" className="btn btn-primary" onClick={openAddModal}>
            <Plus size={16} />
            <span>Add Student</span>
          </button>
        </div>

        {/* Search & Filter Toolbar */}
        <form onSubmit={handleSearchSubmit} className="toolbar">
          <input
            type="text"
            className="input"
            style={{ minWidth: 220, flex: 1 }}
            placeholder="Search by Student ID, Roll No., Name, or Email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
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
            value={enrolledFilter}
            onChange={(e) => setEnrolledFilter(e.target.value)}
          >
            <option value="">All Enrollment States</option>
            <option value="true">Enrolled Only</option>
            <option value="false">Not Enrolled</option>
          </select>
          <button type="submit" className="btn">
            Search
          </button>
          {(search || classFilter || sectionFilter || enrolledFilter) && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setSearch('');
                setClassFilter('');
                setSectionFilter('');
                setEnrolledFilter('');
              }}
            >
              Reset
            </button>
          )}
        </form>

        {loading ? (
          <div>Loading students...</div>
        ) : students.length === 0 ? (
          <div className="empty-state">
            <h3>No Students Found</h3>
            <p>
              Add your first student record, then enroll their face with explicit
              consent.
            </p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={openAddModal}
            >
              Add First Student
            </button>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Roll No.</th>
                  <th>Full Name</th>
                  <th>Class &amp; Section</th>
                  <th>Consent</th>
                  <th>Biometric Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {students.map((student) => (
                  <tr key={student.id}>
                    <td>
                      <strong>{student.student_id}</strong>
                    </td>
                    <td>{student.roll_number}</td>
                    <td>
                      <div>{student.full_name}</div>
                      {student.email && (
                        <div style={{ fontSize: 12, color: '#64748b' }}>
                          {student.email}
                        </div>
                      )}
                    </td>
                    <td>
                      {student.class_name} - {student.section}
                    </td>
                    <td>
                      {student.consent_given ? (
                        <span className="badge badge-green">Given</span>
                      ) : (
                        <span className="badge badge-slate">Pending</span>
                      )}
                    </td>
                    <td>
                      {student.is_enrolled ? (
                        student.enrollment_model === 'opencv-sface-v1' ? (
                          <span className="badge badge-green">
                            Enrolled ({student.sample_count} frames)
                          </span>
                        ) : (
                          <span className="badge badge-amber">
                            Legacy ({student.sample_count} frames — Re-enroll)
                          </span>
                        )
                      ) : (
                        <span className="badge badge-amber">Not Enrolled</span>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => setEnrollTarget(student)}
                        >
                          <Camera size={13} />
                          <span>
                            {student.is_enrolled ? 'Manage Face' : 'Enroll Face'}
                          </span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => handleViewHistory(student)}
                        >
                          <History size={13} />
                          <span>History</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => openEditModal(student)}
                        >
                          <Pencil size={13} />
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => handleDeleteStudent(student)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Add / Edit Student Modal */}
      {showFormModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card" style={{ maxWidth: 540 }}>
            <div className="modal-header">
              <h3 style={{ margin: 0, fontSize: 17 }}>
                {editingStudent ? 'Edit Student' : 'Add New Student'}
              </h3>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setShowFormModal(false)}
              >
                <X size={15} />
              </button>
            </div>

            {formError && <div className="alert alert-error">{formError}</div>}

            <form onSubmit={handleFormSubmit}>
              <div className="form-grid" style={{ marginBottom: 14 }}>
                <div className="form-field">
                  <label>Student ID *</label>
                  <input
                    className="input"
                    placeholder="e.g., STU001"
                    value={formData.student_id}
                    onChange={(e) =>
                      setFormData({ ...formData, student_id: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Roll Number *</label>
                  <input
                    className="input"
                    placeholder="e.g., 101"
                    value={formData.roll_number}
                    onChange={(e) =>
                      setFormData({ ...formData, roll_number: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                  <label>Full Name *</label>
                  <input
                    className="input"
                    placeholder="Student full name"
                    value={formData.full_name}
                    onChange={(e) =>
                      setFormData({ ...formData, full_name: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Class *</label>
                  <input
                    className="input"
                    placeholder="e.g., B.Tech CSE"
                    value={formData.class_name}
                    onChange={(e) =>
                      setFormData({ ...formData, class_name: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Section *</label>
                  <input
                    className="input"
                    placeholder="e.g., A"
                    value={formData.section}
                    onChange={(e) =>
                      setFormData({ ...formData, section: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                  <label>Email (Optional)</label>
                  <input
                    type="email"
                    className="input"
                    placeholder="student@college.edu"
                    value={formData.email}
                    onChange={(e) =>
                      setFormData({ ...formData, email: e.target.value })
                    }
                  />
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setShowFormModal(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving
                    ? 'Saving...'
                    : editingStudent
                      ? 'Save Changes'
                      : 'Add Student'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Consent-Based Face Enrollment Modal */}
      {enrollTarget && (
        <EnrollModal
          student={enrollTarget}
          onClose={() => setEnrollTarget(null)}
          onUpdated={async (updatedStudent) => {
            setEnrollTarget(updatedStudent);
            await loadStudents();
          }}
        />
      )}

      {/* Student Attendance History Modal */}
      {(historyLoading || historyData) && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <div className="modal-header">
              <div>
                <h3 style={{ margin: 0, fontSize: 17 }}>
                  {historyData
                    ? `Attendance History — ${historyData.student.full_name}`
                    : 'Loading Attendance History...'}
                </h3>
                {historyData && (
                  <div style={{ fontSize: 12, color: '#64748b' }}>
                    {historyData.student.student_id} |{' '}
                    {historyData.student.class_name} -{' '}
                    {historyData.student.section}
                  </div>
                )}
              </div>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setHistoryData(null)}
              >
                <X size={15} />
              </button>
            </div>

            {historyLoading ? (
              <div>Loading records...</div>
            ) : (
              <>
                <div className="stats-grid" style={{ marginBottom: 16 }}>
                  <div className="stat-card">
                    <div className="stat-label">Total Sessions</div>
                    <div className="stat-value">{historyData.total_sessions}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Present / Absent</div>
                    <div className="stat-value">
                      {historyData.present_count} / {historyData.absent_count}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Attendance %</div>
                    <div className="stat-value">
                      {historyData.attendance_percentage}%
                    </div>
                  </div>
                </div>

                {historyData.records.length === 0 ? (
                  <div className="empty-state">
                    <h3>No Attendance History Yet</h3>
                    <p>
                      This student has not been marked in any attendance session.
                    </p>
                  </div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Session</th>
                          <th>Subject</th>
                          <th>Status</th>
                          <th>Method</th>
                          <th>Confidence</th>
                          <th>Marked At (Local)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {historyData.records.map((rec) => (
                          <tr key={rec.record_id}>
                            <td>{rec.session_date}</td>
                            <td>{rec.session_code}</td>
                            <td>{rec.subject}</td>
                            <td>
                              <span
                                className={`badge ${
                                  rec.status === 'present'
                                    ? 'badge-green'
                                    : 'badge-red'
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
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
