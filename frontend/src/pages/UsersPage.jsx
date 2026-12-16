import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Pencil, Trash2, UserPlus, Users } from 'lucide-react'
import {
  createUser,
  deleteUser,
  listUsers,
  updateUser,
} from '../api/client'
import { useAuth } from '../context/AuthContext'
import AdminShell from '../components/AdminShell'
import WelcomeBanner from '../components/WelcomeBanner'
import {
  Avatar,
  Field,
  GhostButton,
  IconButton,
  Modal,
  PrimaryButton,
  Spinner,
  inputClass,
  selectClass,
} from '../components/ui'
import { ROLE_LABELS, ROLE_STYLES } from '../constants'
import { formatDateTime } from '../utils/format'
import heroImage from '../assets/hero-campus.jpg'

const EMPTY_USER = { name: '', email: '', password: '', role: 'user' }

export default function UsersPage({ onNavigate }) {
  const { user, token, logout } = useAuth()
  const navigate = useNavigate()

  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)

  const [modal, setModal] = useState(null)
  const [form, setForm] = useState(EMPTY_USER)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  function handleUnauthorized(err) {
    if (err?.status !== 401) return false
    logout()
    navigate('/login', { replace: true })
    return true
  }

  useEffect(() => {
    let alive = true
    setLoading(true)
    listUsers(token)
      .then((data) => {
        if (!alive) return
        setRows(data)
        setError('')
      })
      .catch((err) => {
        if (!alive || handleUnauthorized(err)) return
        setError(err.message || 'Le chargement a échoué.')
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, token])

  function openCreate() {
    setForm(EMPTY_USER)
    setFormError('')
    setModal({ mode: 'create' })
  }

  function openEdit(row) {
    setForm({ name: row.name, email: row.email, password: '', role: row.role })
    setFormError('')
    setModal({ mode: 'edit', row })
  }

  function updateForm(field, value) {
    setForm((previous) => ({ ...previous, [field]: value }))
  }

  async function handleSave(event) {
    event.preventDefault()
    if (!modal) return
    setSaving(true)
    setFormError('')
    try {
      if (modal.mode === 'create') {
        await createUser(token, form)
      } else {
        const payload = { name: form.name, email: form.email, role: form.role }
        if (form.password) payload.password = form.password
        await updateUser(token, modal.row.id, payload)
      }
      setModal(null)
      setVersion((value) => value + 1)
    } catch (err) {
      if (handleUnauthorized(err)) return
      setFormError(err.message || "L'enregistrement a échoué.")
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete(row) {
    if (!window.confirm(`Supprimer ${row.name} (${row.email}) ?`)) return
    try {
      await deleteUser(token, row.id)
      setVersion((value) => value + 1)
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || 'La suppression a échoué.')
      }
    }
  }

  const needle = query.trim().toLowerCase()
  const filteredRows = needle
    ? rows.filter(row =>
        [row.name, row.email]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
          .includes(needle),
      )
    : rows

  const summary = filteredRows.length
    ? `Affichage de 1 à ${filteredRows.length} sur ${filteredRows.length} utilisateur${
        filteredRows.length > 1 ? 's' : ''
      }`
    : 'Aucun utilisateur'

  return (
    <>
      <AdminShell
        view="users"
        onNavigate={onNavigate}
        title="Utilisateurs"
        subtitle="Comptes étudiants et administrateurs"
        HeaderIcon={Users}
        hero={
          <WelcomeBanner
            name={user?.name || 'Mesned'}
            imageUrl={heroImage}
            subtitle="Gérez les comptes, les rôles et les accès des étudiants et des administrateurs."
            searchValue={query}
            onSearchChange={setQuery}
            searchPlaceholder="Rechercher un nom ou un email…"
          />
        }
        action={
          <PrimaryButton onClick={openCreate}>
            <UserPlus className="h-3.5 w-3.5" /> Ajouter un utilisateur
          </PrimaryButton>
        }
        summary={summary}
        loading={loading}
        error={error}
        onCloseError={() => setError('')}
        sidebarOpen={sidebarOpen}
        onOpenSidebar={() => setSidebarOpen(true)}
        onCloseSidebar={() => setSidebarOpen(false)}
      >
        {!loading && filteredRows.length === 0 ? (
          <div className="px-4 py-14 text-center text-xs text-slate-500">
            {query
              ? 'Aucun résultat pour cette recherche.'
              : 'Aucun utilisateur pour le moment.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <style>{`
                @keyframes doc-row-in {
                  from { opacity: 0; transform: translateY(-4px); }
                  to { opacity: 1; transform: translateY(0); }
                }
                .doc-row-enter { animation: doc-row-in 0.25s ease-out; }
              `}</style>
              <thead className="bg-slate-50 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Utilisateur</th>
                  <th className="px-4 py-2.5 font-semibold">Rôle</th>
                  <th className="px-4 py-2.5 font-semibold">Créé le</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredRows.map((row) => (
                  <tr key={row.id} className="doc-row-enter transition hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        <Avatar name={row.name} className="h-8 w-8 text-[11px]" />
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-slate-900">
                            {row.name}
                            {row.id === user.id && (
                              <span className="ml-1.5 rounded bg-slate-100 px-1 py-0.5 text-[9px] font-medium text-slate-500">
                                vous
                              </span>
                            )}
                          </p>
                          <p className="truncate text-[11px] text-slate-500">{row.email}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          ROLE_STYLES[row.role] ?? ROLE_STYLES.user
                        }`}
                      >
                        {ROLE_LABELS[row.role] ?? row.role}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-600">
                      {formatDateTime(row.created_at)}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex justify-end gap-1.5">
                        <IconButton
                          icon={Pencil}
                          label={`Modifier ${row.name}`}
                          onClick={() => openEdit(row)}
                        />
                        <IconButton
                          icon={Trash2}
                          label={
                            row.id === user.id
                              ? 'Vous ne pouvez pas supprimer votre propre compte'
                              : `Supprimer ${row.name}`
                          }
                          danger
                          disabled={row.id === user.id}
                          onClick={() => handleDelete(row)}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AdminShell>

      {modal && (
        <Modal
          title={
            modal.mode === 'create'
              ? 'Ajouter un utilisateur'
              : `Modifier ${modal.row.name}`
          }
          subtitle={
            modal.mode === 'create'
              ? 'Le mot de passe est chiffré par le serveur.'
              : 'Laissez le mot de passe vide pour le conserver.'
          }
          onClose={() => setModal(null)}
          footer={
            <>
              <GhostButton onClick={() => setModal(null)}>Annuler</GhostButton>
              <button
                type="submit"
                form="user-form"
                disabled={saving}
                className="flex h-8 items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
              >
                {saving ? <Spinner className="h-3.5 w-3.5" /> : null}
                Enregistrer
              </button>
            </>
          }
        >
          <form id="user-form" onSubmit={handleSave} className="space-y-3">
            <Field label="Nom complet">
              <input
                autoFocus
                className={inputClass}
                value={form.name}
                onChange={(event) => updateForm('name', event.target.value)}
                placeholder="Prénom Nom"
                required
              />
            </Field>
            <Field label="Adresse email">
              <input
                type="email"
                className={inputClass}
                value={form.email}
                onChange={(event) => updateForm('email', event.target.value)}
                placeholder="prenom.nom@ensam.edu.ma"
                required
              />
            </Field>
            <Field label="Mot de passe">
              <input
                type="password"
                className={inputClass}
                value={form.password}
                onChange={(event) => updateForm('password', event.target.value)}
                placeholder={
                  modal.mode === 'edit' ? 'Laisser vide pour conserver' : 'Mot de passe'
                }
                required={modal.mode === 'create'}
              />
            </Field>
            <Field label="Rôle">
              <select
                className={selectClass}
                value={form.role}
                onChange={(event) => updateForm('role', event.target.value)}
              >
                <option value="user">Utilisateur</option>
                <option value="admin">Administrateur</option>
              </select>
            </Field>

            {formError && (
              <p className="rounded-lg bg-red-50 px-2.5 py-2 text-[11px] text-red-600">
                {formError}
              </p>
            )}
          </form>
        </Modal>
      )}
    </>
  )
}
