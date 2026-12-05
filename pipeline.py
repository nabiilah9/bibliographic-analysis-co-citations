"""Ekstrak referensi dari PDF -> graf co-sitasi -> analisis -> graph.json untuk web."""
import json, re, itertools
from collections import defaultdict
from pathlib import Path

import fitz  # PyMuPDF
import networkx as nx
from rapidfuzz import fuzz, process

PDF_DIR, OUT_DIR = Path("pdfs"), Path("output")

HEAD = re.compile(
    r"^\s*(?:\d{1,2}\.?|[IVX]{1,5}\.?)?\s*"
    r"(references?|daftar\s+pustaka|daftar\s+referensi|referensi|bibliography|literature\s+cited)"
    r"\s*:?\s*$", re.I | re.M)
DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
NUM_START = re.compile(r"^\s*(\[\d+\]|\d{1,3}[.)]\s)")
AUTHOR_START = re.compile(r"^[A-Z][A-Za-z\-']+,\s+(?:[A-Z]\.|[A-Z][a-z]+)")


def pdf_text(path):
    with fitz.open(path) as doc:
        if doc.needs_pass:
            doc.authenticate("")
        return "\n".join(p.get_text() for p in doc)


def reference_section(text):
    m = list(HEAD.finditer(text))
    return text[m[-1].end():] if m else ""   # heading "References" terakhir


def split_references(section):
    lines = [l.strip() for l in section.splitlines() if l.strip()]
    numbered = sum(bool(NUM_START.match(l)) for l in lines) >= 3
    refs, cur = [], []
    for l in lines:
        is_new = bool(NUM_START.match(l)) if numbered else bool(AUTHOR_START.match(l))
        if is_new and cur:
            refs.append(" ".join(cur)); cur = []
        cur.append(l)
    if cur:
        refs.append(" ".join(cur))
    refs = [NUM_START.sub("", r, 1).strip() for r in refs]
    return [r for r in refs if len(r) > 30]


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()


