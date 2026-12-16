// ---------------------------------------------------------------------------
// Real backend client.
// Vite proxies /api/* to http://127.0.0.1:8000 and strips the /api prefix.
// ---------------------------------------------------------------------------

const BASE = '/api'

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function errorMessage(response, data) {
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail)) {
    return data.detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item?.msg) return item.msg
        if (item?.filename) {
          return item.detail ? `${item.filename} : ${item.detail}` : item.filename
        }
        if (item?.detail) return String(item.detail)
        return JSON.stringify(item)
      })
      .join(' · ')
  }
  return `Erreur ${response.status}`
}

async function request(path, { method = 'GET', token, body } = {}) {
  const headers = {}
  if (token) headers.Authorization = `Bearer ${token}`

  let payload
  if (body instanceof FormData) {
    payload = body
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let response
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body: payload })
  } catch {
    throw new ApiError(
      'Impossible de joindre le serveur. Vérifiez que le backend est démarré.',
      0,
    )
  }

  if (response.status === 204) return null

  const text = await response.text()
  let data = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }

  if (!response.ok) {
    throw new ApiError(errorMessage(response, data), response.status)
  }
  return data
}

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------

export function login(email, password) {
  return request('/login', { method: 'POST', body: { email, password } })
}

// ---------------------------------------------------------------------------
// Conversations
// ---------------------------------------------------------------------------

export function getHistories(token) {
  return request('/history', { token })
}

export function createHistory(token, titre = null) {
  return request('/history', { method: 'POST', token, body: { titre } })
}

export function renameHistory(token, historyId, titre) {
  return request(`/history/${historyId}`, {
    method: 'PATCH',
    token,
    body: { titre },
  })
}

export function deleteHistory(token, historyId) {
  return request(`/history/${historyId}`, { method: 'DELETE', token })
}

export function getMessages(token, historyId) {
  return request(`/history/${historyId}/messages`, { token })
}

export function updateMessage(token, messageId, message) {
  return request(`/messages/${messageId}`, {
    method: 'PATCH',
    token,
    body: { message },
  })
}

export function deleteMessage(token, messageId) {
  return request(`/messages/${messageId}`, { method: 'DELETE', token })
}

// ---------------------------------------------------------------------------
// Admin - users
// ---------------------------------------------------------------------------

export function listUsers(token, search = '') {
  const query = search.trim()
    ? `?search=${encodeURIComponent(search.trim())}`
    : ''
  return request(`/admin/users${query}`, { token })
}

export function createUser(token, payload) {
  return request('/admin/users', { method: 'POST', token, body: payload })
}

export function updateUser(token, userId, payload) {
  return request(`/admin/users/${userId}`, {
    method: 'PATCH',
    token,
    body: payload,
  })
}

export function deleteUser(token, userId) {
  return request(`/admin/users/${userId}`, { method: 'DELETE', token })
}

// ---------------------------------------------------------------------------
// Admin - documents
// ---------------------------------------------------------------------------

export function listDocuments(token, search = '') {
  const query = search.trim()
    ? `?search=${encodeURIComponent(search.trim())}`
    : ''
  return request(`/admin/documents${query}`, { token })
}
export function getDocument(token, documentId) {
  return request(`/admin/documents/${documentId}`, { token })
}

export function createDocument(token, payload) {
  return request('/admin/documents', { method: 'POST', token, body: payload })
}

export function updateDocument(token, documentId, payload) {
  return request(`/admin/documents/${documentId}`, {
    method: 'PATCH',
    token,
    body: payload,
  })
}

export function deleteDocument(token, documentId) {
  return request(`/admin/documents/${documentId}`, {
    method: 'DELETE',
    token,
  })
}

