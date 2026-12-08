"""Pipeline Web Crawling & Analisis PageRank untuk Flask."""
import json
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import networkx as nx
import numpy as np
import pandas as pd
import plotly.express as px
import requests
from bs4 import BeautifulSoup
from scipy.sparse import csr_matrix

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
D3_CDN = "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PageRankCrawler/1.0; student-project)"}
SKIP_EXT = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".pdf", ".zip", ".rar", ".gz",
    ".mp3", ".mp4", ".avi", ".mov", ".css", ".js", ".xml", ".json", ".doc", ".docx", ".xls",
    ".xlsx", ".ppt", ".pptx", ".exe", ".dmg", ".apk", ".woff", ".woff2",
)

LEVEL = "Domain (antarwebsite)"
MAX_PAGES = 1000
MAX_LINKS = 200
MAX_PER_DOMAIN = 200
FOLLOW_EXTERNAL = True
STRIP_QUERY = True
RESPECT_ROBOTS = True
WORKERS = 16
TIMEOUT = 30
DELAY = 0.0
DAMPING = 0.85
VIEWER_NODES = 1500


def find_viewer_dir():
    """Cari folder viewer (index.html, style.css, app.js) jika tersedia."""
    candidates = [
        BASE_DIR / "viewer",
        BASE_DIR / "web-viewer",
        BASE_DIR / "graph" / "web-viewer",
        BASE_DIR / "graph" / "viewer",
        BASE_DIR.parent / "viewer",
        BASE_DIR.parent / "web-viewer",
    ]
    for c in candidates:
        if all((c / f).exists() for f in ("index.html", "style.css", "app.js")):
            return c
    return None


VIEWER_DIR = find_viewer_dir()


# ============================================================================ URL
def normalize_url(url, strip_query=True):
    try:
        url, _ = urldefrag(url.strip())
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.netloc:
            return None
        if p.path.lower().endswith(SKIP_EXT):
            return None
        return urlunparse((
            p.scheme,
            p.netloc.lower(),
            p.path.rstrip("/") or "/",
            "",
            "" if strip_query else p.query,
            "",
        ))
    except ValueError:
        return None


def ensure_scheme(url):
    url = (url or "").strip()
    return url if "://" in url or not url else "https://" + url


