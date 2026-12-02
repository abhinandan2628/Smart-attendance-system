import { useEffect, useState } from 'react';
import { AlertTriangle, Download, FileSpreadsheet, FileText } from 'lucide-react';
import { downloadReportFile, getReportsSummary } from '../api';

export default function Reports() {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState('');
  const [error, setError] = useState('');
  const [activeTab, setActiveTab] = useState('students');

  // Filter states
  const [classFilter, setClassFilter] = useState('');
  const [sectionFilter, setSectionFilter] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const loadSummary = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getReportsSummary({
        class_name: classFilter.trim(),
        section: sectionFilter.trim(),
        start_date: startDate,
        end_date: endDate,
      });
      setSummary(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSummary();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classFilter, sectionFilter, startDate, endDate]);

  const handleExport = async (type) => {
    setExporting(type);
    setError('');
    try {
      await downloadReportFile(type, {
        class_name: classFilter.trim(),
        section: sectionFilter.trim(),
        filename: `attendance_${type}_report`,
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting('');
    }
  };

  const classOptions = Array.from(
    new Set((summary?.class_summary || []).map((c) => c.class_name))
  );
  const sectionOptions = Array.from(
    new Set((summary?.class_summary || []).map((c) => c.section))
  );

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title">Attendance Analytics &amp; Exports</h3>
            <div style={{ fontSize: 12, color: '#64748b' }}>
              All percentages are computed live from SQLite attendance records.
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn"
              onClick={() => handleExport('csv')}
              disabled={exporting === 'csv'}
            >
              <FileSpreadsheet size={15} />
              <span>
                {exporting === 'csv' ? 'Exporting...' : 'Export CSV'}
              </span>
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => handleExport('pdf')}
              disabled={exporting === 'pdf'}
            >
              <FileText size={15} />
              <span>
                {exporting === 'pdf' ? 'Exporting...' : 'Export PDF'}
              </span>
            </button>
          </div>
        </div>

        {/* Filters */}
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <select
            className="select"
            value={classFilter}
            onChange={(e) => setClassFilter(e.target.value)}
          >
            <option value="">All Classes</option>
            {classOptions.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            className="select"
            value={sectionFilter}
            onChange={(e) => setSectionFilter(e.target.value)}
          >
            <option value="">All Sections</option>
            {sectionOptions.map((s) => (
              <option key={s} value={s}>
                Section {s}
              </option>
            ))}
          </select>

          <input
            type="date"
            className="input"
            aria-label="Start Date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
          />
          <input
            type="date"
            className="input"
            aria-label="End Date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
          />

          {(classFilter || sectionFilter || startDate || endDate) && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setClassFilter('');
                setSectionFilter('');
                setStartDate('');
                setEndDate('');
              }}
            >
              Reset Filters
            </button>
          )}
        </div>
      </div>

      {/* Report Tabs */}
      <div className="card">
        <div className="tab-row">
          <button
            type="button"
            className={`tab-btn${activeTab === 'students' ? ' active' : ''}`}
            onClick={() => setActiveTab('students')}
          >
            Student-Wise Summary
          </button>
          <button
            type="button"
            className={`tab-btn${activeTab === 'sessions' ? ' active' : ''}`}
            onClick={() => setActiveTab('sessions')}
          >
            Session-Wise Summary
          </button>
          <button
            type="button"
            className={`tab-btn${activeTab === 'classes' ? ' active' : ''}`}
            onClick={() => setActiveTab('classes')}
          >
            Class-Wise Summary
          </button>
          <button
            type="button"
            className={`tab-btn${activeTab === 'daily' ? ' active' : ''}`}
            onClick={() => setActiveTab('daily')}
          >
            Daily Summary
          </button>
        </div>

        {loading ? (
          <div>Loading report summaries...</div>
        ) : !summary ? null : activeTab === 'students' ? (
          summary.student_summary.length === 0 ? (
            <div className="empty-state">
              <h3>No Student Attendance Data</h3>
              <p>Add students and mark attendance sessions to view reports.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Student ID</th>
                    <th>Roll No.</th>
                    <th>Student Name</th>
                    <th>Class &amp; Sec</th>
                    <th>Present / Marked</th>
                    <th>Attendance %</th>
                    <th>Standing</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.student_summary.map((st) => (
                    <tr key={st.student_db_id}>
                      <td>
                        <strong>{st.student_id}</strong>
                      </td>
                      <td>{st.roll_number}</td>
                      <td>{st.full_name}</td>
                      <td>
                        {st.class_name} - {st.section}
                      </td>
                      <td>
                        {st.present_count} / {st.total_marked}
                      </td>
                      <td>
                        <strong>{st.attendance_percentage}%</strong>
                      </td>
                      <td>
                        {st.total_marked === 0 ? (
                          <span className="badge badge-slate">
                            No sessions yet
                          </span>
                        ) : st.low_attendance ? (
                          <span className="badge badge-red">
                            <AlertTriangle size={12} />
                            <span>&lt;75% Low Attendance</span>
                          </span>
                        ) : (
                          <span className="badge badge-green">Satisfactory</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : activeTab === 'sessions' ? (
          summary.session_summary.length === 0 ? (
            <div className="empty-state">
              <h3>No Sessions Found</h3>
              <p>No sessions matched your report filter.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Session Code</th>
                    <th>Class &amp; Sec</th>
                    <th>Subject</th>
                    <th>Status</th>
                    <th>Present</th>
                    <th>Absent</th>
                    <th>Attendance %</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.session_summary.map((sess) => (
                    <tr key={sess.session_id}>
                      <td>{sess.session_date}</td>
                      <td>
                        <strong>{sess.session_code}</strong>
                      </td>
                      <td>
                        {sess.class_name} - {sess.section}
                      </td>
                      <td>{sess.subject}</td>
                      <td>
                        <span className="badge badge-slate">{sess.status}</span>
                      </td>
                      <td>{sess.present_count}</td>
                      <td>{sess.absent_count}</td>
                      <td>
                        <strong>{sess.attendance_percentage}%</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : activeTab === 'classes' ? (
          summary.class_summary.length === 0 ? (
            <div className="empty-state">
              <h3>No Class Data Found</h3>
              <p>Register students to view class-level summaries.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Class</th>
                    <th>Section</th>
                    <th>Enrolled / Total</th>
                    <th>Sessions</th>
                    <th>Present</th>
                    <th>Absent</th>
                    <th>Attendance %</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.class_summary.map((cls) => (
                    <tr key={`${cls.class_name}-${cls.section}`}>
                      <td>
                        <strong>{cls.class_name}</strong>
                      </td>
                      <td>{cls.section}</td>
                      <td>
                        {cls.enrolled_students} / {cls.total_students}
                      </td>
                      <td>{cls.sessions_count}</td>
                      <td>{cls.present_count}</td>
                      <td>{cls.absent_count}</td>
                      <td>
                        <strong>{cls.attendance_percentage}%</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : summary.daily_summary.length === 0 ? (
          <div className="empty-state">
            <h3>No Daily Summaries Yet</h3>
            <p>Conduct an attendance session to generate daily metrics.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Sessions</th>
                  <th>Present</th>
                  <th>Absent</th>
                  <th>Total Marked</th>
                  <th>Attendance %</th>
                </tr>
              </thead>
              <tbody>
                {summary.daily_summary.map((day) => (
                  <tr key={day.date}>
                    <td>
                      <strong>{day.date}</strong>
                    </td>
                    <td>{day.sessions_count}</td>
                    <td>{day.present_count}</td>
                    <td>{day.absent_count}</td>
                    <td>{day.total_marked}</td>
                    <td>
                      <strong>{day.attendance_percentage}%</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div style={{ marginTop: 12, fontSize: 12, color: '#64748b' }}>
        <Download
          size={13}
          style={{ verticalAlign: 'text-bottom', marginRight: 5 }}
        />
        Use Export CSV or Export PDF above to download filtered records.
      </div>
    </div>
  );
}