// Creates a document and stores the PDF binary on disk (/add).
// metadataMode: 'auto' lets the ingestion graph fill the metadata from the PDF;
// 'manual' keeps the submitted values authoritative (the LLM never rewrites
// them, including on reindex).
export function uploadDocument(
  token,
  {
    file,
    metadataMode = 'auto',
    name,
    filiere,
    encadrant,
    author,
    year,
    company,
    status,
  },
) {
  const form = new FormData()
  form.append('file', file)
  form.append('metadata_mode', metadataMode)
  form.append('status', status || 'waiting')

  if (metadataMode === 'manual') {
    form.append('name', name)
    form.append('filiere', filiere)
    form.append('encadrant', encadrant)
    form.append('author', author)
    form.append('year', String(year))
  } else {
    if (name) form.append('name', name)
    if (filiere) form.append('filiere', filiere)
    if (encadrant) form.append('encadrant', encadrant)
    if (author) form.append('author', author)
    if (year) form.append('year', String(year))
  }
  if (company) form.append('company', company)
  return request('/add', { method: 'POST', token, body: form })
}

// Bulk upload (/add/bulk): multiple files always use automatic metadata.
export function uploadDocumentsBulk(token, files) {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  return request('/add/bulk', { method: 'POST', token, body: form })
}

// Replaces (or attaches) the PDF of an existing document.
export function replaceDocumentFile(token, documentId, file) {
  const form = new FormData()
  form.append('file', file)
  return request(`/admin/documents/${documentId}/file`, {
    method: 'PUT',
    token,
    body: form,
  })
}

export async function downloadDocumentFile(token, documentId) {
  let response
  try {
    response = await fetch(`${BASE}/admin/documents/${documentId}/file`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
  } catch {
    throw new ApiError(
      'Impossible de joindre le serveur. Vérifiez que le backend est démarré.',
      0,
    )
  }

  if (!response.ok) {
    let data = null
    try {
      data = await response.json()
    } catch {
      data = null
    }
    throw new ApiError(errorMessage(response, data), response.status)
  }
  return response.blob()
}

// ---------------------------------------------------------------------------
// Ingestion pipeline
// ---------------------------------------------------------------------------

export function reindexDocument(token, documentId) {
  return request(`/documents/${documentId}/reindex`, {
    method: 'POST',
    token,
  })
}

export function getIngestionStatus(token, documentId) {
  return request(`/documents/${documentId}/status`, { token })
}

export function syncDocumentMetadata(token, documentId, payload) {
  return request(`/documents/${documentId}/metadata`, {
    method: 'PATCH',
    token,
    body: payload,
  })
}

export function deleteIngestedDocument(token, documentId) {
  return request(`/documents/${documentId}`, { method: 'DELETE', token })
}

// ---------------------------------------------------------------------------
// Chat (retrieval + answer + persistence)
// ---------------------------------------------------------------------------

export function askAssistant(token, message, history = [], topK = 3, historyId = null) {
  return request('/chat', {
    method: 'POST',
    token,
    body: {
      message,
      top_k: topK,
      history_id: historyId,
      history: history.map(({ sender, message: text }) => ({
        sender,
        message: text,
      })),
    },
  })
}

/**
 * Stream a chat answer over SSE. Calls `onEvent` for each event and resolves
 * with { done, error } when the server closes the stream.
 */
export async function askAssistantStream(
  token,
  message,
  history = [],
  topK = 8,
  historyId = null,
  { onEvent, signal } = {},
) {
  let response
  try {
    response = await fetch(`${BASE}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        message,
        top_k: topK,
        history_id: historyId,
        history: history.map(({ sender, message: text }) => ({
          sender,
          message: text,
        })),
      }),
      signal,
    })
  } catch (err) {
    if (err?.name === 'AbortError') throw err
    throw new ApiError(
      'Impossible de joindre le serveur. Vérifiez que le backend est démarré.',
      0,
    )
  }

  if (!response.ok || !response.body) {
    const text = await response.text().catch(() => '')
    let data = null
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
    throw new ApiError(errorMessage(response, data), response.status)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let doneEvent = null
  let errorEvent = null

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let boundary
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const raw = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)

        const data = raw
          .split('\n')
          .filter((line) => line.startsWith('data:'))
          .map((line) => line.slice(5).trimStart())
          .join('\n')
        if (!data) continue

        let event
        try {
          event = JSON.parse(data)
        } catch {
          continue
        }
        if (event.type === 'done') doneEvent = event
        if (event.type === 'error') errorEvent = event
        onEvent?.(event)
      }
    }
  } finally {
    reader.releaseLock?.()
  }

  return { done: doneEvent, error: errorEvent }
}
