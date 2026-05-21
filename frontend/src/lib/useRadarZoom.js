// Shared wheel-zoom + drag-to-pan behaviour for radar views (Map tab, Nades
// tab). Returns a containerRef + transform style; consumer mounts those on a
// fixed-size box and renders the image + svg inside the transformed layer.
//
// Why a native wheel listener instead of React's onWheel prop:
// React attaches `wheel` as a passive listener by default, so calling
// preventDefault() inside an `onWheel={...}` handler is a silent no-op and the
// page keeps scrolling behind the zoom. Binding with { passive: false } via
// addEventListener fixes that.

import { useCallback, useEffect, useRef, useState } from "react";

const ZOOM_STEP = 0.25;

export function useRadarZoom({ canvas, min = 1, max = 4 }) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const containerRef = useRef(null);
  const dragRef = useRef(null);
  const zoomRef = useRef(zoom);
  useEffect(() => { zoomRef.current = zoom; }, [zoom]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onWheel = (e) => {
      e.preventDefault();
      const z = zoomRef.current;
      const delta = e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP;
      const next = Math.max(min, Math.min(max, z + delta));
      if (next === z) return;
      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left - canvas / 2;
      const cy = e.clientY - rect.top - canvas / 2;
      const ratio = next / z;
      setPan((p) => ({
        x: p.x - cx * (ratio - 1),
        y: p.y - cy * (ratio - 1),
      }));
      setZoom(next);
      if (next === min) setPan({ x: 0, y: 0 });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [canvas, min, max]);

  const onMouseDown = (e) => {
    if (zoom <= min) return;
    dragRef.current = { x: e.clientX - pan.x, y: e.clientY - pan.y };
  };
  const onMouseMove = (e) => {
    if (!dragRef.current) return;
    setPan({ x: e.clientX - dragRef.current.x, y: e.clientY - dragRef.current.y });
  };
  const onMouseUp = () => { dragRef.current = null; };

  const zoomIn = useCallback(() => {
    setZoom((z) => Math.min(max, z + ZOOM_STEP));
  }, [max]);
  const zoomOut = useCallback(() => {
    setZoom((z) => {
      const next = Math.max(min, z - ZOOM_STEP);
      if (next === min) setPan({ x: 0, y: 0 });
      return next;
    });
  }, [min]);
  const reset = useCallback(() => { setZoom(1); setPan({ x: 0, y: 0 }); }, []);

  const transformStyle = {
    position: "absolute",
    inset: 0,
    transformOrigin: "center center",
    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
  };

  return {
    containerRef,
    zoom, min, max,
    transformStyle,
    onMouseDown, onMouseMove, onMouseUp,
    zoomIn, zoomOut, reset,
    canZoomIn: zoom < max,
    canZoomOut: zoom > min,
    isPanning: zoom > min,
  };
}
