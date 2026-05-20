export function Loading({ label = "Loading…" }) {
  return (
    <div className="row" style={{ padding: 24, justifyContent: "center" }}>
      <span className="spinner" />
      <span className="muted">{label}</span>
    </div>
  );
}

export function ErrorBox({ error, title = "Something went wrong" }) {
  const message = error?.message || String(error);
  return (
    <div className="error">
      <strong>{title}</strong>
      <div className="muted" style={{ marginTop: 4 }}>{message}</div>
    </div>
  );
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}
