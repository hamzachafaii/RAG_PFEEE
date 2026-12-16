import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import {
  Eye,
  EyeOff,
  Lock,
  Mail,
  Search,
  Shield,
  ShieldCheck,
  UserRound,
  Zap,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { Banner, IconField, Logo, Spinner } from '../components/ui'

const DEMO_ACCOUNTS = [
  {
    label: 'Administrateur',
    email: 'admin@ensam.edu.ma',
    password: 'admin123',
    icon: Shield,
  },
  {
    label: 'Utilisateur',
    email: 'user@ensam.edu.ma',
    password: 'user123',
    icon: UserRound,
  },
]

const FEATURES = [
  { icon: Search, title: 'Recherche intelligente', text: 'dans vos mémoires et documents' },
  { icon: ShieldCheck, title: 'Réponses fiables', text: 'avec citations et pages' },
  { icon: Zap, title: 'Gain de temps', text: 'dans vos recherches universitaires' },
]

export default function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  if (user) return <Navigate to="/chat" replace />

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(email, password)
      const from = location.state?.from
      navigate(from && from !== '/login' ? from : '/chat', { replace: true })
    } catch (err) {
      setError(err.message || 'Connexion impossible. Réessayez.')
    } finally {
      setLoading(false)
    }
  }

  function fillDemoAccount(account) {
    setEmail(account.email)
    setPassword(account.password)
    setError('')
  }

  return (
    <div className="relative min-h-screen overflow-hidden bg-slate-950">
      {/* Campus photo used as the full-page background. */}
      <img
        src="/campus.png"
        alt=""
        className="absolute inset-0 h-full w-full object-cover object-center"
      />
      <div className="absolute inset-0 bg-gradient-to-r from-slate-950/95 via-indigo-950/80 to-indigo-900/35" />
      <div className="absolute inset-0 bg-gradient-to-t from-slate-950/70 via-transparent to-slate-950/30" />

      <div className="relative z-10 mx-auto flex min-h-screen w-full max-w-7xl flex-col lg:flex-row">
        {/* Brand panel over the photo. */}
        <section className="flex flex-1 flex-col justify-center px-6 pt-10 pb-4 lg:px-12 lg:py-12">
          <div className="max-w-md">
            <Logo large light />

            <h1 className="mt-9 text-3xl font-bold leading-tight tracking-tight text-white sm:text-4xl">
              Votre assistant IA
              <br />
              pour la recherche
              <span className="text-indigo-300"> universitaire</span>
            </h1>
            <p className="mt-4 max-w-sm text-[13px] leading-relaxed text-indigo-100/80">
              Interrogez les mémoires et articles de l&apos;université, retrouvez les
              passages pertinents et obtenez des réponses sourcées.
            </p>

            <ul className="mt-8 space-y-4">
              {FEATURES.map(({ icon: Icon, title, text }) => (
                <li key={title} className="flex items-center gap-3">
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/10 text-indigo-200 ring-1 ring-white/15 backdrop-blur-sm">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span>
                    <span className="block text-xs font-semibold text-white">
                      {title}
                    </span>
                    <span className="block text-[11px] text-indigo-200/80">{text}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <p className="mt-10 hidden text-[10px] font-medium uppercase tracking-[0.18em] text-indigo-200/50 lg:block">
            Recherche · Innovation · Excellence
          </p>
        </section>

        {/* Login card. */}
        <section className="flex w-full items-center justify-center px-5 pb-10 pt-4 sm:px-8 lg:w-[460px] lg:py-12">
          <div className="w-full max-w-sm rounded-2xl bg-white/95 p-6 shadow-2xl shadow-indigo-950/40 ring-1 ring-white/50 backdrop-blur-md">
            <div className="mb-5 flex justify-center lg:hidden">
              <Logo />
            </div>

            <div className="text-center">
              <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-600">
                <Lock className="h-3 w-3" /> Espace sécurisé
              </span>
              <h2 className="mt-2 text-lg font-bold text-slate-900">Connexion</h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Accédez à votre espace RAG Université.
              </p>
            </div>

            {error && <Banner message={error} className="mt-4" onClose={() => setError('')} />}

            <form onSubmit={handleSubmit} className="mt-4 space-y-2.5">
              <IconField
                icon={Mail}
                type="email"
                autoComplete="email"
                placeholder="Adresse email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
              <IconField
                icon={Lock}
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="Mot de passe"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                trailing={
                  <button
                    type="button"
                    onClick={() => setShowPassword((value) => !value)}
                    aria-label={
                      showPassword ? 'Masquer le mot de passe' : 'Afficher le mot de passe'
                    }
                    className="text-slate-400 transition hover:text-slate-600"
                  >
                    {showPassword ? (
                      <Eye className="h-3.5 w-3.5" />
                    ) : (
                      <EyeOff className="h-3.5 w-3.5" />
                    )}
                  </button>
                }
              />
              <button
                type="submit"
                disabled={loading}
                className="flex h-9 w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 text-xs font-semibold text-white shadow-sm shadow-indigo-600/30 transition hover:bg-indigo-700 disabled:opacity-60"
              >
                {loading ? (
                  <>
                    <Spinner className="h-3.5 w-3.5" /> Connexion…
                  </>
                ) : (
                  'Se connecter'
                )}
              </button>
            </form>

            <div className="my-5 flex items-center gap-3 text-[10px] font-medium uppercase tracking-wide text-slate-400">
              <span className="h-px flex-1 bg-slate-200" />
              ou
              <span className="h-px flex-1 bg-slate-200" />
            </div>

            <p className="text-center text-[11px] font-semibold text-slate-700">
              Comptes de démonstration
            </p>
            <div className="mt-2.5 grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map(({ icon: Icon, label, ...account }) => (
                <button
                  key={label}
                  type="button"
                  onClick={() => fillDemoAccount(account)}
                  className="flex h-9 items-center justify-center gap-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ))}
            </div>
            <p className="mt-2 text-center text-[10px] text-slate-400">
              Cliquez pour préremplir le formulaire, puis validez.
            </p>

            <p className="mt-5 text-center text-[10px] leading-relaxed text-slate-400">
              Authentification connectée à l&apos;API. Démarrez le backend avant de vous
              connecter.
            </p>
          </div>
        </section>
      </div>
    </div>
  )
}
