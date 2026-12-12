/* Canvas visuals: the check page's signal lens, the cohort page's flow and timeline, and the footer seal.
   Drawing only: nothing is fetched or sent. Motion stops off screen, in a hidden tab and under reduced motion. */
'use strict';
(() => {
  const still = Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const style = getComputedStyle(document.documentElement);
  const rgb = name => {
    const hex = style.getPropertyValue(name).trim().replace('#', '');
    const full = hex.length === 3 ? hex.split('').map(c => c + c).join('') : hex;
    const n = parseInt(full || '888888', 16);
    return [n >> 16 & 255, n >> 8 & 255, n & 255];
  };
  const C = {ink: rgb('--ink'), ink2: rgb('--ink-2'), ink3: rgb('--ink-3'), line: rgb('--line'), line2: rgb('--line-2'),
    moon: rgb('--moon'), dusk: rgb('--dusk'), blue: rgb('--blue'), green: rgb('--green'), bg: rgb('--bg'), card: rgb('--card')};
  const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${Math.max(0, Math.min(1, a))})`;
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  const ease = (from, to, dt, rate = 5) => from + (to - from) * (1 - Math.exp(-dt * rate));
  const smooth = u => u * u * (3 - 2 * u);
  const MONO = "'Geist Mono',ui-monospace,monospace", SANS = "'Geist',system-ui,sans-serif";

  // A canvas kept at its CSS size times the device pixel ratio; draw(ctx, w, h, seconds, dt) works in CSS pixels.
  function surface(canvas, draw) {
    const ctx = canvas.getContext('2d');
    let w = 0, h = 0, raf = 0, last = 0, seen = true;
    function size() {
      const box = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = box.width; h = box.height;
      canvas.width = Math.max(1, Math.round(w * dpr)); canvas.height = Math.max(1, Math.round(h * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    function frame(now) {
      raf = 0;
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0.016; last = now;
      if (w && h) { ctx.clearRect(0, 0, w, h); draw(ctx, w, h, now / 1000, still ? 10 : dt); }
      if (!still && seen && !document.hidden) raf = requestAnimationFrame(frame);
      else last = 0;
    }
    const wake = () => { if (!raf) raf = requestAnimationFrame(frame); };
    size();
    if ('ResizeObserver' in window) new ResizeObserver(() => { size(); wake(); }).observe(canvas);
    else window.addEventListener('resize', () => { size(); wake(); });
    if ('IntersectionObserver' in window) new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; if (seen) wake(); }).observe(canvas);
    document.addEventListener('visibilitychange', wake);
    wake();
    return {wake};
  }

  /* ---- Signal lens (check page) ---- */
  const LENS = {
    idle: {label: 'Idle', tone: 'ink', color: C.ink3, speed: 0.55, sweep: 1, pulse: 0, wave: 0, lock: 0, twin: 0, calm: 0},
    scanning: {label: 'Reading', tone: 'blue', color: C.blue, speed: 2.6, sweep: 1, pulse: 1, wave: 0, lock: 0, twin: 0, calm: 0},
    lookalike: {label: 'Lookalike', tone: 'moon', color: C.moon, speed: 0.35, sweep: 0.35, pulse: 0, wave: 1, lock: 1, twin: 0, calm: 0},
    ticker_share: {label: 'Ticker share', tone: 'dusk', color: C.dusk, speed: 0.35, sweep: 0.35, pulse: 0, wave: 0.55, lock: 1, twin: 1, calm: 0},
    // A close name with another ticker: the ticker share's colour without its twin mark, and never called a ticker share
    // (the census tiers turn on the exact ticker).
    near: {label: 'Near match', tone: 'dusk', color: C.dusk, speed: 0.35, sweep: 0.35, pulse: 0, wave: 0.55, lock: 1, twin: 0, calm: 0},
    clean: {label: 'Listed or no match', tone: 'green', color: C.green, speed: 0.12, sweep: 0, pulse: 0, wave: 0, lock: 0, twin: 0, calm: 1},
    // Same ticker, set aside by a census rule (trending, wrapped, hand label, linked coin id): not a copy, not confirmed.
    set_aside: {label: 'Set aside', tone: 'ink', color: C.ink3, speed: 0.12, sweep: 0, pulse: 0, wave: 0, lock: 0, twin: 0, calm: 1}
  };
  LENS.copy = LENS.lookalike;
  const KEYS = ['speed', 'sweep', 'pulse', 'wave', 'lock', 'twin', 'calm'];
  function lens(canvas) {
    let target = LENS.idle, state = 'idle';
    const now = {...LENS.idle, color: [...LENS.idle.color]};
    let angle = -Math.PI / 2, spin = 0;
    // Fixed blips: a scatter of tokens the sweep lights as it passes.
    const blips = Array.from({length: 22}, (_, i) => {
      const r = Math.sin(i * 12.9898) * 43758.5453;
      return {a: (i * 2.399963) % (Math.PI * 2), d: 0.18 + 0.78 * (r - Math.floor(r))};
    });
    const card = document.getElementById('verdict'), chip = document.getElementById('lens-state'),
      note = document.getElementById('lens-note'), title = document.getElementById('verdict-state');
    const view = surface(canvas, (ctx, w, h, t, dt) => {
      for (const key of KEYS) now[key] = ease(now[key], target[key], dt, key === 'speed' ? 3 : 4);
      now.color = mix(now.color, target.color, 1 - Math.exp(-dt * 4));
      angle += dt * now.speed; spin += dt * 0.06;
      const cx = w / 2, cy = h / 2, R = Math.min(w, h) * 0.36, col = now.color;
      // Ground glow in the state colour.
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 1.5);
      glow.addColorStop(0, rgba(col, 0.11)); glow.addColorStop(1, rgba(col, 0));
      ctx.fillStyle = glow; ctx.fillRect(0, 0, w, h);
      // Rings and crosshair.
      ctx.lineWidth = 1;
      for (const k of [0.33, 0.66, 1]) { ctx.strokeStyle = rgba(C.line2, k === 1 ? 0.9 : 0.55); ctx.beginPath(); ctx.arc(cx, cy, R * k, 0, Math.PI * 2); ctx.stroke(); }
      ctx.strokeStyle = rgba(C.line2, 0.4); ctx.setLineDash([2, 5]);
      ctx.beginPath(); ctx.moveTo(cx - R * 1.18, cy); ctx.lineTo(cx + R * 1.18, cy); ctx.moveTo(cx, cy - R * 1.18); ctx.lineTo(cx, cy + R * 1.18); ctx.stroke();
      ctx.setLineDash([]);
      // Orbital ticks: a slow outer dial, brighter where the sweep is.
      for (let i = 0; i < 96; i++) {
        const a = spin + i / 96 * Math.PI * 2, near = Math.cos(a - angle) * 0.5 + 0.5, long = i % 8 === 0;
        const r0 = R * 1.08, r1 = R * (long ? 1.17 : 1.12);
        ctx.strokeStyle = rgba(mix(C.ink3, col, near * now.sweep), 0.25 + near ** 6 * 0.7 * now.sweep + (long ? 0.15 : 0));
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0); ctx.lineTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); ctx.stroke();
      }
      // Sweep: a fading wedge behind a bright leading edge.
      if (now.sweep > 0.01) {
        for (let i = 0; i < 28; i++) {
          const a0 = angle - (i + 1) * 0.045, a1 = angle - i * 0.045;
          ctx.fillStyle = rgba(col, 0.2 * (1 - i / 28) ** 2 * now.sweep);
          ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, a0, a1); ctx.closePath(); ctx.fill();
        }
        ctx.strokeStyle = rgba(col, 0.85 * now.sweep); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(angle) * R, cy + Math.sin(angle) * R); ctx.stroke();
      }
      // Blips light up just after the sweep passes them.
      for (const b of blips) {
        const behind = ((angle - b.a) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
        const lit = Math.max(0, 1 - behind / 2.4) * now.sweep;
        ctx.fillStyle = rgba(mix(C.ink3, col, lit), 0.18 + lit * 0.8);
        ctx.beginPath(); ctx.arc(cx + Math.cos(b.a) * R * b.d, cy + Math.sin(b.a) * R * b.d, 1.4 + lit * 1.4, 0, Math.PI * 2); ctx.fill();
      }
      // Scanning: pulses leave the centre.
      if (now.pulse > 0.01) for (let k = 0; k < 3; k++) {
        const f = (t * 0.9 + k / 3) % 1;
        ctx.strokeStyle = rgba(col, (1 - f) * 0.6 * now.pulse); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(cx, cy, R * f, 0, Math.PI * 2); ctx.stroke();
      }
      // A copy: the middle ring turns into a waveform.
      if (now.wave > 0.01) {
        ctx.strokeStyle = rgba(col, 0.85 * Math.min(1, now.wave * 1.4)); ctx.lineWidth = 1.5; ctx.beginPath();
        for (let i = 0; i <= 180; i++) {
          const a = i / 180 * Math.PI * 2;
          const r = R * (0.66 + now.wave * (0.055 * Math.sin(a * 7 + t * 2.2) + 0.025 * Math.sin(a * 13 - t * 3.1)));
          i ? ctx.lineTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r) : ctx.moveTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r);
        }
        ctx.closePath(); ctx.stroke();
      }
      // Node lock: brackets close on the match; a ticker share locks two nodes that share one ticker.
      const node = (a, d, label) => {
        const x = cx + Math.cos(a) * R * d, y = cy + Math.sin(a) * R * d, s = 9 + (1 - now.lock) * 40 + Math.sin(t * 3) * 1.5 * now.lock;
        ctx.strokeStyle = rgba(col, now.lock * 0.5); ctx.setLineDash([3, 4]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(x, y); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = rgba(col, now.lock); ctx.beginPath(); ctx.arc(x, y, 3.5, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = rgba(col, now.lock * 0.18); ctx.beginPath(); ctx.arc(x, y, 9 + Math.sin(t * 2) * 2, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = rgba(col, now.lock); ctx.lineWidth = 1.5; ctx.beginPath();
        for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
          ctx.moveTo(x + sx * s, y + sy * (s - 5)); ctx.lineTo(x + sx * s, y + sy * s); ctx.lineTo(x + sx * (s - 5), y + sy * s);
        }
        ctx.stroke();
        if (label && now.lock > 0.6) {
          ctx.font = `500 11px ${MONO}`; ctx.fillStyle = rgba(col, now.lock); ctx.textAlign = 'left';
          ctx.fillText(label, x + s + 6, y + 4);
        }
        return [x, y];
      };
      if (now.lock > 0.01) {
        const a = node(-0.72, 0.62, target.lock ? target.mark : '');
        if (now.twin > 0.01) {
          const b = node(2.35, 0.5, '');
          ctx.strokeStyle = rgba(C.dusk, now.twin * 0.7); ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.quadraticCurveTo(cx, cy - R * 0.2, b[0], b[1]); ctx.stroke();
        }
      }
      // Clean: one steady ring that breathes.
      if (now.calm > 0.01) {
        ctx.strokeStyle = rgba(col, now.calm * (0.75 + 0.15 * Math.sin(t * 1.4))); ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(cx, cy, R * 0.5, 0, Math.PI * 2); ctx.stroke();
        ctx.strokeStyle = rgba(col, now.calm * 0.22); ctx.lineWidth = 8;
        ctx.beginPath(); ctx.arc(cx, cy, R * 0.5, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.fillStyle = rgba(mix(C.ink2, col, 0.6), 0.95); ctx.beginPath(); ctx.arc(cx, cy, 2.5, 0, Math.PI * 2); ctx.fill();
    });
    function set(next, text) {
      const config = LENS[next] || LENS.idle;
      state = LENS[next] ? next : 'idle';
      target = {...config, mark: (String(text || '').match(/\$\S+/) || [''])[0].replace(/[,.]$/, '')};
      if (still) { for (const key of KEYS) now[key] = config[key]; now.color = [...config.color]; }
      if (card) { card.dataset.state = state; card.dataset.tone = config.tone; }
      if (chip) { chip.textContent = config.label; chip.dataset.state = state; chip.dataset.tone = config.tone; }
      if (note) note.textContent = text || (state === 'idle' ? 'Sweeping, waiting for a mint' : config.label);
      if (title) title.textContent = state === 'idle' ? (text ? 'No answer yet' : 'Waiting for a mint') : state === 'scanning' ? 'Reading' : config.label;
      canvas.setAttribute('aria-label', `Signal lens, ${config.label.toLowerCase()}${text ? `: ${text}` : ''}`);
      view.wake();
    }
    window.CensusLens = {set, get state() { return state; }};
    const early = window.CensusLensState;
    if (early) set(early.state, early.note);
  }

  /* ---- Cohort flow and sightings timeline (cohort page) ---- */
  function cohort(canvas, data) {
    const from = Date.parse(data.from), to = Date.parse(data.to), asOf = Date.parse(data.as_of);
    // The timeline runs from the window opening through the report cut, so feed rows enrolled after the launch window
    // closes (each daily feed lists the day before) stay on the axis; the window's close is marked on it.
    const hours = Math.ceil((Math.max(to, asOf) - from) / 3600e3), nowHour = (asOf - from) / 3600e3, dueHour = data.due_hours;
    const endHour = (to - from) / 3600e3;
    // id: the mint's number (a mint seen live and through the feed is two sightings with one 48-hour outcome); a row
    // without one counts as its own mint.
    const rows = data.s.map(([minute, feed, links, agree, read, id], i) => ({hour: Math.floor(minute / 60), feed, links, agree, read,
      id: id ?? `row${i}`}));
    const FILTERS = {all: () => true, live: r => !r.feed, feed: r => r.feed === 1, links: r => r.links === 1};
    const NAMES = {all: 'all sightings', live: 'live sightings', feed: 'feed rows', links: 'sightings that list the coin’s own links'};
    const readout = document.getElementById('flow-readout');
    let filter = 'all', hover = null, grow = still ? 1 : 0;
    const shown = {};  // eased node sizes
    const day = ms => new Date(ms).toUTCString().slice(5, 11).replace(/^0/, '');
    function model() {
      const list = rows.filter(FILTERS[filter]), count = f => list.filter(f).length;
      const nodes = [
        {id: 'live', col: 0, label: 'Live sightings', tag: 'Live', color: C.blue, n: count(r => !r.feed)},
        {id: 'feed', col: 0, label: 'Feed enrolled', tag: 'Feed', color: C.dusk, n: count(r => r.feed)},
        {id: 'agree', col: 1, label: 'Registry agreed', tag: 'Agreed', color: C.green, n: count(r => r.agree)},
        {id: 'open', col: 1, label: 'Not confirmed yet', tag: 'Not yet', color: C.ink3, n: count(r => !r.agree)},
        {id: 'read', col: 2, label: '48 h outcome measured', tag: 'Measured', color: C.moon, n: count(r => r.read)},
        {id: 'due', col: 2, label: '48 h outcome not measured', tag: 'Not measured', color: C.line2, n: count(r => !r.read)}];
      const links = [];
      for (const [a, b, test] of [['live', 'agree', r => !r.feed && r.agree], ['live', 'open', r => !r.feed && !r.agree],
        ['feed', 'agree', r => r.feed && r.agree], ['feed', 'open', r => r.feed && !r.agree],
        ['agree', 'read', r => r.agree && r.read], ['agree', 'due', r => r.agree && !r.read],
        ['open', 'read', r => !r.agree && r.read], ['open', 'due', r => !r.agree && !r.read]]) {
        const n = count(test); if (n) links.push({a, b, n});
      }
      const bins = Array.from({length: hours}, () => [0, 0]);
      for (const r of list) if (r.hour >= 0 && r.hour < hours) bins[r.hour][r.feed] += 1;
      return {list, nodes, links, bins};
    }
    let m = model();
    const hits = [];
    function say(text) { if (readout && readout.textContent !== text) readout.textContent = text; }
    // 48-hour outcomes are one per mint: their fractions count the distinct mints in the shown sightings.
    const mints = list => new Set(list.map(r => r.id)).size;
    function summary() {
      const n = id => m.nodes.find(x => x.id === id).n;
      return `${NAMES[filter][0].toUpperCase()}${NAMES[filter].slice(1)}: ${m.list.length} · ${n('agree')} where the live read and the feed agree · ` +
        `48-hour outcomes measured for ${mints(m.list.filter(r => r.read))} of ${mints(m.list)} mints by the report cut (${day(asOf)}); first due ${day(from + dueHour * 3600e3)}.`;
    }
    const view = surface(canvas, (ctx, w, h, t, dt) => {
      grow = ease(grow, 1, dt, 3);
      hits.length = 0;
      const narrow = w < 560, pad = narrow ? 14 : 24, top = 46, flowH = Math.round(h * (narrow ? 0.56 : 0.6)) - top;
      const nodeW = 8, cols = [pad, w / 2 - nodeW / 2, w - pad - nodeW], total = Math.max(1, m.list.length);
      // Column heads.
      ctx.font = `400 10px ${MONO}`; ctx.fillStyle = rgba(C.ink3, 1);
      [['SEEN', 'left'], ['AGREED', 'center'], ['48 H OUTCOME', 'right']].forEach(([text, align], i) => {
        ctx.textAlign = align; ctx.fillText(text, i === 0 ? cols[0] : i === 1 ? w / 2 : cols[2] + nodeW, 24);
      });
      // Node boxes: height by count (eased), at least 3 px, and each keeps room for its two label lines.
      const place = {}, LABEL = 40;
      for (let col = 0; col < 3; col++) {
        const nodes = m.nodes.filter(x => x.col === col), gap = 18, free = flowH - gap * (nodes.length - 1);
        for (const node of nodes) shown[node.id] = ease(shown[node.id] ?? 0, node.n, dt, 5);
        let k = free / total;
        for (let pass = 0; pass < 3; pass++) {
          const big = nodes.filter(x => shown[x.id] * k >= LABEL), sum = big.reduce((s, x) => s + shown[x.id], 0);
          if (sum) k = Math.min(k, (free - (nodes.length - big.length) * LABEL) / sum);
        }
        let y = top;
        for (const node of nodes) {
          const hgt = Math.max(3, shown[node.id] * k * grow);
          place[node.id] = {x: cols[col], y, h: hgt, used0: 0, used1: 0, node};
          y += Math.max(hgt, LABEL) + gap;
        }
      }
      // Ribbons between columns, with particles riding them.
      const band = (x0, y0, h0, x1, y1, h1, u) => { const s = smooth(u); return [y0 + (y1 - y0) * s, h0 + (h1 - h0) * s]; };
      for (const link of m.links) {
        const A = place[link.a], B = place[link.b];
        const h0 = A.h * (link.n / Math.max(1, A.node.n)), h1 = B.h * (link.n / Math.max(1, B.node.n));
        const y0 = A.y + A.used1, y1 = B.y + B.used0; A.used1 += h0; B.used0 += h1;
        const x0 = A.x + nodeW, x1 = B.x, on = hover && hover.link === link;
        const color = A.node.col === 0 ? A.node.color : B.node.color;
        ctx.fillStyle = rgba(color, on ? 0.5 : hover ? 0.12 : 0.24);
        ctx.beginPath();
        for (let i = 0; i <= 24; i++) { const u = i / 24, [y] = band(x0, y0, h0, x1, y1, h1, u); i ? ctx.lineTo(x0 + (x1 - x0) * u, y) : ctx.moveTo(x0, y); }
        for (let i = 24; i >= 0; i--) { const u = i / 24, [y, hh] = band(x0, y0, h0, x1, y1, h1, u); ctx.lineTo(x0 + (x1 - x0) * u, y + hh); }
        ctx.closePath(); ctx.fill();
        hits.push({kind: 'link', link, x0, x1, test: (x, y) => { if (x < x0 || x > x1) return false; const [by, bh] = band(x0, y0, h0, x1, y1, h1, (x - x0) / (x1 - x0)); return y >= by - 2 && y <= by + bh + 2; }});
        const dots = still ? 0 : Math.min(16, 2 + Math.ceil(Math.sqrt(link.n)));
        for (let i = 0; i < dots; i++) {
          const u = (t * 0.16 + i / dots + link.n * 0.013) % 1, lane = ((i * 0.618034) % 1) * 0.8 + 0.1;
          const [y, hh] = band(x0, y0, h0, x1, y1, h1, u);
          ctx.fillStyle = rgba(mix(color, C.ink, 0.35), 0.85 * Math.sin(u * Math.PI));
          ctx.beginPath(); ctx.arc(x0 + (x1 - x0) * u, y + hh * lane, 1.6, 0, Math.PI * 2); ctx.fill();
        }
      }
      // Nodes and their labels.
      for (const id in place) {
        const {x, y, h: hgt, node} = place[id], on = hover && hover.node === node;
        ctx.fillStyle = rgba(node.color, on ? 1 : 0.9); ctx.fillRect(x, y, nodeW, hgt);
        const align = node.col === 2 ? 'right' : 'left', lx = node.col === 2 ? x - 10 : x + nodeW + 10;
        ctx.textAlign = align;
        ctx.font = `500 ${narrow ? 15 : 18}px ${SANS}`; ctx.fillStyle = rgba(C.ink, 1);
        ctx.fillText(String(node.n), lx, y + 16);
        ctx.font = `400 ${narrow ? 11 : 12}px ${SANS}`; ctx.fillStyle = rgba(C.ink2, 1);
        ctx.fillText(narrow ? node.tag : node.label, lx, y + 32);
        hits.push({kind: 'node', node, test: (px, py) => px >= Math.min(x, lx - 120) && px <= Math.max(x + nodeW, lx + 120) && py >= y - 4 && py <= y + Math.max(hgt, 36)});
      }
      // Timeline: sightings per hour across the window, live and feed stacked; now and first-due marks.
      const tTop = top + flowH + 46, tBase = h - 28, tH = tBase - tTop, tx = i => pad + (w - pad * 2) * i / hours;
      const peak = Math.max(4, ...m.bins.map(b => b[0] + b[1]));
      ctx.font = `400 10px ${MONO}`; ctx.fillStyle = rgba(C.ink3, 1); ctx.textAlign = 'left';
      ctx.fillText(`SIGHTINGS PER HOUR · PEAK ${Math.max(...m.bins.map(b => b[0] + b[1]))}`, pad, tTop - 16);
      ctx.strokeStyle = rgba(C.line2, 1); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad, tBase + 0.5); ctx.lineTo(w - pad, tBase + 0.5); ctx.stroke();
      const bw = Math.max(1, (w - pad * 2) / hours - (narrow ? 1 : 2));
      m.bins.forEach(([live, fed], i) => {
        const x = tx(i), on = hover && hover.bin === i, future = i >= nowHour;
        if (future) { ctx.fillStyle = rgba(C.line, 0.7); ctx.fillRect(x, tBase - 2, bw, 2); }
        const hl = tH * live / peak * grow, hf = tH * fed / peak * grow;
        ctx.fillStyle = rgba(C.blue, on ? 1 : 0.8); ctx.fillRect(x, tBase - hl, bw, hl);
        ctx.fillStyle = rgba(C.dusk, on ? 1 : 0.85); ctx.fillRect(x, tBase - hl - hf, bw, hf);
        hits.push({kind: 'bin', bin: i, test: (px, py) => px >= x && px < x + bw + 2 && py >= tTop - 8 && py <= tBase + 4});
      });
      // line: the label's row, so a mark close to another keeps its label clear of it.
      const mark = (hour, color, text, dash, line = 0) => {
        if (hour < 0 || hour > hours) return;
        const x = Math.round(tx(hour)) + 0.5;
        ctx.strokeStyle = rgba(color, 0.9); ctx.setLineDash(dash); ctx.beginPath(); ctx.moveTo(x, tTop - 4); ctx.lineTo(x, tBase); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = rgba(color, 1); ctx.textAlign = x > w - 120 ? 'right' : 'left';
        ctx.fillText(text, x + (x > w - 120 ? -6 : 6), tTop + 6 + line * 13);
      };
      // The report's own time, not the reader's: the page shows the cohort as the report saw it.
      // One label row each: on a narrow screen the three marks sit within a label's width of each other.
      mark(dueHour, C.moon, 'FIRST 48 H DUE', [3, 4], 0);
      if (endHour < nowHour) mark(endHour, C.ink3, 'LAUNCH WINDOW CLOSES', [1, 3], 1);
      mark(nowHour, C.ink2, `REPORT CUT ${day(asOf).toUpperCase()}`, [], 2);
      ctx.fillStyle = rgba(C.ink3, 1);
      for (let d = 0; d * 24 < hours; d++) { ctx.textAlign = 'left'; ctx.fillText(day(from + d * 86400e3).toUpperCase(), tx(d * 24), tBase + 18); }
    });
    canvas.addEventListener('pointermove', event => {
      const box = canvas.getBoundingClientRect(), x = event.clientX - box.left, y = event.clientY - box.top;
      const hit = hits.find(item => item.kind === 'bin' && item.test(x, y)) || hits.find(item => item.kind === 'link' && item.test(x, y))
        || hits.find(item => item.kind === 'node' && item.test(x, y));
      hover = hit || null;
      if (!hit) say(summary());
      else if (hit.kind === 'bin') {
        const [live, fed] = m.bins[hit.bin], start = from + hit.bin * 3600e3;
        say(`${day(start)} ${new Date(start).toISOString().slice(11, 13)}:00–${new Date(start + 3600e3).toISOString().slice(11, 13)}:00 UTC · ` +
          (hit.bin >= nowHour ? 'after the report cut' : `${live} live, ${fed} feed`) + (hit.bin >= endHour && hit.bin < nowHour ? ' · after the launch window closed' : ''));
      } else if (hit.kind === 'link') {
        const a = m.nodes.find(n => n.id === hit.link.a), b = m.nodes.find(n => n.id === hit.link.b);
        say(`${a.label} → ${b.label.toLowerCase()} · ${hit.link.n} of ${m.list.length} sightings`);
      } else if (hit.node.col === 2) {
        // An outcome node is sized by sightings; its fraction is of mints.
        const mine = m.list.filter(r => (hit.node.id === 'read') === Boolean(r.read));
        say(`${hit.node.label} · ${mints(mine)} of ${mints(m.list)} mints (${hit.node.n} sightings)`);
      } else say(`${hit.node.label} · ${hit.node.n} of ${m.list.length} sightings`);
      view.wake();
    });
    canvas.addEventListener('pointerleave', () => { hover = null; say(summary()); view.wake(); });
    for (const button of document.querySelectorAll('[data-filter]')) button.addEventListener('click', () => {
      filter = button.dataset.filter; m = model(); hover = null;
      for (const other of document.querySelectorAll('[data-filter]')) other.setAttribute('aria-pressed', String(other === button));
      say(summary()); view.wake();
    });
    say(summary());
  }

  /* ---- Footer seal: an eye in a lens on a coin, in ASCII, turning; press to scatter it ---- */
  function seal(button) {
    const pre = button.querySelector('pre');
    const COLS = 46, ROWS = 26, SHADE = ' .,:;-=+*%#@';
    const points = [];
    // Coin faces (front: an eye in a lens; back: concentric lens rings), rim, and a raised edge ring.
    for (let r = 0; r <= 1.0001; r += 0.03) for (let i = 0; i < 140; i++) {
      const a = i / 140 * Math.PI * 2, x = Math.cos(a) * r, y = Math.sin(a) * r;
      const eye = Math.abs(y) < 0.42 * (1 - x * x) ** 0.8, iris = Math.hypot(x, y), front = (eye && iris > 0.16 && iris < 0.3) || Math.abs(Math.abs(y) - 0.42 * (1 - x * x) ** 0.8) < 0.045 || iris < 0.08 || Math.abs(r - 0.86) < 0.03;
      const back = Math.abs(r - 0.3) < 0.03 || Math.abs(r - 0.58) < 0.03 || Math.abs(r - 0.86) < 0.03 || (Math.abs(x) < 0.03 && r < 0.86) || (Math.abs(y) < 0.03 && r < 0.86);
      points.push({p: [x, y, 0.14], n: [0, 0, 1], mark: front}, {p: [x, y, -0.14], n: [0, 0, -1], mark: back});
    }
    for (let i = 0; i < 160; i++) for (let z = -0.14; z <= 0.1401; z += 0.035) {
      const a = i / 160 * Math.PI * 2;
      points.push({p: [Math.cos(a), Math.sin(a), z], n: [Math.cos(a), Math.sin(a), 0], mark: false});
    }
    for (const [index, point] of points.entries()) {
      const s = Math.sin(index * 78.233) * 43758.5453;
      const j = s - Math.floor(s);
      point.v = [point.p[0] + (j - 0.5) * 0.6, point.p[1] + (((j * 7) % 1) - 0.5) * 0.6, point.p[2] + (((j * 13) % 1) - 0.5) * 1.6];
    }
    let spin = 0.6, burst = -1, raf = 0, last = 0, seen = true;
    function render(dt) {
      spin += dt * 0.7;
      let k = 0;
      if (burst >= 0) { burst += dt; const u = burst / 1.8; k = u >= 1 ? 0 : Math.sin(u * Math.PI) ** 1.4 * 2.4; if (u >= 1) burst = -1; }
      const cy = Math.cos(spin), sy = Math.sin(spin), cx = Math.cos(0.42), sx = Math.sin(0.42);
      const out = Array.from({length: ROWS}, () => Array(COLS).fill(' ')), depth = Array.from({length: ROWS}, () => Array(COLS).fill(-9));
      const light = [-0.45, -0.55, 0.7];
      for (const {p, n, mark, v} of points) {
        const q = [p[0] + v[0] * k, p[1] + v[1] * k, p[2] + v[2] * k];
        // Turn about Y, tilt about X.
        let x = q[0] * cy + q[2] * sy, z = -q[0] * sy + q[2] * cy, y = q[1] * cx - z * sx; z = q[1] * sx + z * cx;
        let nx = n[0] * cy + n[2] * sy, nz = -n[0] * sy + n[2] * cy; const ny = n[1] * cx - nz * sx; nz = n[1] * sx + nz * cx;
        // Camera 5 units back; a glyph is about 0.6 as wide as a line is tall.
        const ooz = 1 / (z + 5), col = Math.round(COLS / 2 + x * ooz * 5 * COLS * 0.36), row = Math.round(ROWS / 2 + y * ooz * 5 * COLS * 0.36 * 0.6);
        if (col < 0 || col >= COLS || row < 0 || row >= ROWS || ooz <= depth[row][col]) continue;
        depth[row][col] = ooz;
        const lum = Math.max(0, nx * light[0] + ny * light[1] + nz * light[2]);
        const level = mark ? SHADE.length - 1 - Math.round((1 - lum) * 2) : 2 + Math.round(lum * (SHADE.length - 6));
        out[row][col] = SHADE[Math.max(1, Math.min(SHADE.length - 1, level))];
      }
      pre.textContent = out.map(line => line.join('')).join('\n');
    }
    function frame(now) {
      raf = 0;
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0.016; last = now;
      render(dt);
      if (!still && seen && !document.hidden) raf = requestAnimationFrame(frame); else last = 0;
    }
    const wake = () => { if (!raf) raf = requestAnimationFrame(frame); };
    button.hidden = false;
    render(0);
    if (!still) {
      if ('IntersectionObserver' in window) new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; if (seen) wake(); }).observe(button);
      document.addEventListener('visibilitychange', wake);
      wake();
    }
    button.addEventListener('click', () => {
      if (still) { spin += 0.8; render(0); return; }
      if (burst < 0) burst = 0;
      wake();
    });
  }

  // A link to a folded drawer opens it (the cohort page's #missing and #feed).
  function openTarget() {
    const id = decodeURIComponent((window.location.hash || '').slice(1));
    const target = id && document.getElementById(id);
    if (target && target.tagName === 'DETAILS') target.open = true;
  }
  window.addEventListener('hashchange', openTarget);
  openTarget();

  const lensCanvas = document.getElementById('lens');
  if (lensCanvas && lensCanvas.getContext) lens(lensCanvas);
  // The report is fixed at its cut; the reader's clock is later. Count the outcomes the report has not read that are
  // past 48 hours now (data.due: minutes from the window start to each unread token's due time).
  function dueNow(data) {
    const out = document.getElementById('due-now'), from = Date.parse(data.from), asOf = Date.parse(data.as_of);
    if (!out || !Array.isArray(data.due) || !data.due.length) return;
    const past = when => data.due.filter(minute => from + minute * 60e3 <= when).length, now = past(Date.now());
    if (now <= past(asOf)) return;
    out.textContent = `At this browser’s clock, ${now} of the ${data.due.length} outcomes not read in this report are past 48 hours.`;
    out.hidden = false;
  }
  const flowCanvas = document.getElementById('flow-canvas'), cohortData = document.getElementById('cohort-data');
  if (cohortData) {
    let data = null;
    try { data = JSON.parse(cohortData.textContent); } catch (_) { /* the tables below still carry every number */ }
    if (data) dueNow(data);
    if (data && flowCanvas && flowCanvas.getContext) {
      try { cohort(flowCanvas, data); } catch (_) { /* the tables below still carry every number */ }
    }
  }
  for (const button of document.querySelectorAll('[data-seal]')) seal(button);
})();
