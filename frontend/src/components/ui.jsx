import { useEffect } from 'react'
import {
  LogOut,
  TriangleAlert,
  X,
} from 'lucide-react'
import { initials } from '../utils/format'

/* ------------------------------- Branding --------------------------------- */

export function Logo({ large = false, light = false }) {
  return (
    <div
      className={`logo-rise flex items-center gap-2 ${
        light ? 'text-white' : 'text-indigo-950'
      }`}
    >
      <img
        src="/ensam-mark.png"
        alt="ENSAM"
        className={`${large ? 'h-9' : 'h-7'} w-auto shrink-0 object-contain`}
      />
      <span className="leading-tight">
        <span
          className={`block font-bold tracking-tight ${
            large ? 'text-lg' : 'text-sm'
          }`}
        >
          RAG Université
        </span>
        <span
          className={`block text-[10px] font-medium ${
            light ? 'text-indigo-200' : 'text-slate-500'
          }`}
        >
          Assistant documentaire
        </span>
      </span>
    </div>
  )
}

export function Avatar({ name, className = '' }) {
  const label = initials(name) || '?'
  return (
    <span
      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-[10px] font-semibold text-indigo-700 ${className}`}
      title={name}
    >
      {label}
    </span>
  )
}

/* -------------------------------- Buttons --------------------------------- */

export function IconButton({
  icon: Icon,
  label,
  danger = false,
  className = '',
  ...props
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 transition ${
        danger
          ? 'text-red-500 hover:border-red-200 hover:bg-red-50'
          : 'text-slate-600 hover:border-slate-300 hover:bg-slate-100'
      } disabled:opacity-40 ${className}`}
      {...props}
    >
      <Icon className="h-3.5 w-3.5" />
    </button>
  )
}

export function PrimaryButton({ className = '', children, ...props }) {
  return (
    <button
      type="button"
      className={`flex h-8 items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white shadow-sm shadow-indigo-600/20 transition hover:bg-indigo-700 disabled:opacity-50 ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

export function GhostButton({ className = '', children, ...props }) {
  return (
    <button
      type="button"
      className={`flex h-8 items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

export function NavItem({ icon: Icon, label, active, onClick, trailing }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
        active
          ? 'bg-indigo-50 text-indigo-700'
          : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
      }`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" />
      <span className="min-w-0 flex-1 truncate text-left">{label}</span>
      {trailing}
    </button>
  )
}

/* -------------------------------- Sidebar --------------------------------- */

export function Sidebar({ user, onLogout, open, onClose, children }) {
  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/40 backdrop-blur-[1px] lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:static lg:w-52 lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-4 py-4">
          <Logo />
          <button
            type="button"
            className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 lg:hidden"
            onClick={onClose}
            aria-label="Fermer le menu"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-3">{children}</div>

        <div className="border-t border-slate-100 p-3">
          <div className="mb-2 flex items-center gap-2 px-1">
            <Avatar name={user.name} />
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold text-slate-900">
                {user.name}
              </p>
              <p className="text-[10px] text-slate-500">
                {user.role === 'admin' ? 'Administrateur' : 'Utilisateur'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs text-indigo-700 transition hover:bg-indigo-50"
          >
            <LogOut className="h-3.5 w-3.5" /> Se déconnecter
          </button>
        </div>
      </aside>
    </>
  )
}

/* -------------------------------- Feedback -------------------------------- */

export function Spinner({ className = 'h-4 w-4' }) {
  return (
    <span
      className={`inline-block animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
      role="status"
      aria-label="Chargement"
    />
  )
}

export function Banner({ message, onClose, className = '' }) {
  if (!message) return null
  return (
    <div
      className={`flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11px] text-red-700 ${className}`}
      role="alert"
    >
      <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span className="min-w-0 flex-1">{message}</span>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Fermer le message d'erreur"
          className="rounded p-0.5 text-red-500 hover:bg-red-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  )
}

/* --------------------------------- Modal ---------------------------------- */

export function Modal({
  title,
  subtitle,
  onClose,
  children,
  footer,
  width = 'max-w-md',
}) {
  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div
      className="overlay-in fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/45 p-4 backdrop-blur-sm sm:items-center"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        className={`animate-in w-full ${width} overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
            {subtitle && (
              <p className="mt-0.5 text-[11px] text-slate-500">{subtitle}</p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer"
            className="rounded-md p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="px-5 py-4">{children}</div>

        {footer && (
          <div className="flex items-center justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}

/* --------------------------------- Fields --------------------------------- */

export const inputClass =
  'h-9 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 text-xs text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:ring-2 focus:ring-indigo-500/20'

export const selectClass = `${inputClass} cursor-pointer appearance-none pr-8`

export function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-medium text-slate-600">
        {label}
      </span>
      {children}
      {hint && <span className="mt-1 block text-[10px] text-slate-400">{hint}</span>}
    </label>
  )
}

export function IconField({ icon: Icon, trailing, className = '', ...props }) {
  return (
    <span
      className={`flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 transition focus-within:border-indigo-500 focus-within:bg-white focus-within:ring-2 focus-within:ring-indigo-500/20 ${className}`}
    >
      {Icon && <Icon className="h-3.5 w-3.5 shrink-0 text-slate-400" />}
      <input
        className="min-w-0 flex-1 bg-transparent text-xs text-slate-800 outline-none placeholder:text-slate-400"
        {...props}
      />
      {trailing}
    </span>
  )
}
