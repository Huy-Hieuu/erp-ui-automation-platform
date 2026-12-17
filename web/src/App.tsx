import { NavLink, Route, Routes } from 'react-router'
import { EmptyState } from './components/States'
import { DetailPage } from './pages/detail/DetailPage'
import { PortalPage } from './pages/portal/PortalPage'
import { QueuePage } from './pages/QueuePage'
import { RobotsPage } from './pages/RobotsPage'
import './App.css'

const NAV_ITEMS = [
  { to: '/', label: 'Review queue', end: true },
  { to: '/robots', label: 'Robots', end: false },
  { to: '/portal', label: 'Portal', end: false },
]

export function App() {
  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <NavLink to="/" className="brand" aria-label="Registry Desk home">
            <span className="brand-mark" aria-hidden="true">
              R
            </span>
            <span className="brand-name">Registry Desk</span>
            <span className="brand-env">Utopia · demo</span>
          </NavLink>
          <nav className="topnav" aria-label="Primary">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => (isActive ? 'topnav-link is-active' : 'topnav-link')}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="topbar-user" title="Signed in as registrar.demo">
            <span className="topbar-avatar" aria-hidden="true">
              RD
            </span>
            <span className="topbar-username">registrar.demo</span>
          </div>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<QueuePage />} />
          <Route path="/applications/:id" element={<DetailPage />} />
          <Route path="/robots" element={<RobotsPage />} />
          <Route path="/portal" element={<PortalPage />} />
          <Route
            path="*"
            element={
              <div className="page">
                <EmptyState icon="help" title="Page not found">
                  <NavLink to="/">Back to the review queue</NavLink>
                </EmptyState>
              </div>
            }
          />
        </Routes>
      </main>
    </div>
  )
}
