import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { BarChart3, CalendarPlus, ClipboardList, UserPlus } from 'lucide-react';
import { getReportsSummary } from '../api';

export default function Dashboard() {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const loadDashboard = async () => {
      setLoading(true);
      setError('');
      try {
        const data = await getReportsSummary();
        if (active) setSummary(data);
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    };
    loadDashboard();
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return <div className="card">Loading live dashboard statistics...</div>;
  }

  if (error) {
    return <div className="alert alert-error">{error}</div>;
  }

  const overview = summary?.overview || {
    total_students: 0,
    total_enrolled_students: 0,
    total_sessions_conducted: 0,
    active_sessions_count: 0,
    today_attendance_percentage: 0,
    latest_session_present_count: 0,
    latest_session_total_count: 0,
    latest_session_label: null,
  };
  const recentSessions = summary?.recent_sessions || [];

  const statusBadgeClass = (status) => {
    if (status === 'active') return 'badge-green';
    if (status === 'scheduled') return 'badge-amber';
    return 'badge-slate';
  };

  return (
    <div>
      {/* 4 Live Database Summary Cards */}
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">Total Enrolled Students</div>
          <div className="stat-value">{overview.total_enrolled_students}</div>
          <div className="stat-sub">
            Out of {overview.total_students} registered student(s)
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">Total Sessions Conducted</div>
          <div className="stat-value">{overview.total_sessions_conducted}</div>
          <div className="stat-sub">
            {overview.active_sessions_count} active session(s) right now
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">Today&apos;s Attendance Percentage</div>
          <div className="stat-value">
            {overview.today_attendance_percentage}%
          </div>
          <div className="stat-sub">Calculated from today&apos;s marked records</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">Present Students in Latest Session</div>
          <div className="stat-value">
            {overview.latest_session_present_count}
            <span style={{ fontSize: 16, fontWeight: 500, color: '#64748b' }}>
              {' '}
              / {overview.latest_session_total_count}
            </span>
          </div>
          <div className="stat-sub">
            {overview.latest_session_label || 'No conducted sessions yet'}
          </div>
        </div>
      </div>

      {/* 4 Quick-Action Buttons */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header" style={{ marginBottom: 12 }}>
          <h3 className="card-title">Quick Actions</h3>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <Link to="/sessions" className="btn btn-primary">
            <CalendarPlus size={16} />
            <span>Start Attendance Session</span>
          </Link>
          <Link to="/students" className="btn">
            <UserPlus size={16} />
            <span>Add Student</span>
          </Link>
          <Link to="/records" className="btn">
            <ClipboardList size={16} />
            <span>View Attendance</span>
          </Link>
          <Link to="/reports" className="btn">
            <BarChart3 size={16} />
            <span>View Reports</span>
          </Link>
        </div>
      </div>

      {/* Recent Attendance Sessions Table */}
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Recent Attendance Sessions</h3>
          <Link to="/sessions" className="btn btn-sm">
            Manage All Sessions
          </Link>
        </div>

        {recentSessions.length === 0 ? (
          <div className="empty-state">
            <h3>No Attendance Sessions Yet</h3>
            <p>
              Create and start your first class session to take live webcam
              attendance.
            </p>
            <Link to="/sessions" className="btn btn-primary">
              Start Attendance Session
            </Link>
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
                  <th>Status</th>
                  <th>Present / Absent</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {recentSessions.map((sess) => (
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
                      <span className={`badge ${statusBadgeClass(sess.status)}`}>
                        {sess.status}
                      </span>
                    </td>
                    <td>
                      {sess.present_count} Present / {sess.absent_count} Absent
                    </td>
                    <td>
                      {sess.status === 'active' ? (
                        <Link
                          to={`/live-capture?sessionId=${sess.id}`}
                          className="btn btn-primary btn-sm"
                        >
                          Open Live Capture
                        </Link>
                      ) : (
                        <Link
                          to={`/records?sessionId=${sess.id}`}
                          className="btn btn-sm"
                        >
                          View Records
                        </Link>
                      )}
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
