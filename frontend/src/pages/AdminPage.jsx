import { useState } from 'react'
import DashboardPage from './DashboardPages'
import DocumentsPage from './DocumentsPage'
import SettingsPage from './SettingsPage'
import UsersPage from './UsersPage'

const VIEWS = new Set(['dashboard', 'users', 'documents', 'settings'])

export default function AdminPage() {
  const [view, setView] = useState('dashboard')

  function onNavigate(next) {
    if (VIEWS.has(next)) setView(next)
  }

  if (view === 'users') return <UsersPage onNavigate={onNavigate} />
  if (view === 'documents') return <DocumentsPage onNavigate={onNavigate} />
  if (view === 'settings') return <SettingsPage onNavigate={onNavigate} />
  return <DashboardPage onNavigate={onNavigate} />
}
