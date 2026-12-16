import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LogOut, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import AdminShell from '../components/AdminShell'
import WelcomeBanner from '../components/WelcomeBanner'
import { formatDateTime } from '../utils/format'
import heroImage from '../assets/hero-campus.jpg'

export default function SettingsPage({ onNavigate }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [sidebarOpen, setSidebarOpen] = useState(false)

  return (
    <AdminShell
      view="settings"
      onNavigate={onNavigate}
      plain
      hero={
        <WelcomeBanner
          name={user?.name || 'Mesned'}
          imageUrl={heroImage}
          subtitle="Consultez les informations de votre compte administrateur et gérez votre session."
          showSearch={false}
        />
      }
      sidebarOpen={sidebarOpen}
      onOpenSidebar={() => setSidebarOpen(true)}
      onCloseSidebar={() => setSidebarOpen(false)}
    >
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <div className="rounded-xl bg-white p-6 ring-1 ring-slate-200 lg:col-span-2 lg:p-7">
          <h2 className="text-sm font-semibold text-slate-900">
            Informations du compte
          </h2>

          <dl className="mt-4 divide-y divide-slate-100 text-xs">
            <div className="flex items-center justify-between py-3">
              <dt className="text-slate-500">Email</dt>
              <dd className="truncate font-medium text-slate-700">
                {user.email}
              </dd>
            </div>
            <div className="flex items-center justify-between py-3">
              <dt className="text-slate-500">Rôle</dt>
              <dd>
                <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-medium text-indigo-700">
                  <ShieldCheck className="h-3 w-3" /> Administrateur
                </span>
              </dd>
            </div>
            <div className="flex items-center justify-between py-3">
              <dt className="text-slate-500">Compte créé le</dt>
              <dd className="font-medium text-slate-700">
                {user.created_at ? formatDateTime(user.created_at) : '—'}
              </dd>
            </div>
            <div className="flex items-center justify-between py-3">
              <dt className="text-slate-500">Identifiant</dt>
              <dd className="font-mono text-slate-700">#{user.id}</dd>
            </div>
          </dl>

          <button
            type="button"
            onClick={() => {
              logout()
              navigate('/login', { replace: true })
            }}
            className="mt-6 flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-red-200 bg-white text-xs font-semibold text-red-600 transition hover:bg-red-50"
          >
            <LogOut className="h-3.5 w-3.5" /> Se déconnecter
          </button>
        </div>

        <div className="rounded-xl bg-white p-5 ring-1 ring-slate-200">
          <h2 className="text-xs font-semibold text-slate-900">À propos</h2>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
            RAG Université interroge les mémoires et articles indexés par
            l&apos;université. Les administrateurs gèrent les comptes utilisateurs et le
            corpus de documents PDF, tandis que tous les utilisateurs disposent de
            l&apos;assistant documentaire avec citations.
          </p>
          <ul className="mt-4 space-y-2 text-[11px] text-slate-600">
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-indigo-500" />
              Les mots de passe sont chiffrés par PostgreSQL (pgcrypto).
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-indigo-500" />
              Les PDF sont stockés dans le dossier <code>pdf/</code> et indexés
              automatiquement.
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-indigo-500" />
              L&apos;assistant répond uniquement à partir des passages retrouvés.
            </li>
          </ul>
        </div>
      </div>
    </AdminShell>
  )
}
