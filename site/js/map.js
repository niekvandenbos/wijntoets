// Zoom and pan for the SVG map on a study page: wheel or pinch to zoom, drag to move. Zooming in shows the names of
// smaller areas, whose dots are there from the start (pages.py sets data-tier), and an overview map with a frame around
// what is shown. A region's map (data-all) starts on that region, names everything in it and zooms no further out.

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

// label positions to try, in heights of the label from its dot: right, left, above, below, then further up and down
const SPOTS = [['r', 0], ['l', 0], ['c', -1], ['c', 1], ['r', -1], ['r', 1], ['l', -1], ['l', 1], ['r', -2], ['r', 2],
  ['l', -2], ['l', 2], ['c', -2], ['c', 2]];

/**
 * Where to put each name so that it covers no other name or dot. All sizes in screen pixels: a label is its dot
 * {x, y} with the name's {width, height}; `dots` are the points to keep free, `blocked` other boxes [left, top,
 * right, bottom] such as the buttons, and `edges` the left and right of the map. Earlier labels choose first; one with
 * no free spot may cover a name or dot, but still stays readable: inside the map and off the blocked boxes.
 * Returns per label the left edge and vertical middle of its name.
 */
export function placeLabels(labels, dots, blocked = [], [min, max] = [-Infinity, Infinity], gap = 8) {
  const taken = dots.map(({ x, y }) => [x - 5, y - 5, x + 5, y + 5]);
  const apart = (a, others) => others.every((b) => a[2] <= b[0] || a[0] >= b[2] || a[3] <= b[1] || a[1] >= b[3]);
  const readable = (a) => a[0] >= min && a[2] <= max && apart(a, blocked);
  return labels.map(({ x, y, width, height }) => {
    const boxes = SPOTS.map(([side, rows]) => {
      const left = { r: x + gap, l: x - gap - width, c: x - width / 2 }[side];
      const middle = y + rows * height;
      return [left, middle - height / 2, left + width, middle + height / 2];
    });
    const box = boxes.find((a) => readable(a) && apart(a, taken)) ?? boxes.find(readable) ?? boxes[0];
    taken.push(box);
    return { left: box[0], middle: (box[1] + box[3]) / 2 };
  });
}

function setUp(box) {
  const map = box.querySelector('.map');
  const mini = box.querySelector('.minimap');
  const frame = mini.querySelector('rect');
  const base = map.getAttribute('viewBox').split(' ').map(Number);
  const full = mini.getAttribute('viewBox').split(' ').map(Number);
  const all = box.dataset.all !== undefined;
  let view = base;

  function draw() {
    // the zoom compared to the whole country, so a region's map shows the same as that part of the country map
    const zoom = full[2] / view[2];
    map.setAttribute('viewBox', view.join(' '));
    // names and dots keep their size on screen; a tall country is fitted by height, so ask the SVG for its scale
    const unit = 1 / map.getScreenCTM().a;
    for (const dot of map.querySelectorAll('.dot')) {
      dot.setAttribute('transform', `translate(${dot.dataset.x} ${dot.dataset.y}) scale(${unit})`);
      dot.style.display = !all && replaced(dot.dataset, zoom) ? 'none' : 'inline';
    }
    const names = [...map.querySelectorAll('text')].filter((name) => {
      const visible = all || named(name.dataset, zoom);
      name.style.display = visible ? 'inline' : 'none';
      name.style.fontSize = `${13 * unit}px`;
      name.style.strokeWidth = `${3 * unit}px`;
      return visible;
    }).sort((a, b) => a.dataset.tier - b.dataset.tier);
    const px = (element) => ({ x: element.dataset.x / unit, y: element.dataset.y / unit });
    const dots = [...map.querySelectorAll('.dot')].filter((dot) => dot.style.display !== 'none').map(px);
    const labels = names.map((name) => ({ ...px(name), width: name.getComputedTextLength() / unit, height: 14 }));
    // the SVG's edges and the buttons on top of it, in the same pixels as the labels
    const area = (element) => {
      const r = element.getBoundingClientRect();
      return [...toMap({ clientX: r.left, clientY: r.top }), ...toMap({ clientX: r.right, clientY: r.bottom })]
        .map((v) => v / unit);
    };
    const [left, , right] = area(map);
    placeLabels(labels, dots, [area(box.querySelector('.map-buttons'))], [left, right]).forEach(({ left, middle }, i) => {
      names[i].setAttribute('x', left * unit);
      names[i].setAttribute('y', (middle + 4.5) * unit);
    });
    const zoomed = view[2] < base[2] / 1.01;
    mini.style.display = zoom > 1.01 ? 'block' : 'none';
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
