import json
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import pagerank_pipeline
import pipeline

st.set_page_config(
    page_title="Analisis Bibliometrik & PageRank",
    page_icon="🕸️",
    layout="wide",
)

OUT_DIR = Path("output")


@st.cache_data(show_spinner="Menjalankan pipeline co-sitasi dari folder pdfs/...")
def load_cocitation(min_cited: int = 2):
    res = pipeline.run(min_cited=min_cited)
    graph_path = OUT_DIR / "graph.json"
    graph_data = (
        json.loads(graph_path.read_text(encoding="utf-8"))
        if graph_path.exists()
        else {"nodes": [], "edges": [], "papers": [], "cites": []}
    )
    return res, graph_data


def build_cocitation_graph_html(graph_data: dict) -> str:
    template = r"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#f6f7fb;--card:#fff;--text:#1f2937;--muted:#6b7280;--line:#e5e7eb;--accent:#4f46e5}
@media (prefers-color-scheme: dark){:root{--bg:#0f1117;--card:#181b24;--text:#e5e7eb;--muted:#9ca3af;--line:#2a2f3b;--accent:#818cf8}}
*{box-sizing:border-box}
body{margin:0;background:transparent;color:var(--text);font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden}
.seg button{border:0;background:transparent;color:var(--text);padding:7px 14px;cursor:pointer;font:inherit}
.seg button.on{background:var(--accent);color:#fff}
.toolbar button.b{border:1px solid var(--line);background:transparent;color:var(--text);border-radius:10px;padding:7px 12px;cursor:pointer;font:inherit}
.toolbar button.b:hover{border-color:var(--accent)}
.toolbar input[type=search]{border:1px solid var(--line);background:transparent;color:var(--text);border-radius:10px;padding:7px 12px;font:inherit;min-width:200px}
.slider{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:.85rem}
.slider b{color:var(--text);min-width:1.5em}
.stage{display:grid;grid-template-columns:1fr 310px;gap:14px}
.graphbox{position:relative;border:1px solid var(--line);border-radius:12px;overflow:hidden;height:620px;background:var(--card)}
#net{position:absolute;inset:0}
#tip{position:absolute;display:none;max-width:320px;background:#111827;color:#f9fafb;padding:8px 10px;border-radius:8px;font-size:.78rem;white-space:pre-line;pointer-events:none;z-index:5}
#loading{position:absolute;left:12px;bottom:12px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:4px 10px;font-size:.8rem;color:var(--muted);z-index:4}
#detail{border:1px solid var(--line);border-radius:12px;padding:14px;height:620px;overflow:auto;font-size:.86rem;background:var(--card)}
#detail h3{margin:0 0 6px}
#detail h4{margin:14px 0 4px;font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
#detail ul{margin:0;padding-left:18px}
#detail li{margin-bottom:3px}
#detail li.link{cursor:pointer;color:var(--accent)}
.meta,.empty{color:var(--muted)}
.hint{margin-top:10px;margin-bottom:0;color:var(--muted);font-size:.8rem}
.legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px;font-size:.8rem;color:var(--muted)}
.legend i{display:inline-block;width:10px;height:10px;margin-right:5px;vertical-align:middle}
@media (max-width:900px){.stage{grid-template-columns:1fr}#detail{height:auto;max-height:300px}.graphbox{height:480px}}
</style>
</head>
<body>
<div class="card">
  <div class="toolbar">
    <div class="seg"><button id="vCo" class="on">Co-sitasi</button><button id="vCite">Sitasi (berpanah)</button></div>
    <div class="slider"><span id="minwLabel">Min. co-sitasi</span><input type="range" id="minw" min="1" max="1" value="1"><b id="minwv">1</b></div>
    <input type="search" id="search" placeholder="Cari R12 atau kata kunci, Enter">
    <button class="b" id="physics">Physics: aktif</button>
    <button class="b" id="zin">+</button><button class="b" id="zout">−</button>
    <button class="b" id="fit">Fit</button>
  </div>
  <div class="stage">
    <div class="graphbox"><div id="net"></div><div id="tip"></div><div id="loading">Memuat graf…</div></div>
    <aside id="detail"><p class="empty">Klik sebuah node untuk melihat detail referensinya. Node lain akan diredupkan agar hubungannya terlihat jelas.</p></aside>
  </div>
  <div class="legend" id="legend"></div>
  <p class="hint">Geser untuk menggerakkan graf, scroll untuk zoom, seret node untuk memindahkannya. Co-sitasi bersifat simetris (tidak berarah), sehingga panah hanya ada di tampilan <b>Sitasi</b>: paper &rarr; referensi yang dikutipnya. Naikkan slider bila graf terlalu padat.</p>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/vis-network/9.1.9/standalone/umd/vis-network.min.js"></script>
<script>if(typeof vis==='undefined'){document.write('<script src="https://cdn.jsdelivr.net/npm/vis-network@9.1.9/standalone/umd/vis-network.min.js"><\/script>');}</script>
<script>
const $ = s => document.querySelector(s);
const PAL = ['#4e79a7','#f28e2b','#e15759','#76b7b2','#59a14f','#edc948','#b07aa1','#ff9da7','#9c755f','#bab0ac'];
const isDark = () => matchMedia('(prefers-color-scheme: dark)').matches;
const fontCol = () => isDark() ? '#e5e7eb' : '#1f2937';
const edgeCol = () => isDark() ? '#9ca3af' : '#6b7280';
const DATA = __GRAPH_DATA__;
let net = null, nodesDS = null, edgesDS = null, view = 'co';
let refMap = {}, paperMap = {}, adj = {}, baseOp = .35, maxW = 1, maxCited = 2, frozen = false;

function flash(msg){const l=$('#loading');l.textContent=msg;l.style.display='block';setTimeout(()=>{l.style.display='none'},2200);}

function setup(){
  if(typeof vis === 'undefined'){ $('#loading').textContent='Library graf (vis-network) gagal dimuat: periksa koneksi internet.'; return; }
  DATA.nodes.forEach(n => refMap[n.id] = n);
  DATA.papers.forEach(p => paperMap[p.id] = p);
  DATA.edges.forEach(e => {
    (adj[e.from] = adj[e.from] || []).push({id:e.to, w:e.w});
    (adj[e.to] = adj[e.to] || []).push({id:e.from, w:e.w});
  });
  maxW = Math.max(1, ...DATA.edges.map(e => e.w));
  maxCited = Math.max(2, ...DATA.nodes.map(n => n.cited));
  if(!DATA.nodes.length){ $('#loading').textContent='Belum ada referensi yang dikutip oleh minimal 2 paper.'; return; }
  setSlider(); draw();
}

function setSlider(){
  const s = $('#minw');
  if(view === 'co'){
    s.min = 1; s.max = maxW;
    let w = 1; while(w < maxW && DATA.edges.filter(e => e.w >= w).length > 600) w++;
    s.value = w; $('#minwLabel').textContent = 'Min. co-sitasi';
  } else {
    s.min = 2; s.max = maxCited; s.value = 2; $('#minwLabel').textContent = 'Min. dikutip oleh (paper)';
  }
  $('#minwv').textContent = s.value;
}

const nodeColor = c => ({background:c, border:c, highlight:{background:c,border:'#111827'}, hover:{background:c,border:'#111827'}});

function draw(){
  const minw = +$('#minw').value;
  let nodes = [], edges = [];
  if(view === 'co'){
    baseOp = .35;
    const es = DATA.edges.filter(e => e.w >= minw);
    const used = new Set(); es.forEach(e => { used.add(e.from); used.add(e.to); });
    nodes = DATA.nodes.filter(n => used.has(n.id)).map(n => ({id:n.id, label:n.id, value:n.deg, shape:'dot', color:nodeColor(PAL[n.cluster % PAL.length])}));
    edges = es.map(e => ({from:e.from, to:e.to, value:e.w, color:{color:edgeCol(), opacity:baseOp}}));
  } else {
    baseOp = .45;
    const refs = DATA.nodes.filter(n => n.cited >= minw);
    const ok = new Set(refs.map(n => n.id));
    const es = DATA.cites.filter(e => ok.has(e.to));
    const usedP = new Set(es.map(e => e.from));
    nodes = DATA.papers.filter(p => usedP.has(p.id)).map(p => ({id:p.id, label:p.label, shape:'square', size:15, color:nodeColor('#6b7280')}))
      .concat(refs.map(n => ({id:n.id, label:n.id, value:n.cited, shape:'dot', color:nodeColor(PAL[n.cluster % PAL.length])})));
    edges = es.map(e => ({from:e.from, to:e.to, arrows:{to:{enabled:true, scaleFactor:.55}}, color:{color:edgeCol(), opacity:baseOp}}));
  }
  nodesDS = new vis.DataSet(nodes); edgesDS = new vis.DataSet(edges);
  if(net) net.destroy();
  $('#loading').style.display = 'block'; $('#loading').textContent = 'Menata graf… 0%';
  net = new vis.Network($('#net'), {nodes:nodesDS, edges:edgesDS}, {
    nodes:{font:{color:fontCol(), size:12}, borderWidth:1, scaling:{min:8, max:34, label:{enabled:false}}},
    edges:{smooth:false, scaling:{min:1, max:5}, selectionWidth:2, hoverWidth:1.5},
    physics:{solver:'forceAtlas2Based', forceAtlas2Based:{gravitationalConstant:-45, springLength:110, springConstant:.05, damping:.5, avoidOverlap:.4}, stabilization:{iterations:250, updateInterval:25}},
    interaction:{hover:true, tooltipDelay:100000},
    layout:{improvedLayout:false}
  });
  frozen = false; $('#physics').textContent = 'Physics: aktif';
  net.on('stabilizationProgress', p => { $('#loading').textContent = 'Menata graf… ' + Math.round(p.iterations / p.total * 100) + '%'; });
  net.on('stabilizationIterationsDone', () => { $('#loading').style.display = 'none'; });
  net.on('click', p => { if(p.nodes.length){ highlight(p.nodes[0]); showDetail(p.nodes[0]); } else { resetHL(); } });
  net.on('hoverNode', p => showTip(p.node, p.pointer.DOM));
  net.on('blurNode', () => { $('#tip').style.display = 'none'; });
  net.on('dragStart', () => { $('#tip').style.display = 'none'; });
  renderLegend();
}

function renderLegend(){
  const cl = [...new Set(DATA.nodes.map(n => n.cluster))].sort((a,b) => a-b).slice(0, 10);
  let h = cl.map(c => '<span><i style="background:' + PAL[c % PAL.length] + ';border-radius:50%"></i>Cluster ' + (c+1) + '</span>').join('');
  if(view === 'cite') h = '<span><i style="background:#6b7280"></i>Paper (PDF)</span>' + h;
  $('#legend').innerHTML = h + '<span>Ukuran node = pentingnya (co-sitasi / jumlah paper pengutip)</span>';
}

function showTip(id, pos){
  const t = $('#tip');
  if(refMap[id]) t.textContent = id + ' · dikutip ' + refMap[id].cited + ' paper\n' + refMap[id].text.slice(0, 180);
  else if(paperMap[id]) t.textContent = paperMap[id].file + '\n' + paperMap[id].n_refs + ' referensi terbaca';
  else return;
  t.style.display = 'block';
  t.style.left = Math.min(pos.x + 14, $('#net').clientWidth - 330) + 'px';
  t.style.top = (pos.y + 14) + 'px';
}

function highlight(id){
  const conn = new Set(net.getConnectedNodes(id)); conn.add(id);
  nodesDS.update(nodesDS.getIds().map(i => ({id:i, opacity: conn.has(i) ? 1 : .12})));
  edgesDS.update(edgesDS.get().map(e => ({id:e.id, color:{color:edgeCol(), opacity:(e.from === id || e.to === id) ? .9 : .04}})));
}
function resetHL(){
  nodesDS.update(nodesDS.getIds().map(i => ({id:i, opacity:1})));
  edgesDS.update(edgesDS.getIds().map(e => ({id:e.id, color:{color:edgeCol(), opacity:baseOp}})));
  $('#detail').innerHTML = '<p class="empty">Klik sebuah node untuk melihat detail referensinya.</p>';
}

function focusNode(id){
  if(!nodesDS.get(id)){ flash('Node tersembunyi: turunkan slider.'); return; }
  net.selectNodes([id]); highlight(id); showDetail(id);
  net.focus(id, {scale:1.1, animation:{duration:500}});
}

function showDetail(id){
  const d = $('#detail'); d.replaceChildren();
  const add = (tag, txt, cls) => { const e = document.createElement(tag); e.textContent = txt; if(cls) e.className = cls; d.appendChild(e); return e; };
  const list = (items) => {
    const ul = document.createElement('ul');
    items.forEach(it => {
      const li = document.createElement('li'); li.textContent = it.text;
      if(it.id){ li.className = 'link'; li.onclick = () => focusNode(it.id); }
      ul.appendChild(li);
    });
    d.appendChild(ul);
  };
  if(refMap[id]){
    const n = refMap[id];
    add('h3', id); add('p', n.text); add('p', 'Dikutip oleh ' + n.cited + ' paper · cluster ' + (n.cluster + 1), 'meta');
    add('h4', 'Paper yang mengutip'); list(n.papers.map(p => ({text:p})));
    const nb = (adj[id] || []).slice().sort((a,b) => b.w - a.w).slice(0, 8);
    if(nb.length){ add('h4', 'Paling sering dikutip bersama'); list(nb.map(x => ({id:x.id, text:x.id + ' (×' + x.w + ') ' + refMap[x.id].text.slice(0, 70) + '…'}))); }
  } else if(paperMap[id]){
    const p = paperMap[id];
    add('h3', p.file); add('p', p.n_refs + ' referensi terbaca', 'meta');
    const cites = DATA.cites.filter(e => e.from === id).map(e => ({id:e.to, text:e.to + ' ' + refMap[e.to].text.slice(0, 80) + '…'}));
    add('h4', 'Referensi (yang dikutip ≥ 2 paper): ' + cites.length); list(cites);
  }
}

function setView(v){
  view = v; $('#vCo').classList.toggle('on', v === 'co'); $('#vCite').classList.toggle('on', v === 'cite');
  setSlider(); draw();
  $('#detail').innerHTML = '<p class="empty">Klik sebuah node untuk melihat detailnya.</p>';
}

$('#vCo').onclick = () => setView('co');
$('#vCite').onclick = () => setView('cite');
$('#minw').addEventListener('input', e => { $('#minwv').textContent = e.target.value; });
$('#minw').addEventListener('change', () => draw());
$('#physics').onclick = () => { frozen = !frozen; net.setOptions({physics:{enabled:!frozen}}); $('#physics').textContent = 'Physics: ' + (frozen ? 'beku' : 'aktif'); };
$('#fit').onclick = () => net.fit({animation:true});
$('#zin').onclick = () => net.moveTo({scale:net.getScale() * 1.3, animation:true});
$('#zout').onclick = () => net.moveTo({scale:net.getScale() / 1.3, animation:true});
$('#search').addEventListener('keydown', e => {
  if(e.key !== 'Enter') return;
  const q = e.target.value.trim().toLowerCase(); if(!q || !nodesDS) return;
  const ids = nodesDS.getIds();
  let id = ids.find(i => i.toLowerCase() === q) || ids.find(i => ((refMap[i] || paperMap[i] || {}).text || (paperMap[i] || {}).file || i).toLowerCase().includes(q));
  if(id) focusNode(id); else flash('Tidak ditemukan di tampilan saat ini.');
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if(DATA && DATA.nodes.length) draw(); });
setup();
</script>
</body>
</html>"""
    return template.replace("__GRAPH_DATA__", json.dumps(graph_data, ensure_ascii=False))


st.title("🕸️ Analisis Bibliometrik & Web PageRank")

tab_cocit, tab_pr = st.tabs(["Co-sitasi Referensi", "Web Crawling & PageRank"])

with tab_cocit:
    col_ctrl1, col_ctrl2 = st.columns([3, 1])
    with col_ctrl1:
        min_cited = st.number_input(
            "Minimum jumlah paper yang menyitasi referensi",
            min_value=1,
            max_value=20,
            value=2,
            step=1,
        )
    with col_ctrl2:
        st.write("")
        st.write("")
        if st.button("Jalankan Ulang Pipeline", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    try:
        res, graph_data = load_cocitation(min_cited=int(min_cited))

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Paper", res.get("n_papers", 0))
        m2.metric("Ref. Unik", res.get("n_unique_refs", 0))
        m3.metric("Node Co-sitasi", res.get("n_cocited_nodes", 0))
        m4.metric("Edge", res.get("n_edges", 0))
        m5.metric("Density", res.get("density", 0))

        st.subheader("Graf Jaringan Co-sitasi")
        if graph_data.get("nodes"):
            components.html(build_cocitation_graph_html(graph_data), height=800, scrolling=True)
        else:
            st.info("Tidak ada node co-sitasi pada threshold ini.")

        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Top Referensi")
            st.dataframe(pd.DataFrame(res.get("top_refs", [])), use_container_width=True, hide_index=True)
        with c2:
            st.subheader("Top Pasangan Co-sitasi")
            st.dataframe(pd.DataFrame(res.get("top_pairs", [])), use_container_width=True, hide_index=True)

        st.subheader("Klaster Komunitas")
        comms = res.get("communities", [])
        if comms:
            st.dataframe(
                pd.DataFrame([
                    {"Cluster": c["cluster"], "Ukuran": c["size"], "Anggota": ", ".join(c["members"])}
                    for c in comms
                ]),
                use_container_width=True,
                hide_index=True,
            )

        with st.expander("Unduh File Hasil"):
            dl1, dl2, dl3 = st.columns(3)
            for col, fname, mime in [
                (dl1, "edges.csv", "text/csv"),
                (dl2, "analysis.json", "application/json"),
                (dl3, "references.json", "application/json"),
            ]:
                fpath = OUT_DIR / fname
                if fpath.exists():
                    with col:
                        with open(fpath, "rb") as fh:
                            st.download_button(f"Unduh {fname}", fh.read(), file_name=fname, mime=mime)

        with st.expander("Status Ekstraksi PDF"):
            status = res.get("pdf_status", [])
            if isinstance(status, list):
                st.dataframe(pd.DataFrame(status), use_container_width=True, hide_index=True)
            elif isinstance(status, dict):
                st.dataframe(
                    pd.DataFrame([{"File": k, "Status": v} for k, v in status.items()]),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.write(status)
    except Exception as e:
        st.error(f"Pipeline co-sitasi gagal: {e}")

with tab_pr:
    with st.form("pagerank_form"):
        seed_url = st.text_input("URL Seed Website", placeholder="https://example.com")
        p1, p2 = st.columns(2)
        with p1:
            max_pages = st.number_input("Maks. Halaman", min_value=1, max_value=1000, value=200, step=10)
        with p2:
            max_depth = st.number_input("Maks. Kedalaman", min_value=1, max_value=4, value=2, step=1)
        submitted = st.form_submit_button("Mulai Crawling & Hitung PageRank")

    if submitted:
        if not seed_url.strip():
            st.warning("Masukkan URL Seed Website terlebih dahulu.")
        else:
            try:
                with st.spinner("Melakukan crawling dan menghitung PageRank..."):
                    pr_res = pagerank_pipeline.run_pagerank(
                        start_url=seed_url.strip(),
                        max_pages=int(max_pages),
                        damping=0.85,
                        max_depth=int(max_depth),
                    )
                st.session_state["pr_res"] = pr_res
            except Exception as e:
                st.error(f"Crawling/PageRank gagal: {e}")

    pr_res = st.session_state.get("pr_res")
    if pr_res:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Node", pr_res.get("n_nodes", 0))
        k2.metric("Edge", pr_res.get("n_edges", 0))
        k3.metric("Halaman OK", f"{pr_res.get('ok_pages', 0)}/{pr_res.get('total_pages', 0)}")
        k4.metric("Density", round(pr_res.get("density", 0), 4))

        if pr_res.get("top_node"):
            top = pr_res["top_node"]
            st.success(f"Top Node: **{top.get('Node', '')}** (PageRank: {top.get('PageRank', 0):.6f})")

        st.subheader("Visualisasi Graf PageRank")
        if pr_res.get("viewer_html"):
            components.html(pr_res["viewer_html"], height=640, scrolling=True)

        st.subheader("Ranking PageRank")
        st.dataframe(pd.DataFrame(pr_res.get("ranking", [])), use_container_width=True, hide_index=True)

        with st.expander("Log Crawling & Unduhan"):
            for line in pr_res.get("logs", []):
                st.text(line)
            dl1, dl2, dl3 = st.columns(3)
            for col, fname in [
                (dl1, "pagerank_ranking.csv"),
                (dl2, "pagerank_edges.csv"),
                (dl3, "pagerank_crawl_log.csv"),
            ]:
                fpath = OUT_DIR / fname
                if fpath.exists():
                    with col:
                        with open(fpath, "rb") as fh:
                            st.download_button(f"Unduh {fname}", fh.read(), file_name=fname, mime="text/csv")
