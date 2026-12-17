import { Suspense } from 'react'
import { NavLink, Outlet } from 'react-router'
import { api } from '../api'
import { usePolling } from '../lib/hooks'
import { useTheme } from '../lib/theme'
import { BrandMark } from './Guilloche'
import { Icon, type IconName } from './Icon'
import { LoadingBlock } from './States'
import './AppShell.css'

const ERP_URL: string =
  import.meta.env.VITE_ERP_URL ?? `${window.location.protocol}//${window.location.hostname}:8100/`

interface NavItem {
  to: string
  label: string
  icon: IconName
  end?: boolean
}

const NAV: NavItem[] = [
  { to: '/', label: 'Overview', icon: 'overview', end: true },
  { to: '/queue', label: 'Review queue', icon: 'inbox' },
  { to: '/robots', label: 'Robots', icon: 'bot' },
]

export function AppShell() {
  const [theme, toggleTheme] = useTheme()
  const { data: pool } = usePolling('shell-robots', (signal) => api.robots(signal), 5000)
  const { data: queue } = usePolling(
    'shell-queue',
    (signal) => api.listApplications({ status: 'in_review' }, signal),
    8000,
  )

  const awaiting = queue?.counts.in_review ?? 0
  const online = pool?.workers.filter((worker) => worker.online) ?? []
  const busy = online.filter((worker) => worker.busy).length

  const badge = (item: NavItem) => {
    if (item.to === '/queue' && awaiting > 0) {
      return (
        <span className="nav-badge" aria-label={`${awaiting} awaiting decision`}>
          {awaiting}
        </span>
      )
    }
    if (item.to === '/robots' && pool) {
      return (
        <span
          className={busy > 0 ? 'nav-live is-busy' : online.length > 0 ? 'nav-live' : 'nav-live is-off'}
          title={`${online.length} online, ${busy} working`}
        >
          <span className={busy > 0 ? 'dot is-live' : 'dot'} aria-hidden="true" />
          <span className="visually-hidden">
            {online.length} online, {busy} working
          </span>
        </span>
      )
    }
    return null
  }

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <NavLink to="/" className="brand" aria-label="Registry Desk overview">
          <span className="brand-mark">
            <BrandMark size={30} />
          </span>
          <span className="brand-text">
            <span className="brand-name">Registry Desk</span>
            <span className="brand-sub">Companies registry</span>
          </span>
        </NavLink>

        <nav className="nav" aria-label="Workspace">
          <span className="nav-heading">Workspace</span>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? 'nav-link is-active' : 'nav-link')}
            >
              <Icon name={item.icon} size={17} />
              <span className="nav-label">{item.label}</span>
              {badge(item)}
            </NavLink>
          ))}
          <span className="nav-heading">Channels</span>
          <NavLink to="/portal" className="nav-link">
            <Icon name="globe" size={17} />
            <span className="nav-label">Customer portal</span>
          </NavLink>
          <a className="nav-link" href={ERP_URL} target="_blank" rel="noreferrer">
            <Icon name="monitor" size={17} />
            <span className="nav-label">Legacy ERP</span>
            <Icon name="external" size={13} className="nav-external" />
          </a>
        </nav>

        <div className="sidebar-foot">
          <div className="pool-status" aria-live="polite">
            <span className={online.length > 0 ? 'pool-dot is-on' : 'pool-dot'} aria-hidden="true" />
            <span>
              {pool ? (
                <>
                  <strong>{online.length}</strong> {online.length === 1 ? 'robot' : 'robots'} online
                  {busy > 0 && <span className="muted">, {busy} working</span>}
                </>
              ) : (
                <span className="muted">Checking robots</span>
              )}
            </span>
          </div>
          <div className="user-row">
            <span className="avatar" aria-hidden="true">
              RD
            </span>
            <span className="user-text">
              <span className="user-name">registrar.demo</span>
              <span className="user-role">Registrar</span>
            </span>
            <button
              type="button"
              className="icon-btn theme-toggle"
              onClick={toggleTheme}
              aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
            >
              <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={16} />
            </button>
          </div>
        </div>
      </aside>
      <main id="main" className="shell-main">
        <Suspense fallback={<LoadingBlock />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
