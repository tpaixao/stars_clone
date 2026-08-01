// Overlay buttons on the star map: zoom, fit, and the Done button that ends
// waypoint targeting — the only way out of it without an Esc key.

export function MapControls({
  onZoomIn,
  onZoomOut,
  onFit,
  targeting,
  onDoneTargeting,
}: {
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
  targeting: boolean;
  onDoneTargeting: () => void;
}) {
  return (
    <div className="map-controls">
      {targeting && (
        <button className="primary map-done" onClick={onDoneTargeting}>
          Done
        </button>
      )}
      <button aria-label="Zoom in" title="Zoom in" onClick={onZoomIn}>
        +
      </button>
      <button aria-label="Zoom out" title="Zoom out" onClick={onZoomOut}>
        −
      </button>
      <button aria-label="Fit galaxy" title="Fit galaxy" onClick={onFit}>
        ⛶
      </button>
    </div>
  );
}
