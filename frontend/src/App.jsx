import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Layout } from './components/layout/Layout'
import { PageLoader } from './components/ui/LoadingSpinner'
import { AuthProvider } from './auth/AuthProvider'
import { useAuth } from './auth/AuthContext'
import { Dashboard } from './pages/Dashboard'
import { CountryPage } from './pages/CountryPage'
import { LotDetailPage } from './pages/LotDetailPage'
import { AlertsPage } from './pages/AlertsPage'
import { LoginPage } from './pages/LoginPage'
import { ProfilePage } from './pages/ProfilePage'
import { UsersPage } from './pages/UsersPage'

// Masque une page si la permission manque (le serveur refuse de toute façon).
function RequirePermission({ permission, children }) {
  const { can } = useAuth()
  return can(permission) ? children : <Navigate to="/" replace />
}

function AppRoutes() {
  const { user, loading } = useAuth()

  if (loading) return <div className="min-h-screen bg-gray-950"><PageLoader /></div>
  if (!user) return <LoginPage />

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/pays/:countryId" element={<CountryPage />} />
        <Route path="/lots/:lotId" element={<LotDetailPage />} />
        <Route path="/alertes" element={<AlertsPage />} />
        <Route path="/profil" element={<ProfilePage />} />
        <Route
          path="/utilisateurs"
          element={<RequirePermission permission="users:manage"><UsersPage /></RequirePermission>}
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  )
}
