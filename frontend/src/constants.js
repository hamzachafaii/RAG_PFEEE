export const FILIERES = [
  'IATD',
  'GED',
  'CIVIL',
  'GEE',
  'GIP',
  'GI-ILSI',
  'GME',
  'GMP',
  'GMS',
  'GM-CISM',
  'UNKNOWN',
]

export const DOCUMENT_STATUSES = ['waiting', 'running', 'indexed', 'error']

export const STATUS_LABELS = {
  waiting: 'En attente',
  running: 'En cours',
  indexed: 'Indexé',
  error: 'Erreur',
}

export const STATUS_STYLES = {
  waiting: 'bg-amber-100 text-amber-700',
  running: 'bg-blue-100 text-blue-700',
  indexed: 'bg-emerald-100 text-emerald-700',
  error: 'bg-red-100 text-red-700',
}

export const ROLE_LABELS = {
  admin: 'Administrateur',
  user: 'Utilisateur',
}

export const ROLE_STYLES = {
  admin: 'bg-indigo-100 text-indigo-700',
  user: 'bg-indigo-50 text-indigo-600',
}
