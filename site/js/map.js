// Zoom and pan for the SVG map on a study page: wheel or pinch to zoom, drag to move. Zooming in shows the names of
// smaller areas, whose dots are there from the start, (pages.py sets data-tier) and an overview map with a frame around what is shown.

export const MAX_ZOOM = 20;
// zoom factor from which areas of a tier are named (1 = region, 2 = subregion, 3 = appellation or village)
export const SHOW_FROM = { 1: 1, 2: 2.5, 3: 6 };

/** The view [x, y, width, height] after zooming `factor` around the point (px, py), kept inside the whole map. */
export function zoomAt([x, y, width, height], px, py, factor, [bx, by, bw, bh]) {
  const w = Math.min(bw, Math.max(bw / MAX_ZOOM, width / factor));
  const h = w * (bh / bw);
  const clamp = (v, low, high) => Math.min(high, Math.max(low, v));
  return [
    clamp(px - (px - x) * (w / width), bx, bx + bw - w),
    clamp(py - (py - y) * (h / height), by, by + bh - h),
    w, h,
  ];
}

/** An area with finer areas inside (data-group) makes way for them once those are named. */
export function replaced({ tier, group }, zoom) {
  return group !== undefined && zoom >= (SHOW_FROM[Number(tier) + 1] ?? Infinity);
}

/** Whether an area's name shows at this zoom. */
export function named(data, zoom) {
  return zoom >= SHOW_FROM[data.tier] && !replaced(data, zoom);
}

function setUp(box) {
  const map = box.querySelector('.map');
  const mini = box.querySelector('.minimap');
  const frame = mini.querySelector('rect');
  const base = map.getAttribute('viewBox').split(' ').map(Number);
  let view = base;

  function draw() {
    const zoom = base[2] / view[2];
    map.setAttribute('viewBox', view.join(' '));
    // names and dots keep their size on screen; a tall country is fitted by height, so ask the SVG for its scale
    const unit = 1 / map.getScreenCTM().a;
    for (const dot of map.querySelectorAll('.dot')) {
      dot.setAttribute('transform', `translate(${dot.dataset.x} ${dot.dataset.y}) scale(${unit})`);
      dot.style.display = replaced(dot.dataset, zoom) ? 'none' : 'inline';
    }
    for (const name of map.querySelectorAll('text')) {
      name.style.display = named(name.dataset, zoom) ? 'inline' : 'none';
      name.style.fontSize = `${13 * unit}px`;
      name.style.strokeWidth = `${3 * unit}px`;
      name.setAttribute('x', Number(name.dataset.x) + 8 * unit);
      name.setAttribute('y', Number(name.dataset.y) + 4 * unit);
    }
    const zoomed = zoom > 1.01;
    mini.style.display = zoomed ? 'block' : 'none';
    // zoomed out, one finger still scrolls the page
    map.style.touchAction = zoomed ? 'none' : 'pan-y';
    ['x', 'y', 'width', 'height'].forEach((key, i) => frame.setAttribute(key, view[i]));
  }

  /** A screen position in map coordinates. */
  function toMap(event) {
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(map.getScreenCTM().inverse());
    return [point.x, point.y];
  }

  function zoom(factor, [px, py] = [view[0] + view[2] / 2, view[1] + view[3] / 2]) {
    view = zoomAt(view, px, py, factor, base);
    draw();
  }

  map.addEventListener('wheel', (event) => {
    // zoomed out and scrolling down: that is meant for the page
    if (view[2] >= base[2] && event.deltaY > 0 && !event.ctrlKey) return;
    event.preventDefault();
    // a trackpad pinch arrives as ctrl + wheel with small steps
    zoom(Math.exp(-event.deltaY * (event.ctrlKey ? 0.01 : 0.002)), toMap(event));
  }, { passive: false });

  const fingers = new Map();
  map.addEventListener('pointerdown', (event) => {
    map.setPointerCapture(event.pointerId);
    fingers.set(event.pointerId, event);
  });
  map.addEventListener('pointermove', (event) => {
    const previous = fingers.get(event.pointerId);
    if (!previous) return;
    const other = [...fingers.values()].find((f) => f.pointerId !== event.pointerId);
    fingers.set(event.pointerId, event);
    if (other) {
      const gap = (a) => Math.hypot(a.clientX - other.clientX, a.clientY - other.clientY);
      const middle = { clientX: (event.clientX + other.clientX) / 2, clientY: (event.clientY + other.clientY) / 2 };
      zoom(gap(event) / (gap(previous) || 1), toMap(middle));
    } else {
      const [ax, ay] = toMap(previous);
      const [bx, by] = toMap(event);
      view = zoomAt([view[0] - (bx - ax), view[1] - (by - ay), view[2], view[3]], view[0], view[1], 1, base);
      draw();
    }
  });
  for (const type of ['pointerup', 'pointercancel']) {
    map.addEventListener(type, (event) => fingers.delete(event.pointerId));
  }

  const buttons = box.querySelector('.map-buttons');
  buttons.hidden = false;
  buttons.addEventListener('click', (event) => {
    const factor = Number(event.target.dataset.zoom);
    if (factor) zoom(factor);
  });
  new ResizeObserver(draw).observe(map);
}

if (typeof document !== 'undefined') document.querySelectorAll('.map-box').forEach(setUp);
