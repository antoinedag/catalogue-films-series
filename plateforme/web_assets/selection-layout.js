/* Shared, deterministic geometry. All choices occupy the same unpaginated board. */
(function (root) {
  "use strict";
  function radialLayout(count, viewportWidth = 1000) {
    const compact = viewportWidth < 680;
    const dense = count > 24;
    const width = compact || dense ? 104 : 128;
    const height = compact || dense ? 66 : 76;
    const ratio = count > 8 && !compact ? Math.min(dense ? 1.3 : 1.7, Math.max(1.15, viewportWidth / 640)) : 1;
    const rings = [];
    let ringCount = 0;
    while (4 * ringCount * (ringCount + 1) < count) ringCount++;
    let remaining = count;
    const points = [];
    for (let index = 0; index < ringCount; index++) {
      const weight = (ringCount * (ringCount + 1) - index * (index + 1)) / 2;
      const amount = Math.max(1, Math.round(remaining * (index + 1) / weight));
      remaining -= amount;
      let radius = index ? rings[index - 1].radius + height / 2 + 8 : compact || dense ? 120 : 140;
      let candidates;
      // Axis-aligned collision checks keep labels readable without wasting space
      // on a conservative diagonal spacing between every pair of cards.
      for (;;) {
        candidates = Array.from({ length: amount }, (_, i) => {
          const angle = -Math.PI / 2 + 2 * Math.PI * (i + (index % 2 ? .5 : 0)) / amount;
          return { x: Math.cos(angle) * radius * ratio, y: Math.sin(angle) * radius, ring: index };
        });
        const combined = [...points, ...candidates];
        const collision = candidates.some((p, i) => combined.slice(0, points.length + i).some(q => Math.abs(p.x - q.x) < width + 12 && Math.abs(p.y - q.y) < height + 12));
        if (!collision) break;
        radius += 3;
      }
      rings.push({ radius, radiusX: radius * ratio, radiusY: radius, count: amount });
      points.push(...candidates);
    }
    const radius = rings.at(-1)?.radius || 0;
    const boardWidth = Math.ceil(2 * (radius * ratio + width / 2 + 16));
    const boardHeight = Math.ceil(2 * (radius + height / 2 + 16));
    return { size: Math.max(boardWidth, boardHeight), width: boardWidth, height: boardHeight, cardWidth: width, cardHeight: height, points, rings };
  }
  function distanceToRect(x, y, rect) {
    return Math.hypot(Math.max(rect.left - x, 0, x - rect.right), Math.max(rect.top - y, 0, y - rect.bottom));
  }
  function swipePosition(dx, span = 240) {
    const value = Math.max(0, Math.min(100, 50 + dx / Math.max(1, span) * 100));
    const index = value < 40 ? 0 : value > 60 ? 1 : -1;
    return { value, index, strength: index < 0 ? 0 : (Math.abs(value - 50) - 10) / 40 };
  }
  const api = { radialLayout, distanceToRect, swipePosition };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.MauveSelection = api;
})(typeof window !== "undefined" ? window : globalThis);
