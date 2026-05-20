import { Link } from "react-router-dom";

export function NotFound() {
  return (
    <div className="card">
      <h1>404 — page not found</h1>
      <p className="muted">
        Nothing here. <Link to="/">Back to feed</Link>.
      </p>
    </div>
  );
}
