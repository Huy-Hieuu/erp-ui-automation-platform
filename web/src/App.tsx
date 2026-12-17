import { lazy, Suspense } from 'react'
import { Link, Route, Routes } from 'react-router'
import { AppShell } from './components/AppShell'
import { EmptyState, LoadingBlock } from './components/States'

// Each screen is its own chunk: the public portal never downloads the workspace and vice versa.
const OverviewPage = lazy(() => import('./pages/overview/OverviewPage').then((m) => ({ default: m.OverviewPage })))
const QueuePage = lazy(() => import('./pages/QueuePage').then((m) => ({ default: m.QueuePage })))
const DetailPage = lazy(() => import('./pages/detail/DetailPage').then((m) => ({ default: m.DetailPage })))
const RobotsPage = lazy(() => import('./pages/robots/RobotsPage').then((m) => ({ default: m.RobotsPage })))
const PortalPage = lazy(() => import('./pages/portal/PortalPage').then((m) => ({ default: m.PortalPage })))

export function App() {
  return (
    <Suspense fallback={<LoadingBlock />}>
      <Routes>
        <Route path="/portal" element={<PortalPage />} />
        <Route element={<AppShell />}>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/queue" element={<QueuePage />} />
          <Route path="/applications/:id" element={<DetailPage />} />
          <Route path="/robots" element={<RobotsPage />} />
          <Route
            path="*"
            element={
              <div className="page">
                <EmptyState icon="help" title="Page not found">
                  <Link to="/">Back to the overview</Link>
                </EmptyState>
              </div>
            }
          />
        </Route>
      </Routes>
    </Suspense>
  )
}