def domain_of(url):
    host = urlparse(url if "://" in url else "//" + url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# ============================================================================ Crawler
def fetch_links(url, timeout, delay, strip_query):
    try:
        if delay:
            time.sleep(delay)
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if r.status_code != 200:
            return [], f"HTTP {r.status_code}"
        if "html" not in r.headers.get("Content-Type", "").lower():
            return [], "Bukan HTML"
        soup = BeautifulSoup(r.text, "html.parser")
        links = []
        for a in soup.find_all("a", href=True):
            n = normalize_url(urljoin(r.url, a["href"]), strip_query)
            if n and n != url:
                links.append(n)
        return list(dict.fromkeys(links)), "OK"
    except requests.RequestException as e:
        return [], type(e).__name__


def make_robots_checker(timeout):
    cache = {}

    def allowed(url):
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in cache:
            rp = RobotFileParser()
            try:
                r = requests.get(base + "/robots.txt", headers=HEADERS, timeout=timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except requests.RequestException:
                rp.parse([])
            cache[base] = rp
        return cache[base].can_fetch(HEADERS["User-Agent"], url)

    return allowed


def crawl(cfg, on_progress=None):
    seed = normalize_url(ensure_scheme(cfg["seed"]), cfg["strip_query"])
    if not seed:
        raise ValueError("URL seed tidak valid. Gunakan format https://contoh.com")
    seed_dom = domain_of(seed)
    allowed = make_robots_checker(cfg["timeout"]) if cfg["respect_robots"] else None

    depth_of, edges, pages = {seed: 0}, set(), []
    per_domain = defaultdict(int)
    frontier, crawled = [seed], 0

    for depth in range(cfg["max_depth"]):
        batch = []
        for u in frontier:
            if crawled + len(batch) >= cfg["max_pages"]:
                break
            d = domain_of(u)
            if per_domain[d] >= cfg["max_per_domain"]:
                continue
            if allowed and not allowed(u):
                pages.append({"url": u, "depth": depth, "status": "Diblokir robots.txt", "out_links": 0})
                continue
            per_domain[d] += 1
            batch.append(u)
        if not batch:
            break

        with ThreadPoolExecutor(max_workers=cfg["workers"]) as ex:
            results = list(
                ex.map(lambda u: fetch_links(u, cfg["timeout"], cfg["delay"], cfg["strip_query"]), batch)
            )

        nxt = []
        for u, (links, status) in zip(batch, results):
            crawled += 1
            links = links[: cfg["max_links"]]
            pages.append({"url": u, "depth": depth, "status": status, "out_links": len(links)})
            for v in links:
                edges.add((u, v))
                if v not in depth_of:
                    depth_of[v] = depth + 1
                    if cfg["follow_external"] or domain_of(v) == seed_dom:
                        nxt.append(v)
        frontier = nxt
        if on_progress:
            on_progress(depth + 1, cfg["max_depth"], crawled, len(edges))

    return {
        "source": "crawl",
        "seed": seed,
        "edges": sorted(edges),
        "pages": pages,
        "depth_of": depth_of,
        "max_depth": cfg["max_depth"],
    }


# ============================================================================ Graph & PageRank
def build_graph(edges, depth_of):
    G = nx.DiGraph()
    node_depth, internal = {}, defaultdict(int)
    for u, v in edges:
        a, b = domain_of(u), domain_of(v)
        if a != b:
            G.add_edge(a, b)
        else:
            internal[a] += 1
    for url, d in depth_of.items():
        dom = domain_of(url)
        node_depth[dom] = min(d, node_depth.get(dom, d))
    G.add_nodes_from(node_depth)
    return G, node_depth, internal


def pagerank_power(G, damping=0.85, tol=1e-10, max_iter=200):
    nodes = list(G.nodes())
    n = len(nodes)
    idx = {u: i for i, u in enumerate(nodes)}
    src = np.array([idx[u] for u, _ in G.edges()], dtype=int)
    dst = np.array([idx[v] for _, v in G.edges()], dtype=int)
    out_deg = np.bincount(src, minlength=n).astype(float)
    M = csr_matrix((1.0 / out_deg[src], (dst, src)), shape=(n, n))
    dangling = out_deg == 0
    r = np.full(n, 1.0 / n)
    history = []
    for it in range(1, max_iter + 1):
        new = damping * (M @ r + r[dangling].sum() / n) + (1 - damping) / n
        delta = float(np.abs(new - r).sum())
        history.append(delta)
        r = new
        if delta < tol:
            break
    return dict(zip(nodes, r)), it, history


def detect_communities(G, seed=42):
    comms = sorted(nx.community.louvain_communities(G.to_undirected(), seed=seed), key=len, reverse=True)
    return {n: i for i, c in enumerate(comms) for n in c}, comms


def analyze(edges, depth_of, damping, viewer_nodes):
    G, node_depth, internal = build_graph(edges, depth_of)
    if G.number_of_nodes() == 0:
        return None
    pr, iters, history = pagerank_power(G, damping)
    ref = nx.pagerank(G, alpha=damping, tol=1e-10)
    max_diff = max(abs(pr[n] - ref[n]) for n in G.nodes())

    order = sorted(G.nodes(), key=lambda n: -pr[n])
    H = G.subgraph(order[:viewer_nodes]).copy()
    H.remove_nodes_from([n for n in nx.isolates(H) if node_depth.get(n) != 0])
    comm_of, _ = detect_communities(H)

    rank = pd.DataFrame({
        "Node": list(pr),
        "PageRank": list(pr.values()),
        "In-degree": [G.in_degree(n) for n in pr],
        "Out-degree": [G.out_degree(n) for n in pr],
        "Tautan internal": [internal.get(n, 0) for n in pr],
        "Kedalaman": [node_depth.get(n) for n in pr],
    }).sort_values("PageRank", ascending=False).reset_index(drop=True)
    rank.insert(0, "Peringkat", rank.index + 1)

    viewer = {
        "meta": {
            "level": LEVEL,
            "damping": damping,
            "n_nodes": H.number_of_nodes(),
            "n_edges": H.number_of_edges(),
        },
        "nodes": [
            {
                "id": n,
                "pagerank": round(float(pr[n]), 8),
                "in_degree": H.in_degree(n),
                "out_degree": H.out_degree(n),
                "community": comm_of[n],
                "depth": node_depth.get(n),
            }
            for n in sorted(H.nodes(), key=lambda n: -pr[n])
        ],
        "edges": [{"source": u, "target": v} for u, v in H.edges()],
    }
    return {
        "rank": rank,
        "iters": iters,
        "history": history,
        "max_diff": max_diff,
        "n_nodes": G.number_of_nodes(),
        "n_edges": G.number_of_edges(),
        "density": nx.density(G),
        "viewer": viewer,
        "edge_list": list(G.edges()),
    }


# ============================================================================ Viewer
@lru_cache(maxsize=1)
def viewer_assets():
    if VIEWER_DIR is None:
        return None
    names = {"html": "index.html", "css": "style.css", "js": "app.js"}
    assets = {k: (VIEWER_DIR / v).read_text(encoding="utf-8") for k, v in names.items()}
    if "__GRAPH_DATA__" not in assets["js"]:
        return None
    d3_file = VIEWER_DIR / "vendor" / "d3.min.js"
    assets["d3"] = d3_file.read_text(encoding="utf-8") if d3_file.exists() else None
    return assets


def build_viewer_html(data):
    a = viewer_assets()
    if a is None:
        return None
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = a["html"]
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{a['css']}</style>")
    d3_tag = f"<script>{a['d3']}</script>" if a["d3"] else f'<script src="{D3_CDN}"></script>'
    html = html.replace('<script src="vendor/d3.min.js"></script>', d3_tag)
    html = html.replace(
        '<script src="app.js"></script>',
        f"<script>window.__GRAPH_DATA__={payload};</script><script>{a['js']}</script>",
    )
    return html


# ============================================================================ Entry Point Flask
def run_pagerank(start_url: str, max_pages: int = MAX_PAGES, damping: float = DAMPING, max_depth: int = 2):
    cfg = dict(
        seed=start_url,
        max_depth=max_depth,
        max_pages=max_pages,
        max_links=MAX_LINKS,
        max_per_domain=MAX_PER_DOMAIN,
        follow_external=FOLLOW_EXTERNAL,
        strip_query=STRIP_QUERY,
        respect_robots=RESPECT_ROBOTS,
        workers=WORKERS,
        timeout=TIMEOUT,
        delay=DELAY,
    )

    logs = []

    def on_progress(done, total, crawled, n_edges):
        logs.append(f"Level {done}/{total} selesai · {crawled} halaman dikunjungi · {n_edges} tautan ditemukan")

    crawl_res = crawl(cfg, on_progress)
    res = analyze(crawl_res["edges"], crawl_res["depth_of"], damping, VIEWER_NODES)
    if res is None:
        raise ValueError("Tidak ada tautan antar website. Coba naikkan kedalaman crawling atau gunakan seed lain.")

    rank_df = res["rank"]
    pages_df = pd.DataFrame(crawl_res["pages"])
    edge_df = pd.DataFrame(res["edge_list"], columns=["source", "target"])

    # Simpan file unduhan ke folder output/ agar bisa diakses lewat route /output/<path:f>
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    rank_df.to_csv(OUTPUT_DIR / "pagerank_ranking.csv", index=False)
    edge_df.to_csv(OUTPUT_DIR / "pagerank_edges.csv", index=False)
    pages_df.to_csv(OUTPUT_DIR / "pagerank_crawl_log.csv", index=False)
    (OUTPUT_DIR / "pagerank_graph.json").write_text(
        json.dumps(res["viewer"], ensure_ascii=False), encoding="utf-8"
    )

    # Grafik Top 15 PageRank (Plotly)
    fig_bar = px.bar(
        rank_df.head(15).iloc[::-1],
        x="PageRank",
        y="Node",
        orientation="h",
        color="PageRank",
        color_continuous_scale="Viridis",
        title="Top 15 PageRank",
    )
    fig_bar.update_layout(height=520, coloraxis_showscale=False, yaxis_title=None)
    plot_html = fig_bar.to_html(full_html=False, include_plotlyjs="cdn")

    # Grafik konvergensi PageRank
    fig_conv = px.line(
        y=res["history"],
        labels={"x": "Iterasi", "y": "Delta konvergensi"},
        title="Konvergensi Power Iteration",
    )
    fig_conv.update_layout(height=320)
    convergence_html = fig_conv.to_html(full_html=False, include_plotlyjs=False)

    ok_pages = int((pages_df["status"] == "OK").sum()) if len(pages_df) else 0
    ranking_records = rank_df.to_dict(orient="records")

    return {
        "seed": crawl_res["seed"],
        "max_depth": max_depth,
        "logs": logs,
        "n_nodes": res["n_nodes"],
        "n_edges": res["n_edges"],
        "ok_pages": ok_pages,
        "total_pages": len(pages_df),
        "density": res["density"],
        "iters": res["iters"],
        "max_diff": res["max_diff"],
        "top_node": ranking_records[0] if ranking_records else None,
        "other_top": ranking_records[1:3],
        "ranking": ranking_records,
        "pages": crawl_res["pages"],
        "edges": edge_df.to_dict(orient="records"),
        "plot_html": plot_html,
        "convergence_html": convergence_html,
        "viewer_html": build_viewer_html(res["viewer"]),
    }