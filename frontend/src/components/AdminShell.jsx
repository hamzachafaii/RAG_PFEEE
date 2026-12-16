import { useNavigate } from 'react-router-dom'
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  LayoutDashboard,
  Menu,
  MessageSquare,
  Search,
  Settings,
  Users,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { Avatar, Banner, NavItem, Sidebar, Spinner } from './ui'

const NAV_ITEMS = [
  { key: 'dashboard', label: 'Tableau de bord', icon: LayoutDashboard },
  { key: 'users', label: 'Utilisateurs', icon: Users },
  { key: 'documents', label: 'Documents', icon: FileText },
  { key: 'settings', label: 'Paramètres', icon: Settings },
]

const TABS = [
  { key: 'users', label: 'Utilisateurs', icon: Users },
  { key: 'documents', label: 'Documents', icon: FileText },
]

/**
 * Common frame for every admin screen: sidebar, header/tabs, toolbar and the
 * white content panel with its pagination footer.
 *
 * When a `hero` (the welcome banner) is provided, it replaces the top header
 * and bleeds to the edges; the page content overlaps its bottom.
 */
export default function AdminShell({
  view,
  onNavigate,
  title,
  subtitle,
  HeaderIcon = LayoutDashboard,
  searchPlaceholder,
  query,
  onQueryChange,
  action,
  summary,
  loading = false,
  error,
  onCloseError,
  hero,
  plain = false,
  sidebarOpen,
  onOpenSidebar,
  onCloseSidebar,
  children,
}) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  function go(next) {
    onCloseSidebar()
    onNavigate(next)
  }

  const pageContent = (
    <>
      {error && (
        <Banner message={error} onClose={onCloseError} className="mb-3" />
      )}

      {hero && action && (
        <div className="mb-3 flex items-center justify-end">{action}</div>
      )}

      {!hero && searchPlaceholder && (
        <div className="flex items-center justify-between gap-3">
          <label className="flex h-8 w-full max-w-xs items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/20">
            <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            <input
              value={query}
              onChange={(event) => onQueryChange(event.target.value)}
              placeholder={searchPlaceholder}
              aria-label="Rechercher"
              className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-slate-400"
            />
          </label>
          {action}
        </div>
      )}

      {plain ? (
        <div className={hero ? '' : 'mt-4'}>{children}</div>
      ) : (
        <div
          className={`${
            hero ? '' : 'mt-4'
          } overflow-hidden rounded-xl bg-white ring-1 ring-slate-200`}
        >
          {loading ? (
            <div className="flex items-center justify-center gap-2 px-4 py-14 text-[11px] text-slate-500">
              <Spinner className="h-4 w-4 text-indigo-600" /> Chargement…
            </div>
          ) : (
            children
          )}

          {summary !== undefined && (
            <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5 text-[11px] text-slate-500">
              <span>{summary}</span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="Page précédente"
                  className="flex h-6 w-6 items-center justify-center rounded-md text-slate-300"
                  disabled
                >
                  <ChevronLeft className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  className="flex h-6 w-6 items-center justify-center rounded-md bg-indigo-600 text-[11px] font-semibold text-white"
                >
                  1
                </button>
                <button
                  type="button"
                  aria-label="Page suivante"
                  className="flex h-6 w-6 items-center justify-center rounded-md text-slate-300"
                  disabled
                >
                  <ChevronRight className="h-3 w-3" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </>
  )

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-xs text-slate-800">
      <Sidebar user={user} onLogout={logout} open={sidebarOpen} onClose={onCloseSidebar}>
        <div className="space-y-0.5 pt-1">
          {NAV_ITEMS.map(({ key, label, icon }) => (
            <NavItem
              key={key}
              icon={icon}
              label={label}
              active={key === view}
              onClick={() => go(key)}
            />
          ))}
        </div>
        <div className="mt-2 border-t border-slate-100 pt-2">
          <NavItem
            icon={MessageSquare}
            label="Retour au chat"
            onClick={() => navigate('/chat')}
          />
        </div>
      </Sidebar>

      <main className="flex min-w-0 flex-1 flex-col">
        {hero ? (
          <div className="flex-1 overflow-y-auto">
            <div className="relative">
              {hero}
              <button
                type="button"
                onClick={onOpenSidebar}
                aria-label="Ouvrir le menu"
                className="absolute left-3 top-3 z-30 rounded-md bg-white/90 p-1.5 text-slate-600 shadow-sm lg:hidden"
              >
                <Menu className="h-4 w-4" />
              </button>
            </div>

            <div className="relative z-10 mx-auto -mt-12 w-full max-w-6xl px-4 pb-8 sm:px-6">
              {pageContent}
            </div>
          </div>
        ) : (
          <>
            <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
              <div className="flex min-w-0 items-center gap-2.5">
                <button
                  type="button"
                  onClick={onOpenSidebar}
                  aria-label="Ouvrir le menu"
                  className="rounded-md p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800 lg:hidden"
                >
                  <Menu className="h-4 w-4" />
                </button>
                <HeaderIcon className="h-4 w-4 shrink-0 text-slate-700" />
                <div className="min-w-0">
                  <h1 className="truncate text-sm font-semibold text-slate-900">
                    {title}
                  </h1>
                  <p className="truncate text-[10px] text-slate-500">{subtitle}</p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => go('settings')}
                className="flex shrink-0 items-center gap-2 rounded-lg px-1 py-0.5 transition hover:bg-slate-50"
              >
                <Avatar name={user.name} />
                <span className="hidden text-right sm:block">
                  <span className="block text-xs font-semibold text-slate-900">
                    {user.name}
                  </span>
                  <span className="block text-[10px] text-slate-500">
                    Administrateur
                  </span>
                </span>
                <ChevronDown className="h-3.5 w-3.5 text-slate-500" />
              </button>
            </header>

            <nav className="flex gap-5 border-b border-slate-200 bg-white px-4 sm:px-6">
              {TABS.map(({ key, label, icon: Icon }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => go(key)}
                  className={`-mb-px flex items-center gap-1.5 border-b-2 pb-2.5 pt-3 text-xs font-medium transition ${
                    view === key
                      ? 'border-indigo-600 text-indigo-600'
                      : 'border-transparent text-slate-500 hover:text-slate-800'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" /> {label}
                </button>
              ))}
            </nav>

            <div className="flex-1 overflow-y-auto p-4 sm:p-6">
              <div className="mx-auto max-w-6xl">{pageContent}</div>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
