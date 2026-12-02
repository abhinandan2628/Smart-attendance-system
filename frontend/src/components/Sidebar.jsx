import { NavLink } from 'react-router-dom';
import {
  BarChart3,
  CalendarClock,
  Camera,
  ClipboardList,
  LayoutDashboard,
  Settings,
  Users,
} from 'lucide-react';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/students', label: 'Students', icon: Users },
  { to: '/sessions', label: 'Attendance Sessions', icon: CalendarClock },
  { to: '/live-capture', label: 'Live Capture', icon: Camera },
  { to: '/records', label: 'Attendance Records', icon: ClipboardList },
  { to: '/reports', label: 'Reports', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="sidebar-brand-tag">1st-Year Mini Project</div>
        <h1>Smart Attendance System</h1>
      </div>

      <nav className="sidebar-nav" aria-label="Main Navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `sidebar-link${isActive ? ' active' : ''}`
            }
          >
            <Icon size={17} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div>Consent-First Biometrics</div>
        <div>Built-In Device Camera Only</div>
      </div>
    </aside>
  );
}
