import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

/**
 * Sends anonymous visitors to /login (remembering where they were going) and
 * keeps non-admins out of the admin routes.
 */
export default function ProtectedRoute({ children, adminOnly = false }) {
  const { user } = useAuth()
  const location = useLocation()

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (adminOnly && user.role !== 'admin') {
    return <Navigate to="/chat" replace />
  }
  return children
}
