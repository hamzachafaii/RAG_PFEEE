import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Download,
  FilePlus,
  FileText,
  Pencil,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import {
  deleteIngestedDocument,
  downloadDocumentFile,
  getDocument,
  getIngestionStatus,
  listDocuments,
  reindexDocument,
  replaceDocumentFile,
  syncDocumentMetadata,
  updateDocument,
  uploadDocument,
  uploadDocumentsBulk,
} from '../api/client'
import { useAuth } from '../context/AuthContext'
import AdminShell from '../components/AdminShell'
import WelcomeBanner from '../components/WelcomeBanner'
import {
  Field,
  GhostButton,
  IconButton,
  Modal,
  PrimaryButton,
  Spinner,
  inputClass,
  selectClass,
} from '../components/ui'
import {
  DOCUMENT_STATUSES,
  FILIERES,
  STATUS_LABELS,
  STATUS_STYLES,
} from '../constants'
import { formatBytes } from '../utils/format'
import DocumentDetail from '../components/DocumentDetail'
import heroImage from '../assets/hero-campus.jpg'

const EMPTY_DOCUMENT = {
  name: '',
  filiere: 'GI-ILSI',
  encadrant: '',
  author: '',
  year: new Date().getFullYear(),
  company: '',
  status: 'waiting',
  metadataMode: 'auto',
  files: [],
  existingFileName: '',
}