def extract_all():
    """Semua file *.pdf (huruf besar/kecil) dihitung; yang gagal tetap tercatat di status."""
    papers, status = {}, []
    files = sorted(p for p in PDF_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    for pdf in files:
        try:
            refs = split_references(reference_section(pdf_text(pdf)))
            papers[pdf.name] = refs
            status.append({"file": pdf.name, "n_refs": len(refs),
                           "status": "ok" if refs else "daftar pustaka tidak terdeteksi"})
        except Exception as e:  # PDF rusak / terenkripsi / dll.
            papers[pdf.name] = []
            status.append({"file": pdf.name, "n_refs": 0, "status": f"error: {e}"})
    return papers, status


def canonicalize(papers, threshold=88):
    """Samakan referensi yang sama antar paper (DOI dulu, lalu fuzzy match)."""
    canon, by_doi, norms = [], {}, []
    paper_refs = {}
    for name, refs in papers.items():
        ids = set()
        for r in refs:
            d = DOI.search(r)
            doi = d.group(0).rstrip(".,;)").lower() if d else None
            if doi and doi in by_doi:
                idx = by_doi[doi]
            else:
                n = norm(r)
                hit = process.extractOne(n, norms, scorer=fuzz.token_set_ratio,
                                         score_cutoff=threshold) if norms else None
                if hit:
                    idx = hit[2]
                else:
                    canon.append(r); norms.append(n); idx = len(canon) - 1
                if doi:
                    by_doi[doi] = idx
            ids.add(idx)
        paper_refs[name] = ids
    return canon, paper_refs


def build_graph(canon, paper_refs, min_cited=2):
    cited_by = defaultdict(set)
    for p, ids in paper_refs.items():
        for i in ids:
            cited_by[i].add(p)
    keep = {i for i, ps in cited_by.items() if len(ps) >= min_cited}
    G = nx.Graph()
    for i in keep:
        G.add_node(i, cited=len(cited_by[i]))
    for p, ids in paper_refs.items():          # co-sitasi: muncul bersama di 1 paper
        for a, b in itertools.combinations(sorted(ids & keep), 2):
            if G.has_edge(a, b):
                G[a][b]["weight"] += 1
            else:
                G.add_edge(a, b, weight=1)
    return G


def analyze(G, canon, paper_refs):
    comms = list(nx.algorithms.community.greedy_modularity_communities(G, weight="weight")) if G.number_of_edges() else []
    deg = dict(G.degree(weight="weight"))
    btw = nx.betweenness_centrality(G) if G.number_of_nodes() else {}
    t = lambda i: canon[i][:200]
    res = {
        "n_papers": len(paper_refs),
        "n_unique_refs": len(canon),
        "n_cocited_nodes": G.number_of_nodes(),
        "n_edges": G.number_of_edges(),
        "density": round(nx.density(G), 4) if G.number_of_nodes() > 1 else 0,
        "top_pairs": [{"ref_a": f"R{a}", "text_a": t(a), "ref_b": f"R{b}", "text_b": t(b),
                       "cocitation": d["weight"]}
                      for a, b, d in sorted(G.edges(data=True), key=lambda e: -e[2]["weight"])[:15]],
        "top_refs": [{"ref": f"R{i}", "text": t(i), "cited_by": G.nodes[i]["cited"],
                      "weighted_degree": w, "betweenness": round(btw.get(i, 0), 4)}
                     for i, w in sorted(deg.items(), key=lambda x: -x[1])[:15]],
        "communities": [{"cluster": k + 1, "size": len(c), "members": [f"R{i}" for i in sorted(c)][:20]}
                        for k, c in enumerate(comms)],
    }
    return res, {i: k for k, c in enumerate(comms) for i in c}


def export_graph(G, canon, paper_refs, cluster, path):
    """Data untuk tampilan interaktif: jaringan co-sitasi (tak berarah) dan sitasi (paper -> referensi)."""
    deg = dict(G.degree(weight="weight"))
    cited_by = defaultdict(list)
    for p, ids in paper_refs.items():
        for i in ids:
            cited_by[i].append(p)
    data = {
        "nodes": [{"id": f"R{i}", "text": canon[i], "cited": len(cited_by[i]),
                   "papers": sorted(cited_by[i]), "deg": deg.get(i, 0), "cluster": cluster.get(i, 0)}
                  for i in G.nodes],
        "edges": [{"from": f"R{a}", "to": f"R{b}", "w": d["weight"]} for a, b, d in G.edges(data=True)],
        "papers": [{"id": "P:" + p, "file": p,
                    "label": (p[:-4] if p.lower().endswith(".pdf") else p)[:22], "n_refs": len(ids)}
                   for p, ids in paper_refs.items()],
        "cites": [{"from": "P:" + p, "to": f"R{i}"}
                  for p, ids in paper_refs.items() for i in sorted(ids) if i in G],
    }
    path.write_text(json.dumps(data, ensure_ascii=False))


def run(min_cited=2):
    OUT_DIR.mkdir(exist_ok=True)
    papers, status = extract_all()
    (OUT_DIR / "references.json").write_text(json.dumps(papers, ensure_ascii=False, indent=2))
    canon, paper_refs = canonicalize(papers)
    G = build_graph(canon, paper_refs, min_cited)
    res, cluster = analyze(G, canon, paper_refs)
    res["pdf_status"] = status
    res["n_papers_with_refs"] = sum(1 for r in papers.values() if r)
    (OUT_DIR / "analysis.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    with open(OUT_DIR / "edges.csv", "w", encoding="utf-8") as f:
        f.write("source,target,cocitation\n")
        for a, b, d in G.edges(data=True):
            f.write(f"R{a},R{b},{d['weight']}\n")
    export_graph(G, canon, paper_refs, cluster, OUT_DIR / "graph.json")
    return res


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2)[:3000])
