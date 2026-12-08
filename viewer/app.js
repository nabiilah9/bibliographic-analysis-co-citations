/* Web Graph Explorer – membaca graph.json (hasil notebook) dan menampilkannya secara interaktif.
 * Render: Canvas 2D · Layout: d3-force · Zoom/drag: d3-zoom, d3-drag */
(function () {
  "use strict";

  const COLORS = ["#e8625f", "#4fb85a", "#c767e0", "#2fa8cc", "#f2a33a", "#7d6be0",
                  "#d6b422", "#e86aa6", "#7fbf3f", "#3f8de0", "#a0522d", "#8a8f98"];
  const $ = (s) => document.querySelector(s);
  const canvas = $("#canvas"), ctx = canvas.getContext("2d"), stage = $("#stage");
  const fmt = new Intl.NumberFormat("id-ID");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmtPR = (v) => (v >= 0.0001 ? v.toFixed(5) : v.toExponential(2));
  const short = (s, n = 30) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

  // ------------------------------------------------------------------ state
  const S = {
    raw: [], rawById: new Map(), outAdj: new Map(), inAdj: new Map(), rawEdges: [],
    commIdx: new Map(), comms: [], hidden: new Set(), meta: {},
    nodes: [], links: [], byId: new Map(), groups: new Map(), sim: null,
    t: d3.zoomIdentity, selected: null, hover: null, focus: null,
    pos: new Map(), W: 0, H: 0, dpr: 1, pending: false, c: {},
  };
  const opt = { topN: 300, size: 1, edgeAlpha: 0.35, labelMin: 5, arrows: false, followDrag: true, spacing: 1.6, minDeg: 1, hulls: true };

  const colorOf = (n) => COLORS[(S.commIdx.get(n.community) ?? 0) % COLORS.length];
  const rgba = (hex, a) => {
    const v = parseInt(hex.slice(1), 16);
    return `rgba(${v >> 16},${(v >> 8) & 255},${v & 255},${a})`;
  };

  // ------------------------------------------------------------------ load data
  function loadGraph(data, label) {
    const nodesIn = data.nodes || [];
    const edgesIn = data.edges || data.links || [];
    if (!Array.isArray(nodesIn) || !nodesIn.length) throw new Error("File tidak berisi daftar 'nodes'.");

    S.raw = nodesIn.map((n) => ({
      id: String(n.id), pagerank: Number(n.pagerank) || 0, community: n.community ?? 0,
      depth: n.depth ?? null, inDeg: n.in_degree, outDeg: n.out_degree,
    })).sort((a, b) => b.pagerank - a.pagerank);
    S.rawById = new Map(S.raw.map((n) => [n.id, n]));
    S.outAdj = new Map(); S.inAdj = new Map(); S.rawEdges = [];
    const seen = new Set();
    for (const e of edgesIn) {
      const s = String(typeof e.source === "object" ? e.source.id : e.source);
      const t = String(typeof e.target === "object" ? e.target.id : e.target);
      if (s === t || !S.rawById.has(s) || !S.rawById.has(t) || seen.has(s + "\u0000" + t)) continue;
      seen.add(s + "\u0000" + t);
      S.rawEdges.push([s, t]);
      (S.outAdj.get(s) || S.outAdj.set(s, []).get(s)).push(t);
      (S.inAdj.get(t) || S.inAdj.set(t, []).get(t)).push(s);
    }
    for (const n of S.raw) {
      if (n.inDeg == null) n.inDeg = (S.inAdj.get(n.id) || []).length;
      if (n.outDeg == null) n.outDeg = (S.outAdj.get(n.id) || []).length;
    }

    // komunitas: indeks warna berdasarkan ukuran (terbesar = warna pertama)
    const size = new Map();
    S.raw.forEach((n) => size.set(n.community, (size.get(n.community) || 0) + 1));
    S.comms = [...size.entries()].sort((a, b) => b[1] - a[1]).map(([id, count], i) => {
      const members = S.raw.filter((n) => n.community === id).slice(0, 3).map((n) => n.id);
      return { id, count, idx: i, top: members };
    });
    S.commIdx = new Map(S.comms.map((c) => [c.id, c.idx]));
    S.hidden = new Set(); S.pos = new Map(); S.selected = null; S.hover = null;
    S.meta = data.meta || {};

    opt.topN = Math.min(300, S.raw.length);
    opt.minDeg = S.raw.length >= 40 ? 2 : 1;
    const maxDeg = Math.max(...S.raw.map((n) => n.inDeg + n.outDeg), 2);
    $("#mindeg").max = Math.min(25, maxDeg); $("#mindeg").value = opt.minDeg; $("#o-mindeg").textContent = opt.minDeg;
    const slider = $("#topn");
    slider.max = S.raw.length; slider.min = Math.min(10, S.raw.length); slider.value = opt.topN;
    $("#o-topn").textContent = opt.topN;

    renderMeta(label); renderCommunities(); $("#empty").hidden = true; $("#detail").hidden = true;
    rebuild(true);
  }

  function renderMeta(label) {
    const m = S.meta, parts = [];
    if (m.seed) parts.push(m.seed);
    if (m.level) parts.push("level: " + m.level);
    if (m.max_depth != null) parts.push("kedalaman: " + m.max_depth);
    if (m.damping != null) parts.push("damping: " + m.damping);
    if (!parts.length && label) parts.push(label);
    $("#meta").textContent = parts.join("  ·  ") || "Graph dimuat";
    $("#meta").title = m.generated_at ? "Dibuat: " + m.generated_at : "";
  }

  // ------------------------------------------------------------------ build view
  function rebuild(fit) {
    // simpan posisi lama agar transisi tidak melompat
    for (const n of S.nodes) S.pos.set(n.id, { x: n.x, y: n.y });
    if (S.sim) S.sim.stop();

    const visible = S.raw.filter((n) => !S.hidden.has(n.community) && n.inDeg + n.outDeg >= opt.minDeg).slice(0, opt.topN);
    const ids = new Set(visible.map((n) => n.id));
    const edges = S.rawEdges.filter(([s, t]) => ids.has(s) && ids.has(t));
    const linked = new Set(); edges.forEach(([s, t]) => { linked.add(s); linked.add(t); });
    const kept = visible.filter((n) => linked.has(n.id));

    const prs = kept.map((n) => n.pagerank);
    const lo = Math.min(...prs, 0), hi = Math.max(...prs, 1e-12);
    S.nodes = kept.map((n, i) => {
      const norm = (n.pagerank - lo) / (hi - lo || 1);
      const p = S.pos.get(n.id);
      const ci = S.commIdx.get(n.community) ?? 0, ang = (ci / Math.max(S.comms.length, 1)) * Math.PI * 2;
      return {
        ...n, norm, r: radiusOf(norm),
        x: p ? p.x : Math.cos(ang) * 220 + (Math.random() - 0.5) * 120,
        y: p ? p.y : Math.sin(ang) * 220 + (Math.random() - 0.5) * 120,
      };
    });
    S.byId = new Map(S.nodes.map((n) => [n.id, n]));
    S.links = edges.map(([s, t]) => ({ source: s, target: t }));
    applySize();

    S.sim = d3.forceSimulation(S.nodes)
      .force("link", d3.forceLink(S.links).id((d) => d.id)
        .distance((l) => (S.byId.get(l.source.id ?? l.source).community === S.byId.get(l.target.id ?? l.target).community ? 110 * opt.spacing : 170 * opt.spacing))
        .strength((l) => (S.byId.get(l.source.id ?? l.source).community === S.byId.get(l.target.id ?? l.target).community ? 0.05 : 0.04)))
      .force("charge", d3.forceManyBody().strength((d) => (-150 - d.r * 5) * opt.spacing).distanceMax(900))
      .force("collide", d3.forceCollide((d) => d.r + 4 + 4 * opt.spacing).iterations(2))
      .force("x", d3.forceX(0).strength(0.02 / opt.spacing))
      .force("y", d3.forceY(0).strength(0.02 / opt.spacing))
      .alphaDecay(0.028).velocityDecay(0.35)
      .on("tick", requestDraw);

    // kelompokkan garis per komunitas (satu stroke per kelompok = cepat)
    S.groups = new Map();
    for (const l of S.links) {
      const c = l.source.community;
      (S.groups.get(c) || S.groups.set(c, []).get(c)).push(l);
    }

    S.selected = S.selected ? S.byId.get(S.selected.id) || null : null;
    S.hover = null; computeFocus();

    // layout dihitung sekali di depan lalu dibekukan: tidak ada gerakan otomatis
    relax(fit ? (S.nodes.length > 900 ? 160 : 260) : 200, fit ? 1 : 0.7);
    if (fit) fitView(false);

    const lowDeg = S.raw.filter((n) => n.inDeg + n.outDeg < opt.minDeg).length;
    $("#mindeg-note").textContent = opt.minDeg > 1 ? `${lowDeg} node berderajat < ${opt.minDeg} disembunyikan` : "";
    $("#st-nodes").textContent = fmt.format(S.nodes.length);
    $("#st-edges").textContent = fmt.format(S.links.length);
    $("#st-comms").textContent = new Set(S.nodes.map((n) => n.community)).size;
    renderRanking(); updateDetail(); requestDraw();
  }

  const radiusOf = (norm) => (2.2 + 17 * Math.pow(norm, 0.75)) * opt.size;

  // jalankan simulasi secara sinkron lalu hentikan (tanpa animasi)
  function relax(ticks, alpha) {
    S.sim.stop(); S.sim.alpha(alpha);
    for (let i = 0; i < ticks; i++) S.sim.tick();
    separate();
    freeze();
  }
  // jaminkan tidak ada node yang saling menumpuk: dorong node yang beririsan
  function separate() {
    const pad = 6 + 6 * opt.spacing;
    const c = d3.forceSimulation(S.nodes)
      .force("collide", d3.forceCollide((d) => d.r + pad).strength(1).iterations(4))
      .alpha(1).alphaDecay(0).velocityDecay(0.6).stop();
    for (let i = 0; i < 90; i++) c.tick();
  }
  function freeze() {
    S.sim.stop();
    for (const n of S.nodes) { n.vx = 0; n.vy = 0; }
  }

  function applySize() {
    for (const n of S.nodes) n.r = radiusOf(n.norm);
  }

  // ------------------------------------------------------------------ focus (hover / select)
  function computeFocus() {
    const f = S.hover || S.selected;
    if (!f) { S.focus = null; return; }
    const nbrs = new Set([f]), links = new Set();
    for (const l of S.links) {
      if (l.source === f) { nbrs.add(l.target); links.add(l); }
      else if (l.target === f) { nbrs.add(l.source); links.add(l); }
    }
    S.focus = { node: f, nbrs, links };
  }

  // ------------------------------------------------------------------ drawing
  function readTheme() {
    const cs = getComputedStyle(document.documentElement);
    S.c = { bg: cs.getPropertyValue("--canvas-bg").trim(), halo: cs.getPropertyValue("--halo").trim(),
            label: cs.getPropertyValue("--label").trim() };
  }
  function requestDraw() {
    if (S.pending) return;
    S.pending = true;
    requestAnimationFrame(() => { S.pending = false; draw(); });
  }

  function draw() {
    const { W, H, t, dpr } = S, f = S.focus;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = S.c.bg; ctx.fillRect(0, 0, W, H);
    if (!S.nodes.length) return;

    ctx.save();
    ctx.translate(t.x, t.y); ctx.scale(t.k, t.k);
    const lw = 0.9 / Math.sqrt(t.k);
    S.hullList = opt.hulls ? commHulls() : [];
    drawHulls(f);

    // 1) semua garis (redup bila ada fokus)
    const baseA = f ? 0.035 : opt.edgeAlpha;
    ctx.lineWidth = lw; ctx.lineCap = "round";
    for (const [c, arr] of S.groups) {
      const col = COLORS[(S.commIdx.get(c) ?? 0) % COLORS.length];
      ctx.strokeStyle = rgba(col, baseA);
      ctx.beginPath();
      for (const l of arr) { ctx.moveTo(l.source.x, l.source.y); ctx.lineTo(l.target.x, l.target.y); }
      ctx.stroke();
      if (opt.arrows && !f) drawArrows(arr, rgba(col, Math.min(1, baseA + 0.25)));
    }
    // 2) garis yang terhubung dengan node fokus
    if (f) {
      ctx.lineWidth = 1.8 / Math.sqrt(t.k);
      const byC = new Map();
      for (const l of f.links) (byC.get(l.source.community) || byC.set(l.source.community, []).get(l.source.community)).push(l);
      for (const [c, arr] of byC) {
        const col = COLORS[(S.commIdx.get(c) ?? 0) % COLORS.length];
        ctx.strokeStyle = rgba(col, 0.9);
        ctx.beginPath();
        for (const l of arr) { ctx.moveTo(l.source.x, l.source.y); ctx.lineTo(l.target.x, l.target.y); }
        ctx.stroke();
        drawArrows(arr, rgba(col, 0.95));
      }
    }
    // 3) node
    for (const n of S.nodes) {
      const dim = f && !f.nbrs.has(n);
      ctx.globalAlpha = dim ? 0.1 : 1;
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 6.2832);
      ctx.fillStyle = colorOf(n); ctx.fill();
      ctx.lineWidth = 1 / Math.sqrt(t.k); ctx.strokeStyle = S.c.bg; ctx.stroke();
    }
    ctx.globalAlpha = 1;
    if (f) {                                         // cincin untuk node fokus
      ctx.beginPath(); ctx.arc(f.node.x, f.node.y, f.node.r + 3 / t.k, 0, 6.2832);
      ctx.lineWidth = 2 / t.k; ctx.strokeStyle = S.c.label; ctx.stroke();
    }
    ctx.restore();
    drawLabels();
    if (!f) drawHullCaptions();
  }

  // area komunitas: bayangan lembut di belakang tiap kelompok agar struktur klaster mudah dibaca
  function commHulls() {
    const by = new Map();
    for (const n of S.nodes) (by.get(n.community) || by.set(n.community, []).get(n.community)).push(n);
    const out = [];
    for (const [c, arr] of by) {
      if (arr.length < 3) continue;
      const hull = d3.polygonHull(arr.map((n) => [n.x, n.y]));
      if (hull) out.push({ c, hull, count: arr.length });
    }
    return out;
  }
  function drawHulls(f) {
    const pad = 26, alpha = f ? 0.03 : 0.09;
    ctx.lineJoin = "round";
    for (const h of S.hullList) {
      const col = COLORS[(S.commIdx.get(h.c) ?? 0) % COLORS.length];
      ctx.beginPath();
      h.hull.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
      ctx.closePath();
      ctx.fillStyle = rgba(col, alpha); ctx.strokeStyle = rgba(col, alpha); ctx.lineWidth = pad * 2;
      ctx.fill(); ctx.stroke();
    }
  }
  function drawHullCaptions() {
    ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.lineJoin = "round";
    ctx.font = '700 13px Inter, "Segoe UI", Arial, sans-serif';
    for (const h of S.hullList) {
      const col = COLORS[(S.commIdx.get(h.c) ?? 0) % COLORS.length];
      const cx = d3.mean(h.hull, (p) => p[0]), top = d3.min(h.hull, (p) => p[1]) - 30;
      const x = S.t.applyX(cx), y = S.t.applyY(top);
      if (x < 0 || x > S.W || y < 0 || y > S.H) continue;
      const text = `Komunitas ${(S.commIdx.get(h.c) ?? 0) + 1} · ${h.count} node`;
      ctx.lineWidth = 4; ctx.strokeStyle = S.c.halo; ctx.strokeText(text, x, y);
      ctx.fillStyle = col; ctx.fillText(text, x, y);
    }
  }

  function drawArrows(arr, color) {
    const k = S.t.k, size = 5.5 / Math.sqrt(k);
    ctx.fillStyle = color; ctx.beginPath();
    for (const l of arr) {
      const dx = l.target.x - l.source.x, dy = l.target.y - l.source.y, d = Math.hypot(dx, dy);
      if (d < l.target.r + size) continue;
      const ux = dx / d, uy = dy / d, tx = l.target.x - ux * (l.target.r + 1), ty = l.target.y - uy * (l.target.r + 1);
      ctx.moveTo(tx, ty);
      ctx.lineTo(tx - ux * size - uy * size * 0.45, ty - uy * size + ux * size * 0.45);
      ctx.lineTo(tx - ux * size + uy * size * 0.45, ty - uy * size - ux * size * 0.45);
      ctx.closePath();
    }
    ctx.fill();
  }

  // label dengan penghindaran tumpang tindih (greedy, node terpenting dulu)
  function drawLabels() {
    const { t, W, H } = S, f = S.focus, rects = [], cand = [];
    for (const n of S.nodes) {
      const sx = t.applyX(n.x), sy = t.applyY(n.y), rr = n.r * t.k;
      if (sx < -60 || sx > W + 60 || sy < -30 || sy > H + 30) continue;
      if (f) { if (f.nbrs.has(n)) cand.push({ n, sx, sy, rr, pri: n === f.node ? 2 : 1 }); }
      else if (rr >= opt.labelMin) cand.push({ n, sx, sy, rr, pri: 0 });
    }
    cand.sort((a, b) => b.pri - a.pri || b.n.pagerank - a.n.pagerank);
    ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.lineJoin = "round";
    for (const c of cand) {
      const size = 10 + 6 * c.n.norm;
      ctx.font = `${c.n.norm > 0.45 || c.pri ? "600 " : ""}${size}px Inter, "Segoe UI", Arial, sans-serif`;
      const text = short(c.n.id), w = ctx.measureText(text).width;
      const x = c.sx - w / 2 - 2, y = c.sy + c.rr + 2, h = size + 3;
      let hit = false;
      for (const r of rects) if (x < r[0] + r[2] && x + w + 4 > r[0] && y < r[1] + r[3] && y + h > r[1]) { hit = true; break; }
      if (hit && !c.pri) continue;
      rects.push([x, y, w + 4, h]);
      ctx.lineWidth = 3.5; ctx.strokeStyle = S.c.halo; ctx.strokeText(text, c.sx, y);
      ctx.fillStyle = S.c.label; ctx.fillText(text, c.sx, y);
    }
  }

  // ------------------------------------------------------------------ zoom / drag / hit-test
  function nodeAt(px, py) {
    if (!S.sim) return null;
    const x = S.t.invertX(px), y = S.t.invertY(py);
    const n = S.sim.find(x, y, 90 / S.t.k);
    return n && Math.hypot(n.x - x, n.y - y) <= n.r + 4 / S.t.k ? n : null;
  }

  const zoom = d3.zoom().scaleExtent([0.04, 14])
    .filter((ev) => ev.type === "wheel" || (!ev.button && !nodeAt(...d3.pointer(ev, canvas))))
    .on("zoom", (ev) => { S.t = ev.transform; requestDraw(); });

  const drag = d3.drag().container(canvas)
    .subject((ev) => nodeAt(ev.x, ev.y))
    .on("start", (ev) => {
      canvas.classList.add("grabbing");
      ev.subject.fx = ev.subject.x; ev.subject.fy = ev.subject.y;
      if (opt.followDrag) S.sim.alphaTarget(0.3).restart();      // tetangga ikut bergerak saat digeser
    })
    .on("drag", (ev) => {
      const n = ev.subject, x = S.t.invertX(ev.x), y = S.t.invertY(ev.y);
      n.fx = x; n.fy = y;
      if (!opt.followDrag) { n.x = x; n.y = y; requestDraw(); }
    })
    .on("end", (ev) => {
      canvas.classList.remove("grabbing");
      const n = ev.subject;
      if (n.fx != null) { n.x = n.fx; n.y = n.fy; }
      n.fx = null; n.fy = null;
      S.sim.alphaTarget(0); freeze();                               // lepas = diam di posisi baru
      requestDraw();
    });

  d3.select(canvas).call(drag).call(zoom).on("dblclick.zoom", null);

  function fitView(animate) {
    if (!S.nodes.length) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of S.nodes) { x0 = Math.min(x0, n.x - n.r); y0 = Math.min(y0, n.y - n.r); x1 = Math.max(x1, n.x + n.r); y1 = Math.max(y1, n.y + n.r); }
    const pad = 50, k = Math.min((S.W - pad * 2) / (x1 - x0 || 1), (S.H - pad * 2) / (y1 - y0 || 1), 2.5);
    const tr = d3.zoomIdentity.translate(S.W / 2, S.H / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
    const sel = d3.select(canvas);
    animate ? sel.transition().duration(600).call(zoom.transform, tr) : sel.call(zoom.transform, tr);
  }
  function focusOn(n) {
    const k = Math.max(S.t.k, 1.6);
    d3.select(canvas).transition().duration(650)
      .call(zoom.transform, d3.zoomIdentity.translate(S.W / 2, S.H / 2).scale(k).translate(-n.x, -n.y));
  }

  // ------------------------------------------------------------------ pointer events
  const tip = $("#tooltip");
  canvas.addEventListener("mousemove", (ev) => {
    if (ev.buttons) { tip.hidden = true; return; }
    const [px, py] = d3.pointer(ev, canvas), n = nodeAt(px, py);
    canvas.classList.toggle("pointer", !!n);
    if (n !== S.hover) { S.hover = n; computeFocus(); requestDraw(); }
    if (!n) { tip.hidden = true; return; }
    tip.innerHTML = `<b>${esc(n.id)}</b>PageRank: ${fmtPR(n.pagerank)}<br>Tautan masuk: ${n.inDeg} · keluar: ${n.outDeg}<br>Komunitas: ${(S.commIdx.get(n.community) ?? 0) + 1}`;
    tip.hidden = false;
    tip.style.left = Math.min(px + 14, S.W - 290) + "px"; tip.style.top = Math.min(py + 14, S.H - 90) + "px";
  });
  canvas.addEventListener("mouseleave", () => { tip.hidden = true; if (S.hover) { S.hover = null; computeFocus(); requestDraw(); } });
  canvas.addEventListener("click", (ev) => {
    const n = nodeAt(...d3.pointer(ev, canvas));
    selectNode(n);
  });
  canvas.addEventListener("dblclick", (ev) => {           // klik ganda = lepas pin / pusatkan
    const n = nodeAt(...d3.pointer(ev, canvas));
    if (n) focusOn(n);
  });
  window.addEventListener("keydown", (ev) => { if (ev.key === "Escape") selectNode(null); });

  function selectNode(n) {
    S.selected = n || null; computeFocus(); updateDetail(); requestDraw();
  }

  // ------------------------------------------------------------------ side panels
  function renderCommunities() {
    const box = $("#comm-list"); box.innerHTML = "";
    for (const c of S.comms.slice(0, 20)) {
      const row = document.createElement("label");
      row.className = "comm";
      row.innerHTML = `<input type="checkbox" checked><span class="dot" style="background:${COLORS[c.idx % COLORS.length]}"></span>
        <span class="t">Komunitas ${c.idx + 1} · ${fmt.format(c.count)} node<small>${esc(c.top.map((s) => short(s, 22)).join(", "))}</small></span>`;
      row.querySelector("input").addEventListener("change", (e) => {
        e.target.checked ? S.hidden.delete(c.id) : S.hidden.add(c.id);
        rebuild(false);
      });
      box.appendChild(row);
    }
  }

  function renderRanking() {
    const ol = $("#rank-list"); ol.innerHTML = "";
    const top = [...S.nodes].sort((a, b) => b.pagerank - a.pagerank).slice(0, 15);
    const max = top.length ? top[0].pagerank : 1;
    top.forEach((n, i) => {
      const li = document.createElement("li");
      li.innerHTML = `<span class="n">${i + 1}</span><span class="name"><i style="background:${colorOf(n)}"></i><span title="${esc(n.id)}">${esc(n.id)}</span></span>
        <span class="v">${fmtPR(n.pagerank)}</span><span class="bar" style="width:${(n.pagerank / max) * 60}%;background:${colorOf(n)}"></span>`;
      li.addEventListener("click", () => { selectNode(n); focusOn(n); });
      ol.appendChild(li);
    });
  }

  function updateDetail() {
    const box = $("#detail"), n = S.selected;
    if (!n) { box.hidden = true; return; }
    const rank = S.raw.findIndex((r) => r.id === n.id) + 1;
    const list = (ids) => ids.map((id) => S.rawById.get(id)).sort((a, b) => b.pagerank - a.pagerank).slice(0, 12)
      .map((r) => `<li class="${S.byId.has(r.id) ? "" : "off"}" data-id="${esc(r.id)}"><span title="${esc(r.id)}">${esc(r.id)}</span><span>${fmtPR(r.pagerank)}</span></li>`).join("") || "<li class='off'><span>—</span></li>";
    $("#detail-body").innerHTML = `
      <h3>${esc(n.id)}</h3>
      <div class="badge"><i style="background:${colorOf(n)}"></i>Komunitas ${(S.commIdx.get(n.community) ?? 0) + 1}</div>
      <div class="kv">
        <div><b>${fmtPR(n.pagerank)}</b><span>PageRank</span></div><div><b>#${rank}</b><span>Peringkat</span></div>
        <div><b>${n.inDeg}</b><span>Tautan masuk</span></div><div><b>${n.outDeg}</b><span>Tautan keluar</span></div>
        ${n.depth != null ? `<div><b>${n.depth}</b><span>Kedalaman</span></div>` : ""}
      </div>
      <h4>Dirujuk oleh (tautan masuk)</h4><ul data-k="in">${list(S.inAdj.get(n.id) || [])}</ul>
      <h4>Menaut ke (tautan keluar)</h4><ul data-k="out">${list(S.outAdj.get(n.id) || [])}</ul>`;
    box.hidden = false;
  }
  $("#detail-body").addEventListener("click", (ev) => {
    const li = ev.target.closest("li[data-id]");
    if (!li || li.classList.contains("off")) return;
    const n = S.byId.get(li.dataset.id);
    if (n) { selectNode(n); focusOn(n); }
  });
  $("#detail-close").addEventListener("click", () => selectNode(null));

  // ------------------------------------------------------------------ controls
  const bind = (id, outId, fn, fmtFn) => {
    $(id).addEventListener("input", (e) => { const v = +e.target.value; $(outId).textContent = fmtFn(v); fn(v); });
  };
  bind("#topn", "#o-topn", (v) => { opt.topN = v; rebuild(false); }, (v) => v);
  bind("#mindeg", "#o-mindeg", (v) => { opt.minDeg = v; rebuild(false); }, (v) => v);
  $("#hulls").addEventListener("change", (e) => { opt.hulls = e.target.checked; requestDraw(); });
  bind("#spacing", "#o-spacing", (v) => { opt.spacing = v; rebuild(false); }, (v) => v.toFixed(1) + "×");
  bind("#size", "#o-size", (v) => { opt.size = v; applySize(); relax(40, 0.25); requestDraw(); }, (v) => v.toFixed(1) + "×");
  bind("#edge", "#o-edge", (v) => { opt.edgeAlpha = v / 100; requestDraw(); }, (v) => v + "%");
  bind("#label", "#o-label", (v) => { opt.labelMin = 31 - v; requestDraw(); },
    (v) => (v > 24 ? "banyak" : v > 12 ? "sedang" : "sedikit"));
  $("#arrows").addEventListener("change", (e) => { opt.arrows = e.target.checked; requestDraw(); });
  $("#follow").addEventListener("change", (e) => { opt.followDrag = e.target.checked; });
  $("#btn-relayout").addEventListener("click", () => {
    for (const n of S.nodes) { n.x += (Math.random() - 0.5) * 120; n.y += (Math.random() - 0.5) * 120; }
    relax(260, 1); fitView(true); requestDraw();
  });
  $("#btn-fit").addEventListener("click", () => fitView(true));

  $("#search").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    const q = ev.target.value.trim().toLowerCase(); if (!q) return;
    let n = S.nodes.find((x) => x.id.toLowerCase().includes(q));
    if (!n) {                                         // belum tampil -> perbesar jumlah node
      const i = S.raw.findIndex((x) => x.id.toLowerCase().includes(q));
      if (i < 0) { ev.target.style.borderColor = "#e8625f"; return; }
      const tg = S.raw[i];
      if (tg.inDeg + tg.outDeg < opt.minDeg) { opt.minDeg = 1; $("#mindeg").value = 1; $("#o-mindeg").textContent = 1; }
      S.hidden.delete(tg.community); opt.topN = Math.max(opt.topN, i + 1);
      $("#topn").value = opt.topN; $("#o-topn").textContent = opt.topN;
      renderCommunities(); rebuild(false); n = S.byId.get(S.raw[i].id);
    }
    ev.target.style.borderColor = "";
    if (n) { selectNode(n); focusOn(n); }
  });

  function setTheme(name) {
    document.documentElement.dataset.theme = name; try { localStorage.setItem("gv-theme", name); } catch (e) {}
    readTheme(); requestDraw();
  }
  $("#btn-theme").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

  $("#btn-png").addEventListener("click", () => {
    draw();
    canvas.toBlob((b) => { const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "graph.png"; a.click(); URL.revokeObjectURL(a.href); });
  });

  // ------------------------------------------------------------------ file input / drag & drop
  const fileInput = $("#file");
  const openPicker = () => fileInput.click();
  $("#btn-open").addEventListener("click", openPicker);
  $("#btn-open2").addEventListener("click", openPicker);
  fileInput.addEventListener("change", () => fileInput.files[0] && readFile(fileInput.files[0]));
  function readFile(file) {
    const r = new FileReader();
    r.onload = () => { try { loadGraph(JSON.parse(r.result), file.name); } catch (e) { showEmpty("Gagal membaca file: " + e.message); } };
    r.readAsText(file);
  }
  ["dragover", "dragenter"].forEach((t) => window.addEventListener(t, (e) => { e.preventDefault(); $("#empty").classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => window.addEventListener(t, (e) => { e.preventDefault(); $("#empty").classList.remove("drag"); }));
  window.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) readFile(f); });

  function showEmpty(msg) { $("#empty").hidden = false; $("#empty-note").textContent = msg || ""; }

  window.__viewer = { S, opt };   // untuk debugging di console browser

  // ------------------------------------------------------------------ resize & boot
  function resize() {
    const r = stage.getBoundingClientRect();
    S.dpr = window.devicePixelRatio || 1; S.W = r.width; S.H = r.height;
    canvas.width = Math.round(r.width * S.dpr); canvas.height = Math.round(r.height * S.dpr);
    requestDraw();
  }
  new ResizeObserver(resize).observe(stage);

  setTheme((() => { try { return localStorage.getItem("gv-theme"); } catch (e) { return null; } })() || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  resize();

  if (window.__GRAPH_DATA__) {                 // mode tertanam (Streamlit): data langsung disuntik
    $("#btn-open").hidden = true;
    try { loadGraph(window.__GRAPH_DATA__, "embedded"); } catch (e) { showEmpty(e.message); }
    return;
  }
  const src = new URLSearchParams(location.search).get("data") || "graph.json";
  fetch(src, { cache: "no-store" })
    .then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then((d) => loadGraph(d, src))
    .catch(() => showEmpty(location.protocol === "file:"
      ? "Dibuka langsung dari file, jadi graph.json tidak bisa dimuat otomatis. Pilih file secara manual, atau jalankan: python -m http.server 8000"
      : "graph.json tidak ditemukan di folder ini. Pilih file secara manual."));
})();
