// Router shell. The clownify chrome (sidebar + topbar) wraps every authed and
// public route; `/login` renders bare (no shell) because it's the no-context
// landing for anonymous users redirected from a protected route.

import { Routes, Route, Outlet } from "react-router-dom";

import { Sidebar } from "./components/Sidebar.jsx";
import { Topbar } from "./components/Topbar.jsx";
import { OnboardingBanner } from "./components/OnboardingBanner.jsx";
import { ProtectedRoute } from "./components/ProtectedRoute.jsx";

import { Login } from "./pages/Login.jsx";
import { Onboarding } from "./pages/Onboarding.jsx";
import { Me } from "./pages/Me.jsx";
import { Feed } from "./pages/Feed.jsx";
import { Players } from "./pages/Players.jsx";
import { PlayerProfile } from "./pages/PlayerProfile.jsx";
import { Leaderboard } from "./pages/Leaderboard.jsx";
import { Admin } from "./pages/Admin.jsx";
import { MatchDetail } from "./pages/MatchDetail/index.jsx";
import { NotFound } from "./pages/NotFound.jsx";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginShell />}>
        <Route index element={<Login />} />
      </Route>
      <Route element={<AppShell />}>
        <Route path="/" element={<Feed />} />
        <Route path="/match/:matchId/*" element={<MatchDetail />} />
        <Route path="/players" element={<Players />} />
        <Route path="/players/:steamId" element={<PlayerProfile />} />
        <Route path="/leaderboard" element={<Leaderboard />} />
        <Route path="/onboarding" element={<ProtectedRoute><Onboarding /></ProtectedRoute>} />
        <Route path="/me" element={<ProtectedRoute><Me /></ProtectedRoute>} />
        <Route path="/admin" element={<ProtectedRoute requireAdmin><Admin /></ProtectedRoute>} />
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
        <OnboardingBanner />
        <main className="main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function LoginShell() {
  return (
    <div className="app-login">
      <Outlet />
    </div>
  );
}
