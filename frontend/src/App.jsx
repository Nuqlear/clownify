// Router shell. The clownify chrome (sidebar + topbar) wraps every route.
// There is no dedicated /login page — the Topbar's "sign in" button kicks
// off the Steam OpenID flow directly, and the backend redirects auth errors
// back to `/?error=...` where AuthErrorBanner surfaces them.

import { Routes, Route, Outlet } from "react-router-dom";

import { Sidebar } from "./components/Sidebar.jsx";
import { Topbar } from "./components/Topbar.jsx";
import { AuthErrorBanner } from "./components/AuthErrorBanner.jsx";
import { ProtectedRoute } from "./components/ProtectedRoute.jsx";

import { Onboarding } from "./pages/Onboarding.jsx";
import { Me } from "./pages/Me.jsx";
import { Feed } from "./pages/Feed.jsx";
import { Players } from "./pages/Players.jsx";
import { PlayerProfile } from "./pages/PlayerProfile.jsx";
import { Records } from "./pages/Records.jsx";
import { Synergy } from "./pages/Synergy.jsx";
import { Skins } from "./pages/Skins.jsx";
import { CaseDetail } from "./pages/CaseDetail.jsx";
import { Admin } from "./pages/Admin.jsx";
import { Seasons as InhouseSeasons } from "./pages/AdminInhouse/Seasons.jsx";
import { CreateLobby as InhouseCreateLobby } from "./pages/AdminInhouse/CreateLobby.jsx";
import { LobbyDetail as InhouseLobbyDetail } from "./pages/Inhouse/LobbyDetail.jsx";
import { MatchDetail } from "./pages/MatchDetail/index.jsx";
import { NotFound } from "./pages/NotFound.jsx";

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<Feed />} />
        <Route path="/match/:matchId/*" element={<MatchDetail />} />
        <Route path="/players" element={<Players />} />
        <Route path="/players/:steamId" element={<PlayerProfile />} />
        <Route path="/records" element={<Records />} />
        <Route path="/synergy" element={<Synergy />} />
        <Route path="/skins" element={<ProtectedRoute><Skins /></ProtectedRoute>} />
        <Route path="/skins/cases/:key" element={<ProtectedRoute><CaseDetail /></ProtectedRoute>} />
        <Route path="/onboarding" element={<ProtectedRoute><Onboarding /></ProtectedRoute>} />
        <Route path="/me" element={<ProtectedRoute><Me /></ProtectedRoute>} />
        <Route path="/admin" element={<ProtectedRoute requireAdmin><Admin /></ProtectedRoute>} />
        <Route
          path="/admin/inhouse/seasons"
          element={<ProtectedRoute requireAdmin><InhouseSeasons /></ProtectedRoute>}
        />
        <Route
          path="/admin/inhouse/lobbies/new"
          element={<ProtectedRoute requireAdmin><InhouseCreateLobby /></ProtectedRoute>}
        />
        {/* `/inhouse/lobbies/:id` is intentionally NOT under /admin/ — the ten
            selected players (non-admin) need access to read the connect
            string. The API gates the connect string to admin || selected. */}
        <Route path="/inhouse/lobbies/:id" element={<InhouseLobbyDetail />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function AppShell() {
  return (
    <div className="app">
      <Sidebar />
      <div className="app-body">
        <Topbar />
        <AuthErrorBanner />
        <main className="main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
