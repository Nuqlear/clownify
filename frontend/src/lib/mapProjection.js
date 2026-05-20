// Shared world→radar projection logic.
//
// All overhead radars Valve ships are 1024px square. map-data.json (in
// frontend/public/maps/) records the (pos_x, pos_y, scale) needed to map
// world coordinates into that 1024px space — the formula matches
// `awpy.plot.utils.game_to_pixel_axis`:
//
//   x_radar = (world_x - pos_x) / scale
//   y_radar = (pos_y - world_y) / scale     ← Y axis flipped
//
// We then scale into whatever canvas size the consumer wants. Callers pass
// the map slug + a desired canvas size and we return a project(pos) function
// + a flag indicating whether the projection is calibrated or a heuristic
// auto-fit (so the UI can show a banner).

import { useEffect, useState } from "react";

export const RADAR_NATIVE_PX = 1024;

export function useMapData() {
  const [data, setData] = useState(null);
  useEffect(() => {
    let cancelled = false;
    fetch("/maps/map-data.json")
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}))
      .then((d) => { if (!cancelled) setData(d); });
    return () => { cancelled = true; };
  }, []);
  return data;
}

export function calibratedProjector(transform, canvas) {
  if (!transform) return null;
  const k = canvas / RADAR_NATIVE_PX;
  return (pos) => {
    if (!pos || pos.x == null || pos.y == null) return null;
    const x = ((pos.x - transform.pos_x) / transform.scale) * k;
    const y = ((transform.pos_y - pos.y) / transform.scale) * k;
    return [x, y];
  };
}

// Auto-fit projection: takes a list of world points and returns a project
// function that places them inside [margin, canvas-margin].
//
// `points` can be huge — grenade trajectories on the Nades tab can run to
// 200k+ entries combined. `Math.min(...arr)` spreads the array as args,
// which blows the JS stack past ~64k entries. Use a manual loop instead.
export function autoFitProjector(points, canvas, margin = 20) {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  let any = false;
  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    if (!p) continue;
    const { x, y } = p;
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
    any = true;
  }
  if (!any) return () => null;
  const range = Math.max(maxX - minX, maxY - minY) || 1;
  return (pos) => {
    if (!pos || pos.x == null || pos.y == null) return null;
    const px = ((pos.x - minX) / range) * (canvas - 2 * margin) + margin;
    const py = canvas - (((pos.y - minY) / range) * (canvas - 2 * margin) + margin);
    return [px, py];
  };
}

// Convenience: full setup for one map. Returns { project, calibrated }.
export function buildProjection({ mapData, mapSlug, canvas, fallbackPoints }) {
  const transform = mapData?.[mapSlug];
  const project = calibratedProjector(transform, canvas);
  if (project) return { project, calibrated: true };
  return { project: autoFitProjector(fallbackPoints ?? [], canvas), calibrated: false };
}
