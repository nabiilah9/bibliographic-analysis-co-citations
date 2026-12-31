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
    graph_data = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path.exists() else {}
    return res, graph_data


def build_cocitation_graph_html(graph_data: dict) -> str:
    nodes_js = []
    palette = [
        "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6",
        "#06b6d4", "#ec4899", "#84cc16", "#f97316", "#6366f1",
    ]
    for n in graph_data.get("nodes", []):
        color = palette[n.get("cluster", 0) % len(palette)]
        title = f"{n['id']} (disitasi {n.get('cited', 0)} paper)\n{n.get('text', '')[:180]}"
        nodes_js.append({
            "id": n["id"],
            "label": n["id"],
            "value": max(1, n.get("deg", 1)),
            "color": color,
            "title": title,
        })

    edges_js = [
        {
            "from": e["from"],
            "to": e["to"],
            "value": e.get("w", 1),
            "title": f"Co-sitasi: {e.get('w', 1)}",
        }
        for e in graph_data.get("edges", [])
    ]

    return f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
  <style>
    body {{ margin: 0; font-family: sans-serif; }}
    #net {{ width: 100%; height: 560px; border: 1px solid #e5e7eb; border-radius: 8px; background: #ffffff; }}
  </style>
</head>
<body>
  <div id="net"></div>
  <script>
    const nodes = new vis.DataSet({json.dumps(nodes_js, ensure_ascii=False)});
    const edges = new vis.DataSet({json.dumps(edges_js, ensure_ascii=False)});
    const container = document.getElementById('net');
    const options = {{
      nodes: {{ shape: 'dot', font: {{ size: 12 }} }},
      edges: {{ color: {{ color: '#94a3b8', opacity: 0.65 }}, smooth: {{ type: 'continuous' }} }},
      physics: {{ stabilization: {{ iterations: 150 }}, barnesHut: {{ gravitationalConstant: -4000 }} }},
      interaction: {{ hover: true, tooltipDelay: 120 }}
    }};
    new vis.Network(container, {{ nodes, edges }}, options);
  </script>
</body>
</html>
"""


st.title("🕸️ Analisis Bibliometrik & Web PageRank")

tab_cocit, tab_pr = st.tabs(["Co-sitasi Referensi", "Web Crawling & PageRank"])

with tab_cocit:
    col_ctrl1, col_ctrl2 = st.columns([3, 1])
    with col_ctrl1:
        min_cited = st.number_input("Minimum jumlah paper yang menyitasi referensi", min_value=1, max_value=20, value=2, step=1)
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
            components.html(build_cocitation_graph_html(graph_data), height=580)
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
                    col.download_button(f"Unduh {fname}", fpath.read_bytes(), file_name=fname, mime=mime)

        with st.expander("Status Ekstraksi PDF"):
            status = res.get("pdf_status", {})
            if isinstance(status, dict):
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
