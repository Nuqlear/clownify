// Route guard. Public read routes don't use this; only /onboarding, /me, /admin do.
//
// While /api/me is in flight we render a spinner. On 401/403 we bounce to /
// (the feed is public — anonymous users can still browse). The Topbar's
// "sign in" button is the entry point for getting authenticated.
// `requireAdmin` adds the admin-role check on top.

import { Navigate } from "react-router-dom";
import { useCurrentUser } from "../api/queries.js";
import { Loading } from "./Loading.jsx";

export function ProtectedRoute({ children, requireAdmin = false }) {
  const me = useCurrentUser();

  if (me.isLoading) return <Loading />;

  if (me.isError || !me.data) {
    return <Navigate to="/" replace />;
  }
  if (requireAdmin && !me.data.is_admin) {
    return <Navigate to="/" replace />;
  }
  return children;
}
