import { Button } from "./ui/Button.jsx";

export function RadarZoomControls({ zoom, zoomIn, zoomOut, reset, canZoomIn, canZoomOut }) {
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <Button variant="ghost" size="sm" onClick={zoomOut} disabled={!canZoomOut}>−</Button>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          minWidth: 40,
          textAlign: "center",
        }}
      >
        {zoom.toFixed(2)}×
      </span>
      <Button variant="ghost" size="sm" onClick={zoomIn} disabled={!canZoomIn}>+</Button>
      <Button variant="ghost" size="sm" onClick={reset}>reset</Button>
    </div>
  );
}