export default function DocumentsPage({ onNavigate }) {
  const { token, user, logout } = useAuth()
  const navigate = useNavigate()

  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)

  const [modal, setModal] = useState(null)
  const [form, setForm] = useState(EMPTY_DOCUMENT)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [processing, setProcessing] = useState(() => new Set())
  const [detailOpen, setDetailOpen] = useState(false)
  const [detailRow, setDetailRow] = useState(null)

  const aliveRef = useRef(true)

  function handleUnauthorized(err) {
    if (err?.status !== 401) return false
    logout()
    navigate('/login', { replace: true })
    return true
  }

  useEffect(() => {
    aliveRef.current = true
    return () => {
      aliveRef.current = false
    }
  }, [])

  useEffect(() => {
    let alive = true
    setLoading(true)
    listDocuments(token)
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
    setForm({ ...EMPTY_DOCUMENT, files: [] })
    setFormError('')
    setModal({ type: 'documents', mode: 'create' })
  }

  function openEdit(row) {
    setForm({
      name: row.name,
      filiere: row.filiere,
      encadrant: row.encadrant,
      author: row.author ?? '',
      year: row.year ?? new Date().getFullYear(),
      company: row.company ?? '',
      status: row.status ?? 'waiting',
      metadataMode: row.metadata_mode ?? 'auto',
      files: [],
      existingFileName: row.file_name ?? '',
    })
    setFormError('')
    setModal({ type: 'documents', mode: 'edit', id: row.id })
  }

  function updateForm(field, value) {
    setForm((previous) => ({ ...previous, [field]: value }))
  }

  function handleFilesChange(fileList) {
    const files = Array.from(fileList ?? [])
    setForm((previous) => ({
      ...previous,
      files,
      // Selecting several files at once forces automatic metadata filling.
      metadataMode: files.length > 1 ? 'auto' : previous.metadataMode,
    }))
  }

  function markProcessing(documentId, active) {
    setProcessing((previous) => {
      const next = new Set(previous)
      if (active) next.add(documentId)
      else next.delete(documentId)
      return next
    })
  }

  // Refresh a single row after its ingestion finishes, instead of reloading the
  // whole list (which would unmount the table and re-render every other row,
  // including documents still "en attente").
  async function refreshRow(documentId) {
    try {
      const fresh = await getDocument(token, documentId)
      if (!aliveRef.current) return
      setRows((previous) =>
        previous.map((row) =>
          row.id === documentId ? { ...row, ...fresh } : row,
        ),
      )
    } catch (err) {
      if (!aliveRef.current) return
      handleUnauthorized(err)
    }
  }

  async function followIngestion(documentId) {
    markProcessing(documentId, true)
    for (let attempt = 0; attempt < 160; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 1500))
      if (!aliveRef.current) return

      let status
      try {
        status = await getIngestionStatus(token, documentId)
      } catch (err) {
        if (!aliveRef.current) return
        markProcessing(documentId, false)
        if (!handleUnauthorized(err)) {
          setError(err.message || "Impossible de suivre l'indexation.")
        }
        return
      }

      setRows((previous) =>
        previous.map((row) =>
          row.id === documentId
            ? {
                ...row,
                name: status.name ?? row.name,
                status: status.status,
                status_detail: status.status_detail,
              }
            : row,
        ),
      )

      if (status.status === 'indexed' || status.status === 'error') {
        markProcessing(documentId, false)
        if (status.status === 'error') {
          setError(
            `Document #${documentId} : ${
              status.status_detail?.error || 'indexation échouée.'
            }`,
          )
          return
        }
        // Update only this document's row with the final (auto-filled) metadata.
        await refreshRow(documentId)
        return
      }
    }

    markProcessing(documentId, false)
    setError(
      `L'indexation du document #${documentId} est toujours en cours. Rechargez la page pour voir son statut.`,
    )
  }

  async function startIngestion(documentId) {
    setError('')
    await reindexDocument(token, documentId)
    setRows((previous) =>
      previous.map((row) =>
        row.id === documentId ? { ...row, status: 'waiting' } : row,
      ),
    )
    followIngestion(documentId)
  }

  async function handleIngest(row) {
    if (processing.has(row.id)) return
    try {
      await startIngestion(row.id)
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || "L'indexation n'a pas pu démarrer.")
      }
    }
  }

  async function handleSave(event) {
    event.preventDefault()
    if (!modal) return
    setSaving(true)
    setFormError('')

    try {
      const files = form.files ?? []
      const metadataMode = form.metadataMode ?? 'auto'
      const metadata = {
        name: form.name,
        filiere: form.filiere,
        encadrant: form.encadrant,
        author: form.author,
        year: Number(form.year),
        company: form.company?.trim() || null,
        status: form.status,
      }

      if (modal.mode === 'create') {
        if (files.length === 0) {
          throw new Error('Le fichier PDF est obligatoire.')
        }

        // Several files at once: automatic metadata only, no manual form.
        if (files.length > 1) {
          const result = await uploadDocumentsBulk(token, files)
          const ids = result?.ids ?? []
          const rejected = result?.rejected ?? []
          setModal(null)

          // Add only the newly created rows (newest first, like the API order)
          // instead of reloading and re-rendering the whole list.
          const created = (
            await Promise.all(
              ids.map((id) => getDocument(token, id).catch(() => null)),
            )
          ).filter(Boolean)
          if (aliveRef.current && created.length) {
            setRows((previous) => {
              const existing = new Set(previous.map((row) => row.id))
              const fresh = created
                .filter((doc) => !existing.has(doc.id))
                .sort((a, b) => b.id - a.id)
              return [...fresh, ...previous]
            })
          }

          if (rejected.length) {
            setError(
              `${rejected.length} fichier(s) ignoré(s) : ` +
                rejected
                  .map((item) => `${item.filename} (${item.detail})`)
                  .join(' · '),
            )
          }

          for (const id of ids) {
            try {
              await startIngestion(id)
            } catch (err) {
              if (handleUnauthorized(err)) return
              setError(
                `Documents ajoutés, mais l'indexation de #${id} n'a pas pu démarrer : ${
                  err.message || err
                }`,
              )
            }
          }
          return
        }

        const created = await uploadDocument(token, {
          file: files[0],
          metadataMode,
          ...metadata,
        })
        setModal(null)
        setVersion((value) => value + 1)
        try {
          await startIngestion(created.id)
        } catch (err) {
          if (handleUnauthorized(err)) return
          setError(
            `Document créé, mais l'indexation n'a pas pu démarrer : ${
              err.message || err
            }`,
          )
        }
        return
      }

      await updateDocument(token, modal.id, {
        ...metadata,
        metadata_mode: metadataMode,
      })
      const current = rows.find((row) => row.id === modal.id)

      if (files.length) {
        await replaceDocumentFile(token, modal.id, files[0])
        setModal(null)
        setVersion((value) => value + 1)
        try {
          await startIngestion(modal.id)
        } catch (err) {
          if (handleUnauthorized(err)) return
          setError(
            `Document mis à jour, mais la réindexation n'a pas pu démarrer : ${
              err.message || err
            }`,
          )
        }
        return
      }

      if (current?.status === 'indexed') {
        const syncFields = {
          name: metadata.name,
          filiere: metadata.filiere,
          encadrant: metadata.encadrant,
          author: metadata.author,
          year: metadata.year,
          company: metadata.company,
        }
        try {
          await syncDocumentMetadata(token, modal.id, syncFields)
        } catch (err) {
          if (!handleUnauthorized(err)) {
            setError(
              `Métadonnées mises à jour, mais la synchronisation de l'index a échoué : ${
                err.message || err
              }`,
            )
          }
        }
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
    if (processing.has(row.id)) return
    if (!window.confirm(`Supprimer « ${row.name} » et son PDF ?`)) return
    try {
      await deleteIngestedDocument(token, row.id)
      setVersion((value) => value + 1)
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || 'La suppression a échoué.')
      }
    }
  }

  async function handleDownload(row) {
    try {
      const blob = await downloadDocumentFile(token, row.id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = row.file_name || `document-${row.id}.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      if (!handleUnauthorized(err)) {
        setError(err.message || 'Le téléchargement a échoué.')
      }
    }
  }

  function openDetail(row) {
    setDetailRow(row)
    setTimeout(() => setDetailOpen(true), 20)
  }

  function closeDetail() {
    setDetailOpen(false)
    setTimeout(() => setDetailRow(null), 300)
  }

  async function handleViewFile(row) {
    try {
      const blob = await downloadDocumentFile(token, row.id)
      window.open(URL.createObjectURL(blob), '_blank')
    } catch (err) {
      if (handleUnauthorized(err)) return
      setError(err.message || 'Impossible de télécharger le PDF.')
    }
  }

  const documentCreating = modal?.mode === 'create'
  const selectedFiles = form.files ?? []
  const bulkAdd = documentCreating && selectedFiles.length > 1
  const metadataMode = form.metadataMode ?? 'auto'
  // Edit always shows the current metadata; create shows it only in manual mode.
  const showMetadataFields =
    modal && (!documentCreating || metadataMode === 'manual')

  const needle = query.trim().toLowerCase()
  const filteredRows = needle
    ? rows.filter(row =>
        [row.name, row.author, row.encadrant, row.filiere]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
          .includes(needle),
      )
    : rows

  const tableSummary = filteredRows.length

  const summary = tableSummary
    ? `Affichage de 1 à ${tableSummary} sur ${tableSummary} document${
        tableSummary > 1 ? 's' : ''
      }`
    : 'Aucun document'

  return (
    <>
      <AdminShell
        view="documents"
        onNavigate={onNavigate}
        title="Documents"
        subtitle="Corpus des mémoires et rapports"
        HeaderIcon={FileText}
        hero={
          <WelcomeBanner
            name={user?.name || 'Mesned'}
            imageUrl={heroImage}
            subtitle="Gérez le corpus documentaire : ajoutez des PDF, suivez l'indexation et mettez à jour les métadonnées."
            searchValue={query}
            onSearchChange={setQuery}
            searchPlaceholder="Rechercher un document, un auteur…"
          />
        }
        action={
          <PrimaryButton onClick={openCreate}>
            <FilePlus className="h-3.5 w-3.5" /> Ajouter un document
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
              : 'Aucun document pour le moment.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <style>{`
              @keyframes doc-row-in {
                from { opacity: 0; transform: translateY(-4px); }
                to { opacity: 1; transform: translateY(0); }
              }
              .doc-row-enter { animation: doc-row-in 0.25s ease-out; }
            `}</style>
            <table className="w-full table-fixed text-left text-xs">
              <colgroup>
                <col className="w-[30%]" />
                <col className="w-[18%]" />
                <col className="w-[10%]" />
                <col className="w-[12%]" />
                <col className="w-[6%]" />
                <col className="w-[10%]" />
                <col className="w-[14%]" />
              </colgroup>
              <thead className="bg-slate-50 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-semibold">Document</th>
                  <th className="px-4 py-3 font-semibold">Auteur</th>
                  <th className="px-4 py-3 font-semibold">Filière</th>
                  <th className="px-4 py-3 font-semibold">Encadrant</th>
                  <th className="px-4 py-3 font-semibold">Année</th>
                  <th className="px-4 py-3 font-semibold">Statut</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredRows.map((row) => (
                  <tr key={row.id} className="doc-row-enter cursor-pointer transition hover:bg-slate-50/70" onClick={() => openDetail(row)}>
                    <td className="px-4 py-3 overflow-hidden">
                      <div className="flex items-start gap-2">
                        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-500" />
                        <div className="min-w-0">
                          <p
                            className="truncate font-medium text-slate-900"
                            title={row.name}
                          >
                            {row.name}
                          </p>
                          <p className="text-[10px] text-slate-500">
                            {row.file_name
                              ? row.file_size
                                ? `PDF · ${formatBytes(row.file_size)}`
                                : 'PDF stocké'
                              : 'Métadonnées seules'}
                          </p>
                          <span
                            className={`mt-1 inline-flex rounded px-1.5 py-0.5 text-[9px] font-medium ${
                              row.metadata_mode === 'manual'
                                ? 'bg-slate-100 text-slate-600'
                                : 'bg-indigo-50 text-indigo-600'
                            }`}
                          >
                            {row.metadata_mode === 'manual'
                              ? 'Remplissage manuel'
                              : 'Remplissage auto (IA)'}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 truncate">
                      <p className="text-slate-700 truncate">{row.author}</p>
                      {row.company && (
                        <p className="truncate text-[10px] text-slate-400">{row.company}</p>
                      )}
                    </td>
                    <td className="px-4 py-3 truncate text-slate-600">{row.filiere}</td>
                    <td className="px-4 py-3 truncate text-slate-600">{row.encadrant}</td>
                    <td className="px-4 py-3 truncate text-slate-600">{row.year}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            STATUS_STYLES[row.status] ?? STATUS_STYLES.waiting
                          }`}
                          title={row.status_detail?.error || undefined}
                        >
                          {STATUS_LABELS[row.status] ?? row.status}
                        </span>
                        {processing.has(row.id) && (
                          <Spinner className="h-3 w-3 text-indigo-500" />
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1.5">
                        {row.file_name && (
                          <IconButton
                            icon={Download}
                            label={`Télécharger ${row.name}`}
                            onClick={() => handleDownload(row)}
                          />
                        )}
                        {row.file_name && (
                          <IconButton
                            icon={RefreshCw}
                            label={
                              processing.has(row.id)
                                ? 'Indexation en cours'
                                : `Indexer ${row.name}`
                            }
                            disabled={processing.has(row.id)}
                            onClick={() => handleIngest(row)}
                          />
                        )}
                        <IconButton
                          icon={Pencil}
                          label={`Modifier ${row.name}`}
                          onClick={() => openEdit(row)}
                        />
                        <IconButton
                          icon={Trash2}
                          label={
                            processing.has(row.id)
                              ? 'Indexation en cours'
                              : `Supprimer ${row.name}`
                          }
                          danger
                          disabled={processing.has(row.id)}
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

      {detailRow && (
        <div
          className={`fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 pt-12 pb-8 transition-all duration-300 ease-out ${
            detailOpen ? 'opacity-100' : 'opacity-0'
          }`}
          onClick={closeDetail}
        >
          <div
            className={`w-full max-w-3xl transition-all duration-300 ease-out ${
              detailOpen ? 'scale-100 opacity-100' : 'scale-95 opacity-0'
            }`}
            onClick={(e) => e.stopPropagation()}
          >
            <DocumentDetail
              title={detailRow.name}
              updatedAt={
                detailRow.uploaded_at
                  ? (detailRow.uploaded_at).split('T')[0]
                  : '—'
              }
              size={
                detailRow.file_size
                  ? formatBytes(detailRow.file_size)
                  : '—'
              }
              tags={[detailRow.filiere]}
              author={detailRow.author || '—'}
              supervisor={detailRow.encadrant || '—'}
              contentPreview=""
              contentDetail=""
              onBack={closeDetail}
              onDownload={() => handleDownload(detailRow)}
              onView={() => handleViewFile(detailRow)}
            />
          </div>
        </div>
      )}

      {modal && (
        <Modal
          title={
            documentCreating ? 'Ajouter un document' : `Modifier « ${form.name} »`
          }
          subtitle={
            documentCreating
              ? "Importez un ou plusieurs PDF et choisissez comment remplir les métadonnées."
              : 'Mettez à jour les métadonnées ou remplacez le PDF.'
          }
          onClose={() => setModal(null)}
          width="max-w-2xl"
          footer={
            <>
              <GhostButton onClick={() => setModal(null)}>Annuler</GhostButton>
              <button
                type="submit"
                form="document-form"
                disabled={saving}
                className="flex h-8 items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
              >
                {saving ? <Spinner className="h-3.5 w-3.5" /> : null}
                {documentCreating
                  ? bulkAdd
                    ? `Enregistrer et indexer ${selectedFiles.length} documents`
                    : 'Enregistrer et indexer'
                  : 'Enregistrer'}
              </button>
            </>
          }
        >
          <form
            id="document-form"
            onSubmit={handleSave}
            className="max-h-[65vh] space-y-3 overflow-y-auto pr-1"
          >
            {documentCreating && (
              <>
                <Field
                  label="Fichiers PDF (un ou plusieurs)"
                  hint={
                    selectedFiles.length === 0
                      ? 'Aucun fichier sélectionné.'
                      : selectedFiles.length === 1
                        ? `Sélectionné : ${selectedFiles[0].name} (${formatBytes(
                            selectedFiles[0].size,
                          )})`
                        : `${selectedFiles.length} fichiers sélectionnés.`
                  }
                >
                  <input
                    autoFocus
                    type="file"
                    accept="application/pdf,.pdf"
                    multiple
                    required
                    onChange={(event) => handleFilesChange(event.target.files)}
                    className="block w-full cursor-pointer rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600 file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-indigo-600 file:px-2.5 file:py-1 file:text-[11px] file:font-semibold file:text-white hover:file:bg-indigo-700"
                  />
                </Field>

                <div>
                  <span className="mb-1 block text-[11px] font-medium text-slate-600">
                    Remplissage des métadonnées
                  </span>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => updateForm('metadataMode', 'auto')}
                      className={`rounded-lg border px-3 py-2 text-[11px] font-medium transition ${
                        metadataMode === 'auto'
                          ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
                          : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      Automatique (IA)
                    </button>
                    <button
                      type="button"
                      disabled={bulkAdd}
                      onClick={() => updateForm('metadataMode', 'manual')}
                      title={
                        bulkAdd
                          ? "L'ajout multiple utilise le remplissage automatique"
                          : undefined
                      }
                      className={`rounded-lg border px-3 py-2 text-[11px] font-medium transition disabled:opacity-40 ${
                        metadataMode === 'manual'
                          ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
                          : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      Manuel
                    </button>
                  </div>
                  <p className="mt-1 text-[10px] text-slate-400">
                    {bulkAdd
                      ? 'Plusieurs fichiers sélectionnés : le remplissage sera automatique pour tous.'
                      : metadataMode === 'manual'
                        ? "Les informations saisies ne seront jamais écrasées par l'IA."
                        : 'Les informations seront extraites du PDF par IA.'}
                  </p>
                </div>
              </>
            )}

            {showMetadataFields && (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <Field label="Nom du document">
                    <input
                      autoFocus={!documentCreating}
                      className={inputClass}
                      value={form.name}
                      onChange={(event) => updateForm('name', event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="Auteur">
                    <input
                      className={inputClass}
                      value={form.author}
                      onChange={(event) => updateForm('author', event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="Entreprise (optionnel)">
                    <input
                      className={inputClass}
                      value={form.company}
                      onChange={(event) => updateForm('company', event.target.value)}
                    />
                  </Field>
                  <Field label="Filière">
                    <select
                      className={selectClass}
                      value={form.filiere}
                      onChange={(event) => updateForm('filiere', event.target.value)}
                      required
                    >
                      {FILIERES.map((filiere) => (
                        <option key={filiere} value={filiere}>
                          {filiere}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Encadrant">
                    <input
                      className={inputClass}
                      value={form.encadrant}
                      onChange={(event) => updateForm('encadrant', event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="Année">
                    <input
                      type="number"
                      min="1900"
                      max="2100"
                      className={inputClass}
                      value={form.year}
                      onChange={(event) => updateForm('year', event.target.value)}
                      required
                    />
                  </Field>
                  {!documentCreating && (
                    <Field label="Statut">
                      <select
                        className={selectClass}
                        value={form.status}
                        onChange={(event) => updateForm('status', event.target.value)}
                      >
                        {DOCUMENT_STATUSES.map((status) => (
                          <option key={status} value={status}>
                            {STATUS_LABELS[status]}
                          </option>
                        ))}
                      </select>
                    </Field>
                  )}
                </div>
              </>
            )}

            {!documentCreating && (
              <Field
                label="Remplacer le fichier PDF (optionnel)"
                hint={
                  selectedFiles.length
                    ? `Sélectionné : ${selectedFiles[0].name} (${formatBytes(
                        selectedFiles[0].size,
                      )})`
                    : form.existingFileName
                      ? `Fichier actuel : ${form.existingFileName}`
                      : 'Aucun fichier sélectionné.'
                }
              >
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(event) => handleFilesChange(event.target.files)}
                  className="block w-full cursor-pointer rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600 file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-indigo-600 file:px-2.5 file:py-1 file:text-[11px] file:font-semibold file:text-white hover:file:bg-indigo-700"
                />
              </Field>
            )}

            <p className="flex items-start gap-1.5 rounded-lg bg-slate-50 px-2.5 py-2 text-[10px] leading-relaxed text-slate-500">
              <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
              <span>
                PDF · 50 Mo maximum · stocké dans le dossier <code>pdf/</code> ·
                l&apos;indexation démarre automatiquement.
              </span>
            </p>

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
