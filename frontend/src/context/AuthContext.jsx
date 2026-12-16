import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { login as apiLogin } from '../api/client'

const AuthContext = createContext(null)
const STORAGE_KEY = 'rag_session_v2'

export function AuthProvider({ children }) {
  const [session, setSession] = useState(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY)
      return raw ? JSON.parse(raw) : null
    } catch {
      return null
    }
  })

  useEffect(() => {
    try {
      if (session) localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      // localStorage unavailable (private mode) - session stays in memory.
    }
  }, [session])

  async function login(email, password) {
    const result = await apiLogin(email, password)
    // Persist before the caller navigates, so an immediate reload keeps the session.
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(result))
    } catch {
      // localStorage unavailable - the in-memory session still works.
    }
    setSession(result)
    return result
  }

  function logout() {
    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch {
      // Ignore storage failures on logout.
    }
    setSession(null)
  }

  const value = useMemo(
    () => ({
      user: session?.user ?? null,
      token: session?.access_token ?? null,
      login,
      logout,
    }),
    [session],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
