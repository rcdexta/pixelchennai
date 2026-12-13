// Live flights over Chennai airport: what adsb.fi's receivers heard, two minutes ago, built by the server (app/flights: the
// worker reads the feed every 5 s, builds the picture every 15 s and saves it each 30 s while someone watches) and played
// here as it comes. viewer.js loads this as the map opens (the page preloads it), with the planes off: the light, the weather and the
// clock chip show from the start (rc, 12 Dec 2026), asking the server's last answer for its weather every SKY_S with ?sky=1, which
// does not count as watching, so the worker keeps its slow pace. The planes, and the answer every 30 s, come with the Flights tool.
// The page plays the server's clock DELAY s back, and asks for the next answer a few seconds after the server saves it: each
// answer keeps what the one before said up to where the page has got to, so a plane never jumps when an answer changes.
// Each plane is a small 3D model in metres (fuselage, swept wings, tailplane, fin, engines; a high wing and propellers for a
// turboprop, engines at the tail for a business jet), turned to its heading, banked in a turn and pitched in a climb, then laid
// through the map's own projection and lit from the left like the art. Zoomed in, it is drawn on the art's own pixel grid, so it
// is made of the same squares as the city. Its shadow lies at its true place on the ground; the body is lifted by a squeezed
// height (true up to 15 m, then easing towards 60 m), so a plane climbing out stays near its shadow. The terminal's roof hides
// the nose of a plane at a gate (flights/occluder.png). Where a plane is, which way its nose points and how long it stays parked
// are the server's (app/flights/build.py); the map's own repository checks a whole recorded day of it (qa/flights/check.js).
// What is added for the eye, none of it changing where a plane is: the airline's paint, a line of cabin windows, landing gear
// that folds away after take-off, the nose lifting before the wheels leave and held up through a touchdown, tyre smoke at the
// touchdown, a short trail behind a far plane in the air, and its lamps (red beacon and white strobes that flash by day too;
// position lamps, landing lamps and lit windows after dark). The light follows the sun over Chennai: towards dusk the map is
// multiplied by the sky's colour and the field's lamps come on (flights/lights.json). The weather is the airport's own report
// (METAR VOMM, which the server reads every 10 minutes): clouds' shadows drift with the wind, mist veils the map, rain falls in
// streaks. A chip under the title says Chennai's time and the weather. ?light=day|night and ?wx=clear|cloud|overcast|mist|fog|
// rain|heavy|storm set the light or the weather by hand.
(() => {
  const v = window.viewer, ui = window.icUi, SRC = '/api/flights', OCC = '/flights/occluder', LIGHTS = '/flights/lights.json?v=1';
  const LIFT = 9.6;                                  // AI-layer px to a metre up
  const CAM = [-0.612, -0.612, 0.5];                 // towards the camera (metres east, north, up): the map looks down at 30 degrees, from the south-west
  const SUN = (a => a.map(c => c / Math.hypot(...a)))([-0.55, 0.3, 0.78]);   // the art's light: from the left and above
  const INK = '#2a2622', SHADOW = 'rgba(38, 34, 46, .30)', GLASS = [46, 56, 68];
  const WHITE = [244, 241, 234], WING = [206, 210, 212];
  const LIVERY = {                                   // by callsign prefix: name, flight code, tail colour, then what else the airline paints:
    // e engines, b belly, s the top of the fin and the winglets, r the rear of the body, w the body where it is not white
    IGO: ['IndiGo', '6E', '#1d2b83', { e: '#1d2b83', b: '#1d2b83', s: '#1d2b83' }], AIC: ['Air India', 'AI', '#c8102e', { e: '#c8102e', s: '#e3a72f', r: '#5b1f52' }],
    AXB: ['Air India Express', 'IX', '#f26522', { e: '#f26522', s: '#19a6a8', r: '#f26522' }], AKJ: ['Akasa Air', 'QP', '#ff6a13', { e: '#ff6a13', s: '#5a2d82' }],
    SEJ: ['SpiceJet', 'SG', '#d71920', { e: '#d71920', b: '#d71920' }], UAE: ['Emirates', 'EK', '#c8102e', { s: '#1a7f4b' }], QTR: ['Qatar Airways', 'QR', '#5c0632', { w: '#d6d6da', e: '#d6d6da' }],
    SIA: ['Singapore Airlines', 'SQ', '#1d2a5c', { s: '#d7a13a' }], ALK: ['SriLankan', 'UL', '#1b4f9c', { s: '#c8102e' }], FDB: ['flydubai', 'FZ', '#0f4c81', { s: '#f58220', e: '#0f4c81' }],
    ETD: ['Etihad', 'EY', '#a2865a', { w: '#ece4d4', s: '#6b5330' }], MAS: ['Malaysia Airlines', 'MH', '#0a2d6e', { s: '#c8102e' }], THA: ['Thai Airways', 'TG', '#5a2a82', { s: '#d9a441' }],
    DLH: ['Lufthansa', 'LH', '#0b1f4e', {}], CPA: ['Cathay Pacific', 'CX', '#0b6a5e', {}], KAC: ['Kuwait Airways', 'KU', '#0a5ea8', {}], RBA: ['Royal Brunei', 'BI', '#e7b416', {}],
    CSS: ['SF Airlines', 'O3', '#c21f2f', { s: '#1c1c1c' }], THY: ['Turkish Airlines', 'TK', '#c8102e', { b: '#b9bcc2' }], AXM: ['AirAsia', 'AK', '#e31a1a', { e: '#e31a1a', b: '#e31a1a' }],
    AIQ: ['Thai AirAsia', 'FD', '#e31a1a', { e: '#e31a1a', b: '#e31a1a' }], BAW: ['British Airways', 'BA', '#273b84', { s: '#c8102e', b: '#273b84' }], AFR: ['Air France', 'AF', '#0b2a63', { s: '#c8102e' }],
    GFA: ['Gulf Air', 'GF', '#7a2b3a', { s: '#b8975a' }], OMA: ['Oman Air', 'WY', '#7f6a3c', {}], SVA: ['Saudia', 'SV', '#0f6b4f', { w: '#efe7d6' }], MXD: ['Batik Air', 'OD', '#c8102e', {}],
    BDA: ['Blue Dart', 'BZ', '#13355d', { e: '#13355d', b: '#13355d' }], FIN: ['Finnair', 'AY', '#0b2a63', {}], LLR: ['Alliance Air', '9I', '#1a4f8b', { s: '#f26522' }],
    ETH: ['Ethiopian', 'ET', '#1a7f3c', { s: '#d4252a' }], UBG: ['US-Bangla', 'BS', '#c8102e', { s: '#0b6e4f' }], ABY: ['Air Arabia', 'G9', '#c8102e', { e: '#c8102e' }],
    QFA: ['Qantas', 'QF', '#e0001b', {}], XAX: ['AirAsia X', 'D7', '#e31a1a', { e: '#e31a1a', b: '#e31a1a' }], ELY: ['El Al', 'LY', '#0b3d91', {}], CES: ['China Eastern', 'MU', '#1c2f6e', { s: '#c8102e' }], CSC: ['Sichuan Airlines', '3U', '#c8102e', {}] };
  // the sky's colour over the map by the sun's height (degrees): the map is multiplied by it, and the lights come on as it falls
  const SKY = [[-9, [86, 94, 142]], [-4, [150, 140, 182]], [0, [236, 200, 182]], [4, [255, 240, 226]], [10, [255, 255, 255]]];
  const LAMP = [[[255, 236, 190], 5, 0.9], [[255, 244, 214], 3, 0.55], [[70, 255, 130], 4, 0.9], [[255, 70, 60], 4, 0.9], [[255, 250, 235], 6, 1], [[255, 255, 255], 6, 1],
    [[255, 60, 50], 6, 1], [[80, 235, 120], 2.6, 0.5], [[80, 130, 255], 3.2, 0.8]];   // the field's lights by kind (qa/flights/lights.py): colour, glow in metres, strength
  const RED = [255, 60, 50], GREEN = [70, 255, 130], LIGHT = [255, 255, 255], CABIN = [255, 214, 140];
  const squeeze = h => h < 15 ? h : 15 + 45 * (1 - Math.exp(-(h - 15) / 300));
  const sim = { t: 0, speed: 1 };                   // t: s after the answer's t0 the page shows; it follows the server's clock
  let ST = null, stAsked = false, ltAsked = false, shown = false, firstIn = false;                     // the main roads, lit at night (flights/streets.json): asked for once it gets dark
  let D = null, occ = null, LT = null, last = 0, NOW = 0, MODE = new URLSearchParams(window.icQuery ?? location.search).get('light') || 'auto';
  let WX = null, WXQ = new URLSearchParams(window.icQuery ?? location.search).get('wx') || 'real';   // the day's weather reports; a weather set by hand
  const AIR = { rain: 0, mist: 0, cloud: 0, storm: 0, dx: 0, dy: 0, at: 0, on: 0 };   // what the weather does to the picture, eased from report to report; how far the clouds have drifted (metres east, north)
  const STILL = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // flights core: from here to its end mark it touches no page, so qa/flights/check.js runs it in node on a whole recorded day
  const K = 8;                                       // AI-layer px to a metre on the ground: a metre east goes (K, -K/2), a metre north (-K, -K/2)
  // ---------------------------------------------------------------- where each aircraft is at time t
  // A fix is [s, x, y of the plane's middle, height m, ground speed kt, nose deg, on the ground 0/1]: the builder
  // (qa/flights/replay.py) has decided all of it, the nose too. Here the fixes are only joined.
  const rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI, wrap = a => ((a % 360) + 540) % 360 - 180;
  const toM = (dx, dy) => [(dx / K - 2 * dy / K) / 2, (-2 * dy / K - dx / K) / 2];               // art px offset to metres east, north
  function prep(file) {
    for (const T of file.ac) {
      [T.L, T.S, T.kind] = T.sz;                     // length, span (m), kind: from types.json, by the builder
      const fx = T.fx;
      for (let i = 0; i < fx.length; i++) {          // [7] bank in a turn, [8] pitch in a climb, degrees
        const a = fx[Math.max(0, i - 1)], b = fx[Math.min(fx.length - 1, i + 1)], dt = b[0] - a[0], f = fx[i];
        if (f[6] || dt <= 0 || dt > 30) { f[7] = 0; f[8] = 0; continue; }
        const vm = Math.max(30, f[4] * 0.514), w = rad(wrap(b[5] - a[5])) / dt;
        f[7] = Math.max(-25, Math.min(25, deg(Math.atan(vm * w / 9.81))));
        f[8] = Math.max(-2, Math.min(17, deg(Math.atan2((b[3] - a[3]) / dt, vm)) + Math.max(2, Math.min(6.5, 2 + (180 - f[4]) / 10))));   // the way it flies, and the nose higher the slower it is
      }
      T.td = [];
      for (let i = 1; i < fx.length; i++) {          // the nose comes up before the wheels leave the runway and is held up through a touchdown, whose place is kept for its smoke
        const a = fx[i - 1], b = fx[i]; if (b[0] - a[0] > 20 || a[6] === b[6]) continue;
        if (a[6] && a[4] > 90) a[8] = Math.max(a[8], 0.6 * b[8]);
        if (b[6] && b[4] > 60) { a[8] = Math.max(a[8], 4.5); b[8] = 3; T.td.push([b[0], b[1], b[2], b[5]]); }
      }
    }
  }
  const lerpA = (a, b, f) => a + wrap(b - a) * f;
  function set(o, x, y, h, hd, roll, pitch, a, gs, vs, live) { o.x = x; o.y = y; o.h = h; o.hd = hd; o.roll = roll; o.pitch = pitch; o.a = a; o.gs = gs; o.vs = vs; o.live = live; return true; }
  function where(T, t, o) {                          // fills o: x, y (art px of the ground point), h (m), hd, roll, pitch, a (opacity), gs (kt), vs (m/s), live (0 once it is parked and silent); false when not shown
    const fx = T.fx, n = fx.length;
    if (t < fx[0][0] - 2) return false;
    if (t >= fx[n - 1][0]) {
      const f = fx[n - 1], wait = t - f[0];
      if (f[6]) return t >= T.until ? false : set(o, f[1], f[2], 0, f[5], 0, 0, Math.min(1, (T.until - t) / 4), 0, 0, 0);   // parked: till the builder says it has gone
      return wait > 25 ? false : set(o, f[1], f[2], f[3], f[5], f[7], f[8], 1 - wait / 25, f[4], 0, 1);                       // out of the receivers' reach: fade
    }
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (fx[m][0] <= t) lo = m; else hi = m; }
    const a = fx[lo], b = fx[hi], dt = b[0] - a[0] || 1, s = Math.max(0, Math.min(1, (t - a[0]) / dt));
    let x, y;
    if (dt <= 30 && lo > 0 && hi < n - 1) {          // a smooth curve through the fixes (Catmull-Rom, by time)
      const p = fx[lo - 1], q = fx[hi + 1], ma = [(b[1] - p[1]) / (b[0] - p[0]), (b[2] - p[2]) / (b[0] - p[0])], mb = [(q[1] - a[1]) / (q[0] - a[0]), (q[2] - a[2]) / (q[0] - a[0])];
      const s2 = s * s, s3 = s2 * s, h00 = 2 * s3 - 3 * s2 + 1, h10 = s3 - 2 * s2 + s, h01 = -2 * s3 + 3 * s2, h11 = s3 - s2;
      x = h00 * a[1] + h10 * dt * ma[0] + h01 * b[1] + h11 * dt * mb[0]; y = h00 * a[2] + h10 * dt * ma[1] + h01 * b[2] + h11 * dt * mb[1];
    } else { x = a[1] + (b[1] - a[1]) * s; y = a[2] + (b[2] - a[2]) * s; }
    return set(o, x, y, a[3] + (b[3] - a[3]) * s, lerpA(a[5], b[5], s), a[7] + (b[7] - a[7]) * s, a[8] + (b[8] - a[8]) * s, Math.min(1, (t - fx[0][0] + 2) / 4), a[4] + (b[4] - a[4]) * s, (b[3] - a[3]) / dt, 1);
  }
  // end of flights core

  // ---------------------------------------------------------------- the model, in metres: x forward, y to the right, z up
  function hex(c) { const n = parseInt(c.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; }
  function tube(st, n, cy, cz, col, paint) {         // st: [x, radius, z offset]; faces between rings, and the two ends; paint(ring, up, side): a face's own colour
    const rings = st.map(([x, r, dz]) => Array.from({ length: n }, (_, k) => { const a = 2 * Math.PI * (k + 0.5) / n; return [x, cy + r * Math.cos(a), cz + dz + r * 1.04 * Math.sin(a)]; }));
    const out = [];
    for (let i = 0; i + 1 < rings.length; i++) for (let k = 0; k < n; k++) {
      const k2 = (k + 1) % n, a = 2 * Math.PI * (k + 1) / n;
      out.push({ p: [rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]], c: (paint && paint(i, Math.sin(a), Math.cos(a))) || col });
    }
    out.push({ p: rings[0], c: col }, { p: rings[rings.length - 1], c: col });
    return out;
  }
  function slab(a, b, c, d, t, col) {                // a flat plate a-b-c-d (root front, root back, tip back, tip front), t thick: top, bottom, the edges
    const up = q => [q[0], q[1], q[2] + t / 2], dn = q => [q[0], q[1], q[2] - t / 2];
    return [{ p: [a, b, c, d].map(up), c: col }, { p: [a, b, c, d].map(dn), c: col }, { p: [up(a), up(d), dn(d), dn(a)], c: col },
      { p: [up(b), up(c), dn(c), dn(b)], c: col }, { p: [up(c), up(d), dn(d), dn(c)], c: col }];
  }
  function fin(x0, c0, x1, c1, z0, z1, t, col, y = 0) {   // a plate standing up at y (the fin, a winglet): root x0 (chord c0) at z0, tip x1 (chord c1) at z1
    const s = q => [[q[0], y - t / 2, q[1]], [q[0], y + t / 2, q[1]]], A = s([x0, z0]), B = s([x0 - c0, z0]), C = s([x1 - c1, z1]), E = s([x1, z1]);
    return [{ p: [A[0], B[0], C[0], E[0]], c: col }, { p: [A[1], B[1], C[1], E[1]], c: col }, { p: [A[0], E[0], E[1], A[1]], c: col },
      { p: [B[0], C[0], C[1], B[1]], c: col }, { p: [E[0], C[0], C[1], E[1]], c: col }];
  }
  function box(x0, x1, y0, y1, z0, z1, col) {
    const c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], lo = c.map(([x, y]) => [x, y, z0]), hi = c.map(([x, y]) => [x, y, z1]);
    return [{ p: hi, c: col }, { p: lo, c: col }, ...[0, 1, 2, 3].map(i => ({ p: [lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i]], c: col }))];
  }
  function orient(p) { let a = 0; for (let i = 0; i < p.length; i++) { const q = p[(i + 1) % p.length]; a += p[i][0] * q[1] - q[0] * p[i][1]; } return a < 0 ? p.slice().reverse() : p; }
  function model(T) {
    if (T.model) return T.model;
    const L = T.L, S = T.S, h = L / 2, k = T.kind, prop = k === 'prop', biz = k === 'biz', tee = prop || biz, lv = T.lv;
    const r = L > 60 ? 3.1 : L > 50 ? 2.8 : L > 30 && !biz ? 2.0 : prop ? 1.35 : L > 25 ? 1.3 : 0.95;
    const parts = [];                                // [side: -1 left, 0 middle, 1 right, faces, what: 0 body, 1 wing, 2 fin or propeller, 3 tailplane, 4 winglet, 5 engine, 6 landing gear]
    const fus = [[h, 0.08, -0.15], [h - 0.5 * r, 0.52, -0.12], [h - 1.4 * r, 0.86, -0.04], [h - 2.7 * r, 1, 0], [-0.2 * L, 1, 0], [-0.36 * L, 0.72, 0.22], [-0.47 * L, 0.3, 0.52], [-h, 0.12, 0.62]]
      .map(([x, f, dz]) => [x, f * r, dz * r]);
    parts.push([0, tube(fus, 10, 0, 0, lv.w || WHITE, (i, up, side) => i === 1 && up > 0.3 && Math.abs(side) < 0.95 ? GLASS : lv.r && i >= 5 ? lv.r : lv.b && i >= 1 && up < -0.5 ? lv.b : null), 0]);
    const wingZ = prop ? 0.95 * r : -0.55 * r, sweep = prop ? 0.02 : biz ? 0.4 : 0.47, cR = prop ? 0.085 * L : 0.17 * L, cT = prop ? 0.06 * L : 0.045 * L;
    const xR = prop ? 0.07 * L : biz ? 0.04 * L : 0.13 * L, half = S / 2, dz = prop ? 0.03 : 0.09, xLE = y => xR - sweep * (y - r);
    const ts = (prop ? 0.21 : biz ? 0.2 : 0.18) * S, tx = -0.37 * L - (tee ? 0.07 * L : 0), tz = tee ? r * 0.9 + 0.15 * L + 0.3 : 0.4 * r, ty = tee ? 0.1 : 0.6 * r;
    const plan = [[[h, 0], [h - 1.4 * r, 0.86 * r], [-0.2 * L, r], [-0.47 * L, 0.3 * r], [-h, 0], [-0.47 * L, -0.3 * r], [-0.2 * L, -r], [h - 1.4 * r, -0.86 * r]]];   // the shadow's outline
    for (const s of [-1, 1]) {
      const wing = [[xR, s * r * 0.8], [xR - cR, s * r * 0.8], [xLE(half) - cT, s * half], [xLE(half), s * half]], tail = [[tx, s * ty], [tx - 0.1 * L, s * ty], [tx - 0.55 * ts - 0.04 * L, s * ts], [tx - 0.5 * ts, s * ts]];
      parts.push([s, slab(...wing.map(([x, y], i) => [x, y, wingZ + (i > 1 ? dz * half : 0)]), prop ? 0.5 : 0.4, WING), 1]);
      parts.push([s, slab(...tail.map(([x, y], i) => [x, y, tz + (i > 1 ? 0.05 * ts : 0)]), 0.25, WING), 3]);
      plan.push(wing, tail);
      if (!prop) { const wh = 0.05 * S + 0.4, xt = xLE(half), zt = wingZ + dz * half; parts.push([s, fin(xt, cT, xt - 0.7 * wh, 0.5 * cT, zt, zt + wh, 0.25, lv.s || T.tail, s * half), 4]); }
      for (const f of k === 'four' ? [0.37, 0.66] : biz ? [] : prop ? [0.3] : [0.34]) {     // engines under the wing (on it for a turboprop), forward of it
        const y = f * half, er = prop ? 0.55 : L > 60 ? 1.7 : L > 50 ? 1.5 : 1.05, len = prop ? 0.26 * L : 0.12 * L + 1, xf = xLE(y) + (prop ? 0.17 * L : 0.6 * len);
        const z = wingZ + dz * (y - r) + (prop ? -0.1 : -er - 0.25);
        parts.push([s, tube([[xf, er * 0.92, 0], [xf - 0.15 * len, er, 0], [xf - len, er * 0.68, 0]], 8, s * y, z, T.eng), 5]);
        if (prop) parts.push([s, [{ p: Array.from({ length: 14 }, (_, i) => { const a = 2 * Math.PI * i / 14; return [xf + 0.25, s * y + 1.95 * Math.cos(a), z + 1.95 * Math.sin(a)]; }), c: [214, 218, 224], alpha: 0.35 }], 2]);
      }
      if (biz) { const er = 0.55 + 0.012 * L, xf = -0.18 * L;
        parts.push([s, tube([[xf, er * 0.9, 0], [xf - 0.05 * L, er, 0], [xf - 0.17 * L, er * 0.7, 0]], 8, s * (r + er + 0.15), 0.45 * r, T.eng), 5]); }
    }
    const fh = (tee ? 0.17 : L > 50 ? 0.15 : 0.16) * L + 0.6, fx0 = -0.28 * L, fx1 = fx0 - 0.62 * fh - (tee ? 0.04 * L : 0), fz = 0.85 * r, cut = lv.s ? 0.62 : 1;
    const fxm = fx0 + (fx1 - fx0) * cut, fcm = (0.17 - 0.085 * cut) * L, fzm = fz + fh * cut;      // the fin, and its top in the airline's second colour
    parts.push([0, fin(fx0, 0.17 * L, fxm, fcm, fz, fzm, 0.4, T.tail), 2]);
    if (lv.s) parts.push([0, fin(fxm, fcm, fx1, 0.085 * L, fzm, fz + fh, 0.4, lv.s), 2]);
    const lift = prop ? r * 1.1 + 0.4 : biz ? r + 0.7 : r * 1.45 + 0.4;   // the fuselage's middle above the ground, on its wheels
    const gw = L > 50 ? 1.35 : L > 30 ? 1 : 0.7, gy = prop ? 1.5 * r : 0.1 * S, gxm = -0.04 * L, gxn = h - 0.14 * L, TYRE = [58, 56, 60], LEG = [150, 152, 158];
    const leg = (x, y, w, top) => [...box(x - 0.6 * w, x + 0.6 * w, y - 0.42 * w, y + 0.42 * w, -lift, -lift + 1.15 * w, TYRE), ...box(x - 0.14, x + 0.14, y - 0.14, y + 0.14, -lift + 1.15 * w, top, LEG)];
    const top = prop ? -0.6 * r : wingZ + dz * (gy - r) - 0.2;
    parts.push([0, leg(gxn, 0, 0.7 * gw, -0.75 * r), 6], [-1, leg(gxm, -gy, gw, top), 6], [1, leg(gxm, gy, gw, top), 6]);
    const tz2 = wingZ + dz * half + (prop ? 0 : 0.05 * S + 0.4), tx2 = xLE(half) - cT / 2;       // the lamps: wing tips (left, right), tail, top, wing roots, nose leg, the fin's side
    const lights = { tip: [-1, 1].map(s => [tx2, s * half, tz2]), tail: [-h, 0, 0.62 * r], top: [0.05 * L, 0, 1.08 * r], ldg: [-1, 1].map(s => [xR, s * 0.9 * r, wingZ]), nose: [gxn, 0, -0.9 * r], fin: [(fx0 + fx1) / 2 - 0.06 * L, 0, fz + 0.5 * fh] };
    const win = [-1, 1].map(s => [[h - 2.9 * r, s * r, 0.28 * r], [-0.3 * L, s * r, 0.28 * r]]);   // the line of cabin windows, left and right
    return (T.model = { parts, plan: plan.map(orient), lift, lights, win, fh });
  }

  // ---------------------------------------------------------------- the light: the sun's height over Chennai, the sky's colour, how far the lamps are on
  function sunEl(ts) {
    const d = new Date(ts * 1000), n = (Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - Date.UTC(d.getUTCFullYear(), 0, 0)) / 864e5;
    const B = 2 * Math.PI * (n - 81) / 364, eot = 9.87 * Math.sin(2 * B) - 7.53 * Math.cos(B) - 1.5 * Math.sin(B);          // minutes
    const H = rad(15 * ((ts % 86400) / 3600 + 80.17 / 15 + eot / 60 - 12)), dec = rad(-23.44 * Math.cos(2 * Math.PI * (n + 10) / 365)), la = rad(12.99);
    return deg(Math.asin(Math.sin(la) * Math.sin(dec) + Math.cos(la) * Math.cos(dec) * Math.cos(H)));
  }
  function light(ts) {                               // { n: 0 by day to 1 at night, tint: what the map is multiplied by, on: whether it is anything but plain day }
    const el = MODE === 'day' ? 90 : MODE === 'night' ? -90 : sunEl(ts);
    let i = 1; while (i < SKY.length - 1 && el > SKY[i][0]) i++;
    const [e0, c0] = SKY[i - 1], [e1, c1] = SKY[i], f = Math.max(0, Math.min(1, (el - e0) / (e1 - e0)));
    return { n: Math.max(0, Math.min(1, (5 - el) / 11)), tint: c0.map((c, k) => Math.round(c + (c1[k] - c) * f)), on: el < 10 };
  }

  // ---------------------------------------------------------------- the weather: the airport's report in force, and what it does to the picture
  const BYHAND = { clear: ['', 0, 10000], cloud: ['', 4, 10000], overcast: ['', 8, 9000], mist: ['BR', 2, 2500], fog: ['FG', 2, 600], rain: ['RA', 7, 5000], heavy: ['+RA', 8, 2500], storm: ['+TSRA', 8, 3000] };
  function weather(ts) {                             // a report is [s, temperature C, dew point C, wind from deg or null, wind kt, gust kt, visibility m, codes, cloud in eighths]
    if (!WX) return null;
    let i = WX.i || 0; if (WX.obs[i][0] > ts) i = 0; while (i < WX.obs.length - 1 && WX.obs[i + 1][0] <= ts) i++; WX.i = i;
    const o = WX.obs[i], f = BYHAND[WXQ], code = f ? f[0] : o[7], vis = f ? f[2] : o[6];
    return { t: o[0], temp: o[1], from: o[3], kt: o[4], vis, code, cover: f ? f[1] : o[8], storm: /TS/.test(code) ? 1 : 0,
      rain: /RA|SH/.test(code) ? (code[0] === '+' ? 1 : code[0] === '-' ? 0.4 : 0.7) : /DZ/.test(code) ? 0.25 : 0, mist: /FG/.test(code) ? 1 : Math.max(0, Math.min(1, (5000 - vis) / 4000)) };
  }
  function words(w, night) {                         // the report's codes in plain words
    const c = w.code;
    if (w.storm) return w.rain ? 'Thunderstorm' : 'Thunder';
    if (w.rain) return !/RA|SH/.test(c) ? 'Drizzle' : c[0] === '+' ? 'Heavy rain' : c[0] === '-' ? 'Light rain' : /SH/.test(c) ? 'Showers' : 'Rain';
    for (const [k, t] of [['FG', 'Fog'], ['BR', 'Mist'], ['HZ', 'Haze'], ['FU', 'Smoke'], ['DU', 'Dust'], ['SA', 'Dust']]) if (c.includes(k)) return t;
    return w.cover >= 8 ? 'Overcast' : w.cover >= 6 ? 'Cloudy' : w.cover >= 4 ? 'Partly cloudy' : night ? 'Clear' : 'Sunny';
  }
  const rnd = (a, b) => { let x = Math.imul(a ^ 0x9e3779b9, 0x85ebca6b) ^ Math.imul((b | 0) + 0x7f4a7c15, 0xc2b2ae35); x ^= x >>> 15; x = Math.imul(x, 0x2c1b3c6d); x ^= x >>> 12; return (x >>> 0) / 4294967296; };
  const CM = 50, CN = 512;                           // the clouds' shadows: a tile of CN squares of ground, each CM metres, lying on the art's own grid
  let CLD = null;
  function clouds(cover) {                           // the tile for this much cloud (eighths of the sky): noise, cut at the height that leaves that share of the ground in shade
    if (!CLD) {
      const val = new Float32Array(CN * CN);
      for (let y = 0; y < CN; y++) for (let x = 0; x < CN; x++) { let a = 0, amp = 1;
        for (const p of [12, 24, 48]) { const fx = x * p / CN, fy = y * p / CN, i = Math.floor(fx), j = Math.floor(fy), u = fx - i, w = fy - j, su = u * u * (3 - 2 * u), sw = w * w * (3 - 2 * w), at = (i2, j2) => rnd((i2 % p) * 131 + (j2 % p), p);
          a += amp * ((at(i, j) * (1 - su) + at(i + 1, j) * su) * (1 - sw) + (at(i, j + 1) * (1 - su) + at(i + 1, j + 1) * su) * sw); amp *= 0.5; }
        val[y * CN + x] = a; }
      const c = Object.assign(document.createElement('canvas'), { width: CN, height: CN });
      CLD = { val, sorted: Float32Array.from(val).sort(), c, g: c.getContext('2d'), cover: -9, pat: null };
    }
    if (Math.abs(cover - CLD.cover) > 0.2) {
      const share = cover <= 6 ? cover / 8 * 0.5 : 0.375 + 0.625 * (cover - 6) / 2, cut = CLD.sorted[Math.max(0, Math.min(CN * CN - 1, Math.floor((1 - share) * CN * CN)))];
      const im = CLD.g.createImageData(CN, CN), d = im.data;
      for (let i = 0; i < CN * CN; i++) { d[4 * i] = 216; d[4 * i + 1] = 224; d[4 * i + 2] = 240; d[4 * i + 3] = 255 * Math.max(0, Math.min(1, (CLD.val[i] - cut) / 0.14 + (share >= 1 ? 1 : 0))); }
      CLD.g.putImageData(im, 0, 0); CLD.cover = cover; CLD.pat = null;
    }
    return CLD;
  }
  const flash = t => { const c = Math.floor(t / 11), d = t - c * 11 - 2 - 6 * rnd(c, 9); return d < 0 || d > 0.42 ? 0 : d < 0.1 ? 1 - 4 * d : d < 0.18 ? 0 : 0.7 * (1 - (d - 0.18) / 0.24); };   // lightning: a flash and its echo, seconds apart from the next
  function rain(g, cols, rows, u, amt, N, slant) {   // streaks across the screen and rings where the drops land
    const t = NOW / 1000, n = Math.round(amt * cols * rows / (u * u) / 4200), H = rows + 60 * u, W = Math.abs(slant) * H;
    g.globalCompositeOperation = 'source-over'; g.strokeStyle = 'rgb(216,228,242)'; g.lineWidth = Math.max(1, u); g.lineCap = 'butt'; g.globalAlpha = 0.46 - 0.14 * N; g.beginPath();
    for (let i = 0; i < n; i++) {
      const r = rnd(i, 1), f = rnd(i, 2) * H + t * (620 + 520 * r) * u, y = Math.round(f % H - 40 * u), x = Math.round(rnd(i, 7 + Math.floor(f / H)) * (cols + W) - (slant > 0 ? W : 0) + slant * (y + 40 * u)), len = (8 + 14 * r) * u;
      g.moveTo(x, y); g.lineTo(x + slant * len, y + len);
    }
    g.stroke();
    for (let i = 0; i < n * 0.4; i++) {
      const ph = t / 0.8 + rnd(i, 4), c = Math.floor(ph), f = ph - c, R = (1.5 + 6 * f) * u;
      g.globalAlpha = (0.42 - 0.22 * N) * (1 - f); g.beginPath(); g.ellipse(Math.round(rnd(i, 100 + c) * cols), Math.round(rnd(i, 300 + c) * rows), R, R / 2, 0, 0, 7); g.stroke();
    }
    g.globalAlpha = 1;
  }
  const SUNS = {};
  function suns(ts) {                                // sunrise and sunset of ts's own day in Chennai, unix seconds
    const d0 = Math.floor((ts + 19800) / 86400) * 86400 - 19800;
    if (!SUNS[d0]) { let up = 0, down = 0; for (let m = 1; m < 1440; m++) { const a = sunEl(d0 + m * 60 - 60), b = sunEl(d0 + m * 60); if (a < -0.83 && b >= -0.83) up = d0 + m * 60; if (a >= -0.83 && b < -0.83) down = d0 + m * 60; } SUNS[d0] = [up, down]; }
    return SUNS[d0];
  }

  // ---------------------------------------------------------------- drawing: three canvases over the map, every frame
  // cv: shadows, planes, smoke. nt: the dark, multiplied onto the map and the planes, with pools where a lamp lights the ground.
  // tp: the lamps themselves and the names, which the dark does not dim.
  const layer = id => { const c = Object.assign(document.createElement('canvas'), { id }); c.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none'; v.canvas.insertBefore(c, v.overlaysContainer || null); return c; };
  const cv = layer('flights-layer'), ctx = cv.getContext('2d'), nt = layer('flights-night'), nx = nt.getContext('2d'), tp = layer('flights-lamps'), tx = tp.getContext('2d');
  nt.style.mixBlendMode = 'multiply';
  const gl = document.createElement('canvas'), gx = gl.getContext('2d');   // off screen: the ground (shadows, planes on the ground), cut by the roof
  const al = document.createElement('canvas'), ax = al.getContext('2d');   // off screen: one band of light
  const AIW = () => v.world.getItemAt(0).source.dimensions.x * 2;
  function view() {
    const b = v.viewport.getBounds(true), cw = v.container.clientWidth, ch = v.container.clientHeight;
    return { z: cw / (b.width * AIW()), x0: b.x * AIW(), y0: b.y * AIW(), cw, ch };
  }
  const rgb = (c, f) => `rgb(${Math.round(c[0] * f)},${Math.round(c[1] * f)},${Math.round(c[2] * f)})`;
  function frame(T, o, S) {                          // body metres (x forward, y right, z up) of plane o to the canvas
    const cr = Math.cos(rad(o.roll)), sr = Math.sin(rad(o.roll)), cp = Math.cos(rad(o.pitch)), sp = Math.sin(rad(o.pitch)), ch = Math.cos(rad(o.hd)), sh = Math.sin(rad(o.hd)), up = model(T).lift + squeeze(o.h);
    return ([x, y, z]) => { const y1 = y * cr + z * sr, z1 = -y * sr + z * cr, x2 = x * cp - z1 * sp, z2 = x * sp + z1 * cp, e = x2 * sh + y1 * ch, n = x2 * ch - y1 * sh;
      return [(o.x + K * (e - n) - S.ox) * S.s, (o.y - K / 2 * (e + n) - LIFT * (z2 + up) - S.oy) * S.s]; };
  }
  function windows(g, T, o, S, style) {              // the cabin's windows on the side the camera sees: a dotted line
    const M = model(T), w = M.win[Math.cos(rad(o.hd)) - Math.sin(rad(o.hd)) < 0 ? 1 : 0].map(frame(T, o, S)), d = Math.max(1, 0.55 * K * S.s);
    g.strokeStyle = style; g.lineWidth = Math.max(S.q, 0.45 * LIFT * S.s); g.lineCap = 'butt'; g.setLineDash(d > 1.5 ? [d, d] : []);
    g.beginPath(); g.moveTo(w[0][0], w[0][1]); g.lineTo(w[1][0], w[1][1]); g.stroke(); g.setLineDash([]);
  }
  function plane(g, T, o, S) {                       // one plane into context g; S: the canvas transform (ox, oy, s, q)
    const M = model(T), cr = Math.cos(rad(o.roll)), sr = Math.sin(rad(o.roll)), cp = Math.cos(rad(o.pitch)), sp = Math.sin(rad(o.pitch));
    const ch = Math.cos(rad(o.hd)), sh = Math.sin(rad(o.hd)), up = M.lift + squeeze(o.h), pd = [];
    for (const [side, fs, what] of M.parts) {        // body metres to world metres (roll, pitch, then heading), to the canvas; lit and sorted
      if (what === 6 && !o.gear) continue;
      let d = 0; const list = [];
      for (const f of fs) {
        const pts = [], w = []; let fd = 0;
        for (const [x, y, z] of f.p) {
          const y1 = y * cr + z * sr, z1 = -y * sr + z * cr, x2 = x * cp - z1 * sp, z2 = x * sp + z1 * cp, e = x2 * sh + y1 * ch, n = x2 * ch - y1 * sh, u = z2 + up;
          pts.push((o.x + K * (e - n) - S.ox) * S.s, (o.y - K / 2 * (e + n) - LIFT * u - S.oy) * S.s); w.push([e, n, u]); fd += -0.612 * (e + n) + 0.5 * u;
        }
        fd /= f.p.length; d += fd;
        const [a, b, c] = w, U = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], V = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let N = [U[1] * V[2] - U[2] * V[1], U[2] * V[0] - U[0] * V[2], U[0] * V[1] - U[1] * V[0]]; const nl = Math.hypot(...N) || 1;
        if (N[0] * CAM[0] + N[1] * CAM[1] + N[2] * CAM[2] < 0) N = N.map(q => -q);          // lit on the side the camera sees
        const lit = Math.round((0.6 + 0.42 * Math.max(0, (N[0] * SUN[0] + N[1] * SUN[1] + N[2] * SUN[2]) / nl)) * 12) / 12;
        list.push({ pts, fd, fill: rgb(f.c, lit), alpha: f.alpha });
      }
      list.sort((p, q) => p.fd - q.fd);
      pd.push({ d: d / fs.length, side, what, list });
    }
    for (const p of pd) if (p.what === 5) { const w = pd.find(q => q.what === 1 && q.side === p.side); if (w) p.d = Math.min(p.d, w.d - 0.01); }   // an engine hangs under its wing
    pd.sort((p, q) => p.d - q.d);
    const path = pts => { g.beginPath(); g.moveTo(pts[0], pts[1]); for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]); g.closePath(); };
    g.lineJoin = 'round'; g.globalAlpha = o.a; g.fillStyle = INK; g.strokeStyle = INK; g.lineWidth = 2 * S.q;   // the ink: every face a little larger, under the colours
    for (const p of pd) for (const f of p.list) if (!f.alpha) { path(f.pts); g.fill(); g.stroke(); }
    g.lineWidth = 0.6 * S.q;
    for (const p of pd) for (const f of p.list) { path(f.pts); g.globalAlpha = o.a * (f.alpha || 1); g.fillStyle = f.fill; g.fill(); if (!f.alpha) { g.strokeStyle = f.fill; g.stroke(); } }
    if (T.L * K * S.s >= 70 * S.q && T.kind !== 'biz') { g.globalAlpha = o.a * 0.8; windows(g, T, o, S, 'rgb(46,56,68)'); }
    g.globalAlpha = 1;
  }
  function shadow(g, T, o, S) {                      // the plan, flat on the ground at the true place; it goes with the sun
    const M = model(T), ch = Math.cos(rad(o.hd)), sh = Math.sin(rad(o.hd));
    g.beginPath();
    for (const p of M.plan) p.forEach(([x, y], i) => {
      const e = x * sh + y * ch, n = x * ch - y * sh, X = (o.x + K * (e - n) - S.ox) * S.s, Y = (o.y - K / 2 * (e + n) - S.oy) * S.s;
      i ? g.lineTo(X, Y) : g.moveTo(X, Y);
    });
    g.globalAlpha = o.a * (1 - Math.min(0.75, o.h / 700)) * (1 - 0.8 * S.n); g.fillStyle = SHADOW; g.fill('nonzero'); g.globalAlpha = 1;
  }
  function dot(g, T, o, S) {                         // too small for its model: a dot, with a tick along its heading
    const x = (o.x - S.ox) * S.s, y = (o.y - squeeze(o.h) * LIFT - S.oy) * S.s, a = rad(o.hd), dx = Math.sin(a) - Math.cos(a), dy = -(Math.sin(a) + Math.cos(a)) / 2;
    g.globalAlpha = o.a; g.fillStyle = '#fbf8f1'; g.strokeStyle = INK; g.lineWidth = 1.5 * S.q;
    g.beginPath(); g.moveTo(x, y); g.lineTo(x + dx * 7 * S.q, y + dy * 7 * S.q); g.stroke();
    g.beginPath(); g.arc(x, y, 3 * S.q, 0, 7); g.fill(); g.stroke(); g.globalAlpha = 1;
  }
  function smoke(g, td, age, S) {                    // tyre smoke where the wheels met the runway: puffs that grow, rise and thin out
    const a = rad(td[3]), ue = Math.sin(a), un = Math.cos(a);
    for (let j = 0; j < 5; j++) {
      const t = age - j * 0.3, al = 0.5 * (1 - t / 7); if (t <= 0 || al <= 0) continue;
      for (const side of [-1, 1]) {
        const d = j * 14 - 4 * t, e = ue * d + un * side * 3.8, n = un * d - ue * side * 3.8, r = (1.6 + 1.5 * t) * K * S.s;
        g.globalAlpha = al; g.fillStyle = '#e9e4da'; g.beginPath();
        g.ellipse((td[1] + K * (e - n) - S.ox) * S.s, (td[2] - K / 2 * (e + n) - (0.8 + 0.5 * t) * LIFT - S.oy) * S.s, r, r * 0.7, 0, 0, 7); g.fill();
      }
    }
    g.globalAlpha = 1;
  }
  const SPR = {};
  function glow(g, X, Y, c, R, a) {                  // a lamp: a soft round glow of colour c, R canvas px wide, white at its heart
    let sp = SPR[c]; if (!sp) { sp = SPR[c] = document.createElement('canvas'); sp.width = sp.height = 64; const q = sp.getContext('2d'), gr = q.createRadialGradient(32, 32, 0, 32, 32, 32);
      gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.14, `rgba(${c},1)`); gr.addColorStop(0.36, `rgba(${c},.34)`); gr.addColorStop(1, `rgba(${c},0)`); q.fillStyle = gr; q.fillRect(0, 0, 64, 64); }
    g.globalAlpha = Math.max(0, Math.min(1, a)); g.drawImage(sp, X - R, Y - R, 2 * R, 2 * R);
  }
  function lamps(g, T, o, S, N, small) {             // a plane's own lamps: beacon and strobes flash by day too, the rest come on with the dark
    if (!o.live) return;
    const ph = NOW / 1000 + T.ph, moving = o.h >= 8 || o.gs > 0.5, fast = o.h >= 8 || o.gs > 40, p = ph % 1.3;
    const bcn = moving && ph % 1.1 < 0.16, stb = fast && (p < 0.07 || (p > 0.16 && p < 0.23));
    if (small) {
      const X = (o.x - S.ox) * S.s, Y = (o.y - squeeze(o.h) * LIFT - S.oy) * S.s;
      if (N > 0.05) glow(g, X, Y, CABIN, 5 * S.q, 0.8 * N * o.a);
      if (stb) glow(g, X, Y, LIGHT, (4 + 5 * N) * S.q, o.a); else if (bcn && N > 0.05) glow(g, X, Y, RED, 6 * S.q, N * o.a);
      return;
    }
    const M = model(T), F = frame(T, o, S), u = S.q * Math.max(1, Math.min(2.4, T.L * K * S.s / S.q / 90)), at = (q, c, R, a) => { const [X, Y] = F(q); glow(g, X, Y, c, R * u * S.halo, a * o.a); };
    if (N > 0.05) {
      at(M.lights.tip[0], RED, 3.5, N); at(M.lights.tip[1], GREEN, 3.5, N); at(M.lights.tail, LIGHT, 3, 0.8 * N);
      if (T.kind !== 'biz') { g.globalAlpha = N * o.a; windows(g, T, o, S, `rgb(${CABIN})`); }
    }
    if (bcn) at(M.lights.top, RED, 4 + 3 * N, 1);
    if (stb) for (const q of M.lights.tip) at(q, LIGHT, 4 + 5 * N, 1);
    const face = Math.max(0.25, Math.min(1, 0.45 - 0.9 * (Math.sin(rad(o.hd)) + Math.cos(rad(o.hd)))));   // a beam is brightest seen from ahead
    if (o.h >= 8 ? o.h < 3000 : o.gs > 40) for (const q of M.lights.ldg) at(q, LIGHT, 5 + 6 * N, face);
    else if (o.h < 8 && o.gs > 1) at(M.lights.nose, LIGHT, 3.5 + 4 * N, face);
  }
  const O = [], P = {};
  function draw() {
    if (!v.world.getItemCount()) return;
    const V = view(), dpr = Math.min(devicePixelRatio || 1, 2), q = Math.min(dpr, 1 / V.z), snap = q < dpr, s = V.z * q;
    // one canvas pixel to a screen pixel while the art is shrunk; once the art's own pixels show, one to an art pixel and snapped to them
    const ox = snap ? Math.floor(V.x0) : V.x0, oy = snap ? Math.floor(V.y0) : V.y0, cols = Math.ceil(V.cw * q) + 1, rows = Math.ceil(V.ch * q) + 1;
    if (cv.width !== cols || cv.height !== rows) for (const c of [cv, gl, al, nt, tp]) { c.width = cols; c.height = rows; c.style.width = cols / q + 'px'; c.style.height = rows / q + 'px'; }
    const shift = `translate(${((ox - V.x0) * V.z).toFixed(3)}px, ${((oy - V.y0) * V.z).toFixed(3)}px)`;
    for (const c of [cv, nt, tp]) { c.style.imageRendering = snap ? 'pixelated' : 'auto'; if (c.style.transform !== shift) c.style.transform = shift; }
    ctx.clearRect(0, 0, cols, rows); gx.clearRect(0, 0, cols, rows); tx.clearRect(0, 0, cols, rows);
    const ts = on && D ? D.t0 + sim.t : serverNow();   // the planes' moment while they show; otherwise now
    const sky = light(ts), N = sky.n, wx = weather(ts), dw = AIR.on ? Math.max(0, Math.min(0.1, NOW / 1000 - AIR.at)) : 0; AIR.at = NOW / 1000;
    if (wx) {                                        // the picture follows the report gently; the clouds go with the wind, twice as fast as it blows on the ground
      for (const k of ['rain', 'mist', 'cloud', 'storm']) { const to = k === 'cloud' ? wx.cover : wx[k]; AIR[k] = AIR.on ? AIR[k] + (to - AIR[k]) * Math.min(1, dw * 1.2) : to; }
      if (wx.from != null) AIR.from = wx.from; AIR.on = 1;
      const sp = STILL ? 0 : Math.max(3, wx.kt * 0.514 * 2) * Math.min(sim.speed, 3) * dw, a = rad(AIR.from == null ? 40 : AIR.from); AIR.dx -= Math.sin(a) * sp; AIR.dy -= Math.cos(a) * sp;
    }
    const bolt = AIR.storm > 0.5 && !STILL ? flash(NOW / 1000) : 0;
    const S = { ox, oy, s, q: snap ? 1 : q, n: N, halo: 1 + 0.8 * AIR.mist + 0.3 * AIR.rain }, m = 3000, xa = V.x0 - m, xb = V.x0 + V.cw / V.z + m, ya = V.y0 - m, yb = V.y0 + V.ch / V.z + 6000;
    let k = 0;
    if (on && D) for (const T of D.ac) {
      const o = O[k] || (O[k] = {}); if (!where(T, sim.t, o) || o.x < xa || o.x > xb || o.y < ya || o.y > yb) continue;
      if (snap) { o.x = Math.round(o.x); o.y = Math.round(o.y); }
      o.T = T; o.gear = o.h < 8 || (o.vs < -0.5 ? o.h < 600 : o.h < 45); k++;
    }
    const seen = O.slice(0, k).sort((a, b) => a.y - b.y), big = o => o.T.L * K * V.z >= 14;    // far ones first
    const hit = HIT = { sx: (ox - V.x0) * V.z, sy: (oy - V.y0) * V.z, planes: [], labels: [] };   // where a click finds a plane, in screen px
    for (const o of seen) { const M = model(o.T), up = squeeze(o.h) + (big(o) ? M.lift + M.fh / 2 : 0);
      hit.planes.push({ T: o.T, X: (o.x - ox) * s / q + hit.sx, Y: (o.y - up * LIFT - oy) * s / q + hit.sy, R: Math.max(coarse.matches ? 22 : 14, o.T.L * K * V.z * 0.6) }); }
    for (const o of seen) if (big(o)) shadow(gx, o.T, o, S);
    for (const o of seen) if (o.h < 8) (big(o) ? plane : dot)(gx, o.T, o, S);
    if (occ) { gx.globalCompositeOperation = 'destination-out'; gx.imageSmoothingEnabled = !snap; gx.drawImage(occ.img, (occ.x - ox) * s, (occ.y - oy) * s, occ.img.width * s, occ.img.height * s); gx.globalCompositeOperation = 'source-over'; }
    ctx.drawImage(gl, 0, 0);
    for (const o of seen) for (const td of o.T.td) { const age = sim.t - td[0]; if (age > 0 && age < 9 && big(o)) smoke(ctx, td, age, S); }
    ctx.strokeStyle = '#fbf8f1'; ctx.lineWidth = 1.5 * S.q; ctx.lineCap = 'round';
    for (const o of seen) if (!big(o) && o.h >= 8 && o.live) {                                 // a far plane in the air trails the last minute of its way
      let px = (o.x - ox) * s, py = (o.y - squeeze(o.h) * LIFT - oy) * s;
      for (let i = 1; i <= 12 && where(o.T, sim.t - i * 5, P) && P.live; i++) {
        const x = (P.x - ox) * s, y = (P.y - squeeze(P.h) * LIFT - oy) * s;
        ctx.globalAlpha = o.a * 0.55 * (1 - i / 13); ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(x, y); ctx.stroke(); px = x; py = y;
      }
    }
    ctx.globalAlpha = 1;
    for (const o of seen) if (o.h >= 8) (big(o) ? plane : dot)(ctx, o.T, o, S);

    const shade = AIR.cloud > 0.4 && N < 0.97, dim = sky.on || shade || AIR.rain > 0.01;
    nt.style.display = dim ? '' : 'none';
    if (dim) {                                    // the dark, and the light in it: four bands, each the outline of every lit thing at once, like the art's own flat shading
      const wet = AIR.rain * (1 + 0.35 * AIR.storm), under = sky.tint.map((c, i) => { const d = c * (1 - wet * [0.2, 0.17, 0.11][i]); return d + ([226, 231, 255][i] - d) * 0.6 * bolt; });   // rain greys the light; lightning lifts it
      nx.globalCompositeOperation = 'source-over'; nx.fillStyle = rgb(under, 1); nx.fillRect(0, 0, cols, rows);
      if (shade) {                                   // the clouds' shadows: the tile laid on the ground, east along one side and north along the other
        const C = clouds(AIR.cloud), m = CM * K * s; if (!C.pat) C.pat = nx.createPattern(C.c, 'repeat');
        C.pat.setTransform(new DOMMatrix([m, -m / 2, -m, -m / 2, (K * (AIR.dx - AIR.dy) - ox) * s, (-K / 2 * (AIR.dx + AIR.dy) - oy) * s]));
        nx.globalCompositeOperation = 'multiply'; nx.globalAlpha = (1 - N) * (1 - 0.45 * AIR.mist); nx.imageSmoothingEnabled = true; nx.fillStyle = C.pat; nx.fillRect(0, 0, cols, rows); nx.globalAlpha = 1;
      }
      if (!stAsked && N > 0.01 && settled()) { stAsked = true; fetch(STREETS).then(r => r.json()).then(streets).catch(() => { stAsked = false; }); }
      if (!ltAsked && N > 0.01 && settled()) { ltAsked = true; fetch(LIGHTS).then(r => r.json()).then(j => { LT = j; }).catch(() => { ltAsked = false; }); }   // the field's lamps, once it gets dark
      if (ST && N > 0.01) { roads(cols, rows, ox, oy, s, N, sky.tint); nx.globalCompositeOperation = 'lighter'; nx.drawImage(rl, 0, 0); }
      nx.globalCompositeOperation = 'lighter';
      const lit = [];                                // what the planes light: [level, 'pool' x y (canvas px) radius] or [level, 'beam' the plane, its reach in metres]
      for (const o of seen) {
        if (!o.live || !big(o)) continue;
        const T = o.T;
        if (o.h < 8) { lit.push([1, 0, (o.x - ox) * s, (o.y - oy) * s, 0.45 * T.L * K * 1.414 * s]); if (o.gs > 1) lit.push([3, 1, o, o.gs > 40 ? 180 : 80]); }   // a little glow under it; its beam, long on the runway
        else if (o.h < 90) { const a = rad(o.hd), d = 60 + 5 * o.h; lit.push([2, 0, (o.x + K * (Math.sin(a) - Math.cos(a)) * d - ox) * s, (o.y - K / 2 * (Math.sin(a) + Math.cos(a)) * d - oy) * s, (26 + 0.2 * o.h) * K * 1.414 * s]); }
      }
      ax.fillStyle = ax.strokeStyle = `rgb(${sky.tint.map((c, i) => Math.round((255 - c) * N * [0.22, 0.205, 0.17][i]))})`; ax.lineJoin = 'round';
      const round = (X, Y, R) => { if (X + R > 0 && X - R < cols && Y + R > 0 && Y - R < rows) { ax.beginPath(); ax.ellipse(X, Y, R, R / 2, 0, 0, 7); ax.fill(); } };
      for (let i = 0; i < 4 && N > 0.01; i++) {
        ax.clearRect(0, 0, cols, rows);
        if (LT) for (const [x, y, r, lv] of LT.pools) if (i < lv) round((x - ox) * s, (y - oy) * s, r * (1 - 0.72 * i / lv) * K * 1.414 * s);
        for (const [lv, beam, a, b, c] of lit) { if (i >= lv) continue;
          if (!beam) { round(a, b, c * (1 - 0.72 * i / lv)); continue; }
          const T = a.T, h = rad(a.hd), ue = Math.sin(h), un = Math.cos(h), G = (e, n) => [(a.x + K * (e - n) - ox) * s, (a.y - K / 2 * (e + n) - oy) * s], l = T.L / 2 + b * (1 - 0.72 * i / lv);
          ax.beginPath(); ax.moveTo(...G(ue * T.L / 2, un * T.L / 2));
          for (const w of [-7, -3.5, 0, 3.5, 7]) { const c2 = Math.cos(rad(w)), d2 = Math.sin(rad(w)); ax.lineTo(...G((ue * c2 + un * d2) * l, (un * c2 - ue * d2) * l)); }
          ax.fill(); }
        if (occ) { ax.globalCompositeOperation = 'destination-out'; ax.drawImage(occ.img, (occ.x - ox) * s, (occ.y - oy) * s, occ.img.width * s, occ.img.height * s); ax.globalCompositeOperation = 'source-over'; }   // a lamp on the apron does not light the roof
        if (LT) for (const [lv, reach, p] of LT.areas) { if (i >= lv) continue;
          ax.beginPath(); for (let j = 0; j < p.length; j += 2) ax.lineTo((p[j] - ox) * s, (p[j + 1] - oy) * s); ax.closePath(); ax.fill(); ax.lineWidth = 2 * reach * (1 - i / lv) * K * s; ax.stroke(); }
        nx.drawImage(al, 0, 0);
      }
    }
    if (AIR.mist > 0.02 || bolt) {                   // mist: a pale veil by day; by night it only shows as the wider glow round each lamp
      tx.globalAlpha = Math.min(0.6, 0.34 * AIR.mist * (1 - 0.85 * N) + 0.1 * bolt * (1 - N)); tx.fillStyle = rgb(sky.tint.map((c, i) => c * [236, 233, 228][i] / 255), 1); tx.fillRect(0, 0, cols, rows); tx.globalAlpha = 1;
    }
    tx.globalCompositeOperation = 'lighter';
    if (LT && N > 0.02) {                            // the field's lamps; fewer of them where they would run together
      const gap = 30 * K * s / S.q, skip = Math.max(1, Math.ceil(4 / gap));
      LT.pts.forEach(([x, y, kd], i) => {
        if (i % skip) return; const X = (x - ox) * s, Y = (y - oy) * s; if (X < -20 || X > cols + 20 || Y < -20 || Y > rows + 20) return;
        const [c, r, a] = LAMP[kd]; glow(tx, X, Y, c, Math.max(2.2 * S.q, Math.min(r * K * s, 11 * S.q)) * S.halo, a * N);
      });
    }
    if (ST && N > 0.02 && 35 * K * s >= 9 * S.q) {   // the street lamps, once they stand apart on the screen
      const xa2 = ox - 200, ya2 = oy - 200, xb2 = ox + cols / s + 200, yb2 = oy + rows / s + 200, r = Math.max(2 * S.q, Math.min(5 * K * s, 9 * S.q)) * S.halo;
      for (const L of ST) { if (L.b[2] < xa2 || L.b[0] > xb2 || L.b[3] < ya2 || L.b[1] > yb2) continue;
        for (let j = 0; j < L.lamps.length; j += 2) { const X = (L.lamps[j] - ox) * s, Y = (L.lamps[j + 1] - oy) * s; if (X > -20 && X < cols + 20 && Y > -20 && Y < rows + 20) glow(tx, X, Y, STREET, r, 0.75 * N); } }
    }
    if (N > 0.05) for (const o of seen) {            // a plane under way is lit by its own lamps: drawn again over the dark, half as bright as by day
      if (!big(o) || !o.live || (o.h < 8 && o.gs <= 1)) continue;
      const a = o.a; o.a = 1; ax.clearRect(0, 0, cols, rows); plane(ax, o.T, o, S); o.a = a;
      tx.globalCompositeOperation = 'source-over'; tx.globalAlpha = 0.5 * N * a; tx.drawImage(al, 0, 0);
    }
    tx.globalCompositeOperation = 'lighter';
    for (const o of seen) lamps(tx, o.T, o, S, N, !big(o));
    tx.globalCompositeOperation = 'source-over'; tx.globalAlpha = 1;
    if (AIR.rain > 0.02 && !STILL) { const a = rad(AIR.from == null ? 40 : AIR.from), kt = wx ? wx.kt : 0; rain(tx, cols, rows, S.q, AIR.rain, N, Math.max(-0.6, Math.min(0.6, 0.12 + (Math.cos(a) - Math.sin(a)) * kt / 22))); }
    const P0 = selHex && hit.planes.find(P => P.T.hex === selHex);   // the chosen plane: a ring round it
    if (P0) { tx.strokeStyle = '#e9c46a'; tx.lineWidth = 2 * S.q; tx.beginPath(); tx.arc((P0.X - hit.sx) * q, (P0.Y - hit.sy) * q, P0.R * q, 0, 7); tx.stroke(); }
    // the flight's number over every plane that has one; close in, its height too, and closer still the airline and the type.
    // A label that would lie on one already drawn is left out: the chosen plane's goes first, then those under way, then the parked
    const rank = o => (o.T.hex === selHex ? 3 : o.live && (o.h >= 8 || o.gs > 1) ? 2 : 1), boxes = [];
    for (const o of seen.filter(o => o.T.label[0]).sort((a, b) => rank(b) - rank(a))) {
      const T = o.T, len = T.L * K * V.z, u = S.q, sm = len < 120, M = model(T), up = squeeze(o.h) + (big(o) ? M.lift + M.fh + 0.9 * 4 : 0);
      const x = (o.x - ox) * s, y = (o.y - up * LIFT - oy) * s - (sm ? 10 : 12) * u, hh = sm ? 7 : 9;
      const txt = (len >= 200 ? T.label[1] : T.label[0]) + (o.h >= 8 && !sm ? '  ' + feet(o.h) : '');
      tx.font = `600 ${(sm ? 10 : 11) * u}px "Hind Madurai", system-ui, sans-serif`; tx.textAlign = 'left'; tx.textBaseline = 'middle';
      const W = tx.measureText(txt).width + (sm ? 20 : 27) * u, x0 = x - W / 2, b = [x0 - 2 * u, y - (hh + 2) * u, x0 + W + 2 * u, y + (hh + 2) * u];
      if (rank(o) < 3 && boxes.some(c => b[0] < c[2] && b[2] > c[0] && b[1] < c[3] && b[3] > c[1])) continue;
      boxes.push(b); hit.labels.push({ T, b: b.map((v, n) => v / q + (n % 2 ? hit.sy : hit.sx)) });
      tx.globalAlpha = o.a * 0.86; tx.fillStyle = 'rgb(32,30,28)'; tx.beginPath(); tx.roundRect(x0, y - hh * u, W, 2 * hh * u, hh * u); tx.fill();
      tx.globalAlpha = o.a; tx.fillStyle = rgb(T.tail, 1); tx.beginPath(); tx.arc(x0 + (sm ? 8 : 11) * u, y, (sm ? 3 : 4) * u, 0, 7); tx.fill(); tx.strokeStyle = 'rgba(241,232,210,.7)'; tx.lineWidth = u; tx.stroke();
      tx.fillStyle = '#f1e8d2'; tx.fillText(txt, x0 + (sm ? 14 : 19) * u, y + 0.5 * u); tx.globalAlpha = 1;
    }
    if (selHex && NOW - painted > 1000) { painted = NOW; paintNow(); }
    chip(ts, wx);
    if (!shown) { shown = true; for (const c of [nt, tp, air]) c.style.opacity = 1; }   // the first picture fades in
    pace = on || (!STILL && (AIR.rain > 0.02 || AIR.storm > 0.5)) ? 0 : shade && !STILL ? 100 : 1000;   // ms between pictures while the map stands still
  }
  let pace = 0, drawnAt = -1e9, seenAt = '', nap = 0;
  function tick(now) {                               // every frame with the planes, the rain, or a map on the move; else at the sky's own pace, asleep between (a phone's battery)
    raf = 0; clearTimeout(nap);
    last = now; NOW = sim.wall == null ? now : sim.wall;   // sim.wall: a recorder's own clock for the flashing lamps
    if (D) sim.t = serverNow() - (D.delay || 180) - D.t0;
    const b = v.viewport.getBounds(true), at = `${b.x} ${b.y} ${b.width} ${v.container.clientWidth} ${v.container.clientHeight}`, moved = at !== seenAt;
    if (moved || NOW - drawnAt >= pace) { seenAt = at; drawnAt = NOW; draw(); }
    if (moved || !pace) raf = requestAnimationFrame(tick); else nap = setTimeout(wake, Math.max(16, drawnAt + pace - NOW));
  }
  const wake = () => { if (!raf) raf = requestAnimationFrame(tick); };
  for (const e of ['viewport-change', 'animation', 'resize']) v.addHandler(e, wake);   // the map moves: draw with it

  // ---------------------------------------------------------------- the sky chip, under the title: Chennai's time, the weather, the wind
  const ICON = { sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3 7 7M17 17l1.7 1.7M5.3 18.7 7 17M17 7l1.7-1.7"/>', moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    low: '<path d="M3 18h18M7 18a5 5 0 0 1 10 0M12 7.5V10M5.3 11.3 7 13M18.7 11.3 17 13"/>', cloud: '<path d="M7 18h10a4 4 0 0 0 .6-7.96A6 6 0 0 0 6.2 11.1 3.5 3.5 0 0 0 7 18z"/>',
    rain: '<path d="M7 14.5h10a4 4 0 0 0 .6-7.96A6 6 0 0 0 6.2 7.6 3.5 3.5 0 0 0 7 14.5z"/><path d="M8 18v3M12 18v3M16 18v3"/>', storm: '<path d="M7 14.5h10a4 4 0 0 0 .6-7.96A6 6 0 0 0 6.2 7.6 3.5 3.5 0 0 0 7 14.5z"/><path d="m12.5 15.5-2 3h3l-2 3"/>',
    mist: '<path d="M4 8h16M7 12h13M4 16h12"/>', wind: '<path d="M12 20V4.5M6.5 10 12 4.5 17.5 10"/>' };
  const svg = (k, css, px = 15) => `<svg viewBox="0 0 24 24" width="${px}" height="${px}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="flex:none;${css || ''}">${ICON[k]}</svg>`;
  const PILL = 'display:flex;align-items:center;gap:6px;min-height:26px;box-sizing:border-box;border-radius:13px;font:500 12px/1.5 var(--f-text, "Hind Madurai", system-ui, sans-serif);color:var(--cream-2, rgba(241,232,210,.72));font-variant-numeric:tabular-nums;';
  const air = document.createElement('div'), more = document.createElement('div');
  air.className = more.className = 'chip'; air.style.cssText = PILL + 'padding:0 11px 0 8px;white-space:nowrap;cursor:pointer'; more.style.cssText = PILL + 'padding:4px 11px;max-width:min(440px, calc(100vw - 22px));display:none';
  air.setAttribute('role', 'button'); air.tabIndex = 0; air.setAttribute('aria-expanded', 'false'); air.title = 'Chennai time and the weather at the airport. The arrow shows the wind as it blows across the map.';
  const unfold = () => { const open = more.style.display === 'none'; more.style.display = open ? 'flex' : 'none'; air.setAttribute('aria-expanded', String(open)); };
  air.addEventListener('click', unfold); air.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); unfold(); } });
  (host => { if (!host) { host = document.body; air.style.cssText += ';position:fixed;left:14px;top:14px;z-index:30'; more.style.cssText += ';position:fixed;left:14px;top:48px;z-index:30'; } host.append(air, more); })(document.querySelector('.brand'));
  const credit = document.querySelector('.credit'), brand = document.querySelector('.brand'), narrow = matchMedia('(max-width: 720px)');   // on a phone the map's credit sits under the title's column: keep it under this chip too
  const settle = () => { if (credit && brand) credit.style.top = narrow.matches ? Math.round(brand.getBoundingClientRect().bottom + 8) + 'px' : ''; };
  if (brand && window.ResizeObserver) new ResizeObserver(settle).observe(brand); narrow.addEventListener('change', settle); addEventListener('resize', () => { air.key = null; });
  // in Tamil when the page is (viewer.js sets <html lang>): the time as Chennai says it (மாலை 6:30), the date, the weather and the wind in words
  const TA = document.documentElement.lang === 'ta', ist = t => new Date((t + 19800) * 1000);   // ist: Chennai's clock, read with the UTC getters
  const TW = { Thunderstorm: 'இடியுடன் மழை', Thunder: 'இடி', Drizzle: 'தூறல்', 'Heavy rain': 'கனமழை', 'Light rain': 'லேசான மழை', Showers: 'விட்டுவிட்டு மழை', Rain: 'மழை', Fog: 'மூடுபனி', Mist: 'பனிமூட்டம்',
    Haze: 'மங்கலான வானம்', Smoke: 'புகைமூட்டம்', Dust: 'தூசி', Overcast: 'முழு மேகமூட்டம்', Cloudy: 'மேகமூட்டம்', 'Partly cloudy': 'ஓரளவு மேகமூட்டம்', Clear: 'தெளிவான வானம்', Sunny: 'வெயில்' };
  const SAY = TA ? { city: 'சென்னை', calm: 'காற்று இல்லை', light: 'லேசான காற்று', kmh: 'கி.மீ/மணி', up: 'சூரிய உதயம்', down: 'சூரிய அஸ்தமனம்', vis: 'பார்வைத் தொலைவு', far: '10 கி.மீ. அல்லது அதற்கு மேல்', km: 'கி.மீ.',
      hand: 'கையால் அமைத்த வானிலை', rep: 'விமான நிலைய வானிலை அறிக்கை, ', dirs: ['வடக்கு', 'வடகிழக்கு', 'கிழக்கு', 'தென்கிழக்கு', 'தெற்கு', 'தென்மேற்கு', 'மேற்கு', 'வடமேற்கு'] }
    : { city: 'Chennai', calm: 'Calm', light: 'Light wind', kmh: 'km/h', up: 'Sunrise', down: 'Sunset', vis: 'Visibility', far: '10 km or more', km: 'km', hand: 'Weather set by hand', rep: 'Airport report of ', dirs: ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'] };
  const fmt = t => { if (!TA) return new Date(t * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit', hour12: true });
    const d = ist(t), h = d.getUTCHours(); return `${h < 4 ? 'இரவு' : h < 6 ? 'அதிகாலை' : h < 12 ? 'காலை' : h < 16 ? 'மதியம்' : h < 19 ? 'மாலை' : 'இரவு'} ${h % 12 || 12}:${String(d.getUTCMinutes()).padStart(2, '0')}`; };
  if (TA) air.title = 'சென்னை நேரமும் விமான நிலையத்தின் வானிலையும். அம்பு, வரைபடத்தில் காற்று வீசும் திசையைக் காட்டுகிறது.';
  function chip(ts, w) {                             // rewritten when the minute or the report changes
    const key = Math.floor(ts / 60) + (w ? '|' + w.t + w.code + w.cover : '') + WXQ; if (key === air.key) return; air.key = key;
    const el = sunEl(ts), night = el < -4, [up, down] = suns(ts), dot = '<i style="font-style:normal;color:var(--cream-3, rgba(241,232,210,.5))">·</i>', B = t => `<b style="color:var(--cream, #f1e8d2);font-weight:700">${t}</b>`;
    const sign = w && w.storm ? 'storm' : w && w.rain ? 'rain' : w && w.mist >= 0.5 ? 'mist' : Math.abs(el + 0.83) < 5 ? 'low' : night ? 'moon' : w && w.cover >= 6 ? 'cloud' : 'sun';
    let h = svg(sign, 'color:var(--gold, #e9c46a)') + B(fmt(ts)) + `<span data-d>${SAY.city}</span>`, say = TA ? `சென்னையில் ${fmt(ts)}` : `${fmt(ts)} in Chennai`;
    if (w) {
      const km = Math.round(w.kt * 1.852), a = w.from == null ? null : rad(w.from), from = a == null ? '' : SAY.dirs[Math.round(w.from / 45) % 8], wd = words(w, night), said = TA ? TW[wd] : wd;
      const turn = a == null ? 0 : deg(Math.atan2(Math.cos(a) - Math.sin(a), -(Math.sin(a) + Math.cos(a)) / 2));   // the way the wind goes on the screen: a metre east is right and up, a metre north left and up
      h += dot + `<span>${B(Math.round(w.temp) + '°')} ${said}</span>` + dot + (km < 2 ? `<span>${SAY.calm}</span>` : (a == null ? '' : svg('wind', `transform:rotate(${turn.toFixed(0)}deg)`, 13)) + `<span><span data-d>${a == null ? SAY.light : from} </span>${km} ${SAY.kmh}</span>`);
      say += TA ? `, ${Math.round(w.temp)} டிகிரி, ${said}, ${km < 2 ? SAY.calm : (from ? from + ' திசையிலிருந்து ' : '') + 'மணிக்கு ' + km + ' கி.மீ. வேகத்தில் காற்று'}`
        : `, ${Math.round(w.temp)} degrees, ${said.toLowerCase()}, ${km < 2 ? 'calm' : (from ? 'wind from the ' + from + ' at ' : 'wind ') + km + ' kilometres an hour'}`;
    }
    air.innerHTML = h; air.setAttribute('aria-label', say);
    for (const e of air.querySelectorAll('[data-d]')) if (air.getBoundingClientRect().right > innerWidth - 11) e.style.display = 'none';   // too wide for the screen (a phone, in Tamil): first the city's name, then the wind's direction in words (its arrow stays)
    const d = ist(ts), day = TA ? `${['ஞாயிறு', 'திங்கள்', 'செவ்வாய்', 'புதன்', 'வியாழன்', 'வெள்ளி', 'சனி'][d.getUTCDay()]}, ${['ஜனவரி', 'பிப்ரவரி', 'மார்ச்', 'ஏப்ரல்', 'மே', 'ஜூன்', 'ஜூலை', 'ஆகஸ்ட்', 'செப்டம்பர்', 'அக்டோபர்', 'நவம்பர்', 'டிசம்பர்'][d.getUTCMonth()]} ${d.getUTCDate()}`
      : new Date(ts * 1000).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short' });
    more.textContent = [day, ts < up ? SAY.up + ' ' + fmt(up) : ts < down ? SAY.down + ' ' + fmt(down) : SAY.up + ' ' + fmt(suns(ts + 86400)[0]), w && SAY.vis + ' ' + (w.vis >= 10000 ? SAY.far : +(w.vis / 1000).toFixed(1) + ' ' + SAY.km),
      w && (WXQ !== 'real' ? SAY.hand : SAY.rep + fmt(w.t))].filter(Boolean).join('  ·  ');
  }

  // ---------------------------------------------------------------- a plane's card: what it is, where from and to, what it is doing
  let HIT = null, selHex = null, painted = 0, lastFound = 0;
  const coarse = matchMedia('(pointer: coarse)'), P3 = {};
  const TYPES = { A319: 'Airbus A319', A320: 'Airbus A320', A20N: 'Airbus A320neo', A321: 'Airbus A321', A21N: 'Airbus A321neo', A332: 'Airbus A330-200',
    A333: 'Airbus A330-300', A339: 'Airbus A330-900', A359: 'Airbus A350-900', A35K: 'Airbus A350-1000', A388: 'Airbus A380', B737: 'Boeing 737-700',
    B738: 'Boeing 737-800', B739: 'Boeing 737-900', B38M: 'Boeing 737 MAX 8', B39M: 'Boeing 737 MAX 9', B744: 'Boeing 747-400', B748: 'Boeing 747-8',
    B763: 'Boeing 767-300', B772: 'Boeing 777-200', B77L: 'Boeing 777-200LR', B77W: 'Boeing 777-300ER', B788: 'Boeing 787-8', B789: 'Boeing 787-9',
    B78X: 'Boeing 787-10', AT72: 'ATR 72', AT75: 'ATR 72-500', AT76: 'ATR 72-600', DH8D: 'Dash 8 Q400', E190: 'Embraer 190', E195: 'Embraer 195',
    C208: 'Cessna Caravan', B350: 'King Air 350', CL60: 'Challenger 600', GLF5: 'Gulfstream V', E55P: 'Phenom 300' };
  const FT = document.documentElement.lang === 'ta';
  const SAYC = FT ? { card: 'விமானம்', close: 'மூடு', climb: 'மேலே ஏறுகிறது', descend: 'கீழே இறங்குகிறது', level: 'சீரான உயரத்தில்', takeoff: 'புறப்படுகிறது',
      landing: 'தரையிறங்குகிறது', taxi: 'தரையில் நகர்கிறது', landed: 'தரையிறங்கியது', departing: 'புறப்படவிருக்கிறது', waiting: 'காத்திருக்கிறது', stopped: 'நிற்கிறது', parked: 'நிறுத்தப்பட்டுள்ளது', ft: 'அடி', kmh: 'கி.மீ/மணி',
      ago: m => `${m} நிமிடங்களுக்கு முன்பு இருந்தபடி`, more: 'adsb.fi-இல் மேலும்' }
    : { card: 'Flight', close: 'Close', climb: 'Climbing', descend: 'Descending', level: 'Cruising', takeoff: 'Taking off', landing: 'Landing',
      taxi: 'Taxiing', landed: 'Landed', departing: 'Departing', waiting: 'waiting', stopped: 'Stopped', parked: 'Parked', ft: 'ft', kmh: 'km/h', ago: m => `As it was ${m} minutes ago`, more: 'More on adsb.fi' };
  const feet = h => (Math.round(h * 3.281 / 100) * 100).toLocaleString('en-US') + ' ' + SAYC.ft;
  const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  document.head.appendChild(Object.assign(document.createElement('style'), { textContent: `
    #flight-card { position: fixed; z-index: 5; left: var(--gap); bottom: var(--gap); width: 288px; padding: 12px 14px 14px; border-radius: 16px; }
    body.strip-open #flight-card { bottom: calc(var(--gap) + 148px + 8px); } body.dock-open #flight-card { left: calc(var(--gap) + 324px + 8px); }
    .fc-h { display: flex; align-items: center; gap: 10px; } .fc-h h2 { flex: 1; margin: 0; font: 700 15px/1.25 var(--f-text); } .fc-h .icon-btn { flex: none; }
    .fc-n { flex: none; height: 28px; padding: 0 9px 0 8px; display: flex; align-items: center; gap: 7px; border-radius: 8px; background: var(--ink, #201e1c); color: var(--gold, #e9c46a);
      font: 700 14px/1 var(--f-text); font-variant-numeric: tabular-nums; outline: 1px solid var(--line); white-space: nowrap; }
    .fc-n i { width: 9px; height: 9px; border-radius: 50%; outline: 1px solid rgba(241,232,210,.7); }
    .fc-route { margin: 9px 0 0; font-size: 14px; line-height: 1.35; color: var(--cream); } .fc-route i { font-style: normal; font-size: 12px; color: var(--cream-2); }
    .fc-now { margin: 4px 0 0; font-size: 13.5px; color: var(--cream); font-variant-numeric: tabular-nums; }
    .fc-ac { margin: 3px 0 0; font-size: 12.5px; color: var(--cream-2); }
    .fc-note { margin: 10px 0 0; font-size: 12px; color: var(--cream-3); } .fc-note a { color: var(--cream-2); }
    html[lang="ta"] .fc-h h2 { font: 700 15px/1.35 var(--f-sign); } html[lang="ta"] .fc-now, html[lang="ta"] .fc-note { line-height: 1.5; }
    @media (max-width: 720px) { #flight-card { right: var(--gap); width: auto; bottom: calc(58px + env(safe-area-inset-bottom) + var(--gap)); }
      body.strip-open #flight-card { bottom: calc(57px + env(safe-area-inset-bottom) + 132px + 8px); } body.dock-open #flight-card { left: var(--gap); visibility: hidden; } }` }));
  document.body.insertAdjacentHTML('beforeend', `<aside id="flight-card" class="chip" aria-label="${SAYC.card}" aria-live="polite" hidden></aside>`);
  const card = document.getElementById('flight-card');
  card.addEventListener('click', e => { if (e.target.closest('[data-x]')) closeCard(); });
  function current() {                               // the chosen plane as the map shows it now: its track in this answer, where it is
    if (!D || !selHex) return null;
    let got = null;
    for (const T of D.ac) if (T.hex === selHex && where(T, sim.t, P3) && (!got || P3.live)) { got = { T, o: { ...P3 } }; if (P3.live) break; }
    return got;
  }
  function choose(T) {
    if (window.icBus) window.icBus.leave();
    selHex = T.hex; lastFound = NOW;
    const A = LIVERY[(T.cs || '').slice(0, 3)], R = T.route, c = current(), high = c && c.o.h > 6000;
    const route = R && (R[0] === 'MAA' || R[2] === 'MAA' || high) ? `<p class="fc-route"><span lang="en">${esc(R[1])}</span> <i>${esc(R[0])}</i> → <span lang="en">${esc(R[3])}</span> <i>${esc(R[2])}</i></p>` : '';
    const plane = [TYPES[T.type] || T.type, T.r].filter(Boolean).map(esc).join(' · ');
    card.innerHTML = `<div class="fc-h"><b class="fc-n"><i style="background:${rgb(T.tail, 1)}"></i>${esc(T.label[0] || T.cs)}</b><h2>${esc(A ? A[0] : SAYC.card)}</h2>
      <button class="icon-btn" type="button" data-x aria-label="${SAYC.close}">${ui && ui.icon ? ui.icon('x') : '×'}</button></div>${route}
      <p class="fc-now"></p>${plane ? `<p class="fc-ac" lang="en">${plane}</p>` : ''}
      <p class="fc-note">${SAYC.ago(Math.round((D && D.delay || 180) / 60))} · <a href="https://globe.adsb.fi/?icao=${encodeURIComponent(T.hex)}" target="_blank" rel="noopener">${SAYC.more}</a></p>`;
    card.hidden = false; painted = 0; paintNow();
  }
  function paintNow() {                              // what the plane is doing, once a second
    const c = current();
    if (!c) { if (NOW - lastFound > 8000) closeCard(); return; }
    lastFound = NOW;
    const o = c.o, kmh = Math.round(o.gs * 1.852) + ' ' + SAYC.kmh, was = {};
    const say = o.h >= 8 ? [o.vs > 1.5 ? SAYC.climb : o.vs < -1.5 ? SAYC.descend : SAYC.level, feet(o.h), kmh]
      : o.gs > 35 ? [where(c.T, sim.t - 20, was) && was.h >= 8 ? SAYC.landing : SAYC.takeoff, kmh]
      : !o.live ? [SAYC.parked] : (w => w ? [w === 'arr' ? SAYC.landed : SAYC.departing, o.gs > 1 ? kmh : w === 'arr' ? SAYC.stopped.toLowerCase() : SAYC.waiting]
        : [o.gs > 1 ? SAYC.taxi : SAYC.stopped, ...(o.gs > 1 ? [kmh] : [])])(way(c.T));
    const p = card.querySelector('.fc-now'); if (p) p.textContent = say.join(' · ');
  }
  function closeCard() { selHex = null; card.hidden = true; }
  function way(T) {                                  // a plane on the ground: 'arr' landed, 'dep' on its way out (the server says, from the whole flight)
    const R = T.route;
    return T.way || (R && R[0] === 'MAA' ? 'dep' : R && R[2] === 'MAA' ? 'arr' : '');
  }

  // ---------------------------------------------------------------- the city's main roads at night: bands of light along them, drawn
  // again only when the view or the dark changes (rl), and a lamp every 35 m along all but the smallest of them
  const STREETS = '/flights/streets.json?v=1', STREET = [255, 214, 150];
  const rl = document.createElement('canvas'), rx = rl.getContext('2d'), bl = document.createElement('canvas'), bx = bl.getContext('2d');
  let rlKey = '';
  function streets(j) {
    ST = j.lines.map(([lv, reach, p]) => {
      const b = [Infinity, Infinity, -Infinity, -Infinity], lamps = [], step = 35 * K * 1.12;   // ~35 m along a road in art px, whichever way it runs
      for (let i = 0; i < p.length; i += 2) { b[0] = Math.min(b[0], p[i]); b[1] = Math.min(b[1], p[i + 1]); b[2] = Math.max(b[2], p[i]); b[3] = Math.max(b[3], p[i + 1]); }
      if (lv > 1) for (let i = 2, need = step / 2; i < p.length; i += 2) {
        const dx = p[i] - p[i - 2], dy = p[i + 1] - p[i - 1], d = Math.hypot(dx, dy);
        for (; need <= d; need += step) lamps.push(p[i - 2] + dx * need / d, p[i - 1] + dy * need / d);
        need -= d;
      }
      const m = reach * K * 1.5; b[0] -= m; b[1] -= m; b[2] += m; b[3] += m;
      return { lv, reach, p, b, lamps };
    });
    rlKey = '';
  }
  function roads(cols, rows, ox, oy, s, N, tint) {
    const key = [cols, rows, ox, oy, s.toFixed(5), Math.round(N * 40)].join();
    if (key === rlKey) return; rlKey = key;
    for (const c of [rl, bl]) if (c.width !== cols || c.height !== rows) { c.width = cols; c.height = rows; }
    rx.clearRect(0, 0, cols, rows); rx.globalCompositeOperation = 'lighter';
    const xa = ox, ya = oy, xb = ox + cols / s, yb = oy + rows / s;
    bx.strokeStyle = `rgb(${tint.map((c, i) => Math.round((255 - c) * N * [0.24, 0.2, 0.12][i]))})`; bx.lineJoin = bx.lineCap = 'round';
    for (let i = 0; i < 3; i++) {
      bx.clearRect(0, 0, cols, rows);
      for (const L of ST) {
        if (i >= L.lv || L.b[2] < xa || L.b[0] > xb || L.b[3] < ya || L.b[1] > yb) continue;
        const p = L.p; bx.beginPath(); bx.moveTo((p[0] - ox) * s, (p[1] - oy) * s);
        for (let k = 2; k < p.length; k += 2) bx.lineTo((p[k] - ox) * s, (p[k + 1] - oy) * s);
        bx.lineWidth = Math.max(1, 2 * L.reach * (1 - 0.6 * i / L.lv) * K * s); bx.stroke();
      }
      rx.drawImage(bl, 0, 0);
    }
  }

  // ---------------------------------------------------------------- the server's answers: one each 30 s, asked for just after it is saved
  let on = false, raf = 0, timer = 0, off = 0, built = 0, again = 0, extras = null, asks = 0;
  const SKY_S = 600;                                 // s between weather asks while the planes are off: the airport reports every half hour
  const serverNow = () => Date.now() / 1000 + off;
  function dress(file) {                             // the airline's paint, the name on its label, and its own beat for its flashing lamps
    for (const T of file.ac) {
      const cs = T.cs = /^[A-Z0-9]{2,8}$/.test(T.cs || '') ? T.cs : '';   // '@@@@@@@@' is a callsign sent empty: none
      const A = LIVERY[cs.slice(0, 3)], num = cs.slice(3).replace(/^0+/, ''), p = A ? A[3] : {};
      T.tail = hex(A ? A[2] : '#7a808a'); T.lv = Object.fromEntries(Object.entries(p).map(([k2, c]) => [k2, hex(c)])); T.eng = T.lv.e || T.lv.w || WHITE;
      const short = A && /^\d+[A-Z]?$/.test(num) ? A[1] + ' ' + num : cs || T.r || '';   // no flight number: its registration
      T.label = [short, (A ? A[0] + ' ' : '') + short + (T.type ? ' · ' + T.type : '')];
      T.ph = parseInt((T.hex || '0').slice(-3), 16) % 130 / 100;
    }
  }
  function load() {
    clearTimeout(timer);
    const sent = Date.now() / 1000, planes = on, n = ++asks;
    fetch(planes ? SRC : SRC + '?sky=1', { cache: 'no-store' }).then(r => r.ok ? r.json() : Promise.reject(new Error(String(r.status)))).then(({ served, answer: a }) => {
      off = served - (sent + Date.now() / 1000) / 2;   // the server's clock, from half way through the round trip
      if (a.wx && a.wx.length) { WX = { obs: a.wx }; try { localStorage.setItem('ic-wx', JSON.stringify(a.wx)); } catch {} }   // the weather reports: from any answer, however old; kept for the next visit
      if (n !== asks) return;                          // asked again meanwhile (the tool, the page shown again): that ask goes on
      if (!planes) { timer = setTimeout(load, SKY_S * 1000); return; }
      const every = a.every || 60, fresh = a.built > 0 && served - a.built < every + 25;
      if (fresh && a.built !== built) { dress(a); prep(a); D = a; built = a.built; again = 0; }
      let wait = fresh ? a.built + every + 3 + 3 * Math.random() - serverNow() : 10;   // the next is saved every `every` s from this one
      if (fresh && wait < 2) wait = Math.min(10, 3 + 2 * again++);                   // it is late: ask again soon
      if (!fresh && !D) waiting(true); else waiting(false);
      timer = setTimeout(load, Math.max(2, wait) * 1000);
    }).catch(() => { if (n === asks) timer = setTimeout(load, planes ? 15000 : 60000); });
  }
  let told = false;
  function waiting(w) {                              // the server only saves every half hour while nobody watches: the first minute is spent waking it
    if (w && !told && ui && ui.toast) { told = true; ui.toast(TA ? 'நேரடி விமானங்கள் தொடங்குகின்றன, ஒரு நிமிடம்' : 'Live flights are starting, about a minute'); }
  }
  function show(yes) {
    on = yes; cv.hidden = !yes; pace = 0; wake();   // the next frame draws at once
    if (!yes) { closeCard(); load(); return; }       // the sky goes on at its own pace
    if (!extras) extras = fetch(OCC + '.json').then(r => r.json()).then(p => new Promise(ok => { const img = new Image(); img.onload = () => { occ = { img, x: p.x, y: p.y }; ok(); }; img.onerror = ok; img.src = OCC + '.png'; })).catch(() => { extras = null; });
    told = false; load();
    const V = view(), cx = V.x0 + V.cw / V.z / 2, cy = V.y0 + V.ch / V.z / 2;   // the planes are at the airport: go there, unless the view is on it already
    if (ui && ui.fly && (cx < AIRPORT[0] || cx > AIRPORT[2] || cy < AIRPORT[1] || cy > AIRPORT[3] || V.cw / V.z > 40000)) ui.fly(TERMINALS[0] / 2, TERMINALS[1] / 2, 2 * v.container.clientWidth / TERMINALS[2]);
  }
  const AIRPORT = [169500, 227800, 206500, 249800];  // art px: the field, from its lamps
  const TERMINALS = [198500, 244300, 9500];          // art px: where Flights opens, the terminals with their aprons and the metro station, and how wide (rc, 10 Dec 2026)
  document.addEventListener('visibilitychange', () => { if (document.hidden) clearTimeout(timer); else load(); });   // a hidden page asks nothing, so the server can go back to sleep
  try { const k = JSON.parse(localStorage.getItem('ic-wx')); if (!WX && k && k.length && Date.now() / 1000 - k[k.length - 1][0] < 3 * 3600) WX = { obs: k }; } catch {}   // the last visit's reports, under 3 hours old: the weather from the first picture
  const settled = () => firstIn || (firstIn = performance.now() > 6000 || [...Array(v.world.getItemCount()).keys()].some(i => { const it = v.world.getItemAt(i); return it.getOpacity() > 0 && it.getFullyLoaded(); }));   // the first view's tiles are in: the lamps' files wait for them
  cv.hidden = true; for (const c of [nt, tp, air]) { c.style.opacity = 0; c.style.transition = 'opacity .4s'; }
  load(); wake();                                    // the sky from the start; the planes wait for the tool
  window.icFlights = { toggle() { show(!on); return on; }, get on() { return on; },
    click(p) {                                       // viewer.js: did this click land on a plane, or its label?
      if (!on || !HIT) return false;
      let T = (HIT.labels.find(L => p.x >= L.b[0] && p.x <= L.b[2] && p.y >= L.b[1] && p.y <= L.b[3]) || {}).T, bd = Infinity;
      if (!T) for (const P of HIT.planes) { const d = Math.hypot(p.x - P.X, p.y - P.Y); if (d < P.R && d < bd) { T = P.T; bd = d; } }
      if (!T) { if (selHex) closeCard(); return false; }
      choose(T); return true;
    },
    leave() { if (!selHex) return false; closeCard(); return true; },
    get hit() { return HIT; },                       // tests: where the planes and their labels are on the screen
    sim, get data() { return D; }, where, light, weather, air: AIR };
})();
