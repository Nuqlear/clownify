// Route guard. Public read routes don't use this; only /onboarding, /me, /admin do.
//
// While /api/me is in flight we render a spinner. On 401/403 we redirect to /login.
// `requireAdmin` adds the admin-role check on top.

import { Navigate, useLocation } from "react-router-dom";
import { useCurrentUser } from "../api/queries.js";
import { Loading } from "./Loading.jsx";

export function ProtectedRoute({ children, requireAdmin = false }) {
  const me = useCurrentUser();
  const location = useLocation();

  if (me.isLoading) return <Loading />;

  if (me.isError || !me.data) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  if (requireAdmin && !me.data.is_admin) {
    return <Navigate to="/" replace />;
  }
  return children;
}
