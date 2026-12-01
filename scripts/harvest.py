#!/usr/bin/env python3
"""
Budapest Science Radar — harvester.
Each run processes ONE batch (rotating query), dedupes by DOI/id,
enriches authors, scores startup relevance, updates data/*.json.
Sources (no key required): Europe PMC, Crossref, Semantic Scholar.
Usage: python3 scripts/harvest.py [--batch N] [--next]
"""
import json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UA = {"User-Agent": "budapest-science-radar/1.0 (research for Attila Maczak)"}

BATCHES = [
    # author-targeted (Europe PMC AUTH + Budapest-relevant names)
    'AUTH:"Ulbert I" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Fekete Z" AND (neural OR implant OR electrode) AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Fiath R" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Rozsa B" AND (two-photon OR imaging OR brain) AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Hangya B" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Simor P" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Bodizs R" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Somogyvari Z" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Orban G" AND (neural OR cortical OR Bayesian) AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Laczko J" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Hegyi P" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Gali A" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Vidnyanszky Z" AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Marton G" AND (EEG OR EMG OR neural) AND PUB_YEAR:[2024 TO 2026]',
    'AUTH:"Komlosi G" AND PUB_YEAR:[2024 TO 2026]',
    # topic + Budapest affiliation
    'AFF:"Budapest" AND (EEG OR BCI OR "brain-computer") AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (EMG OR electromyography OR wearable) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (neural AND (probe OR electrode OR implant)) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND ("two-photon" OR "brain imaging" OR neuroimaging) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (sleep AND (EEG OR spindle OR cognition)) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Semmelweis" AND (artificial intelligence OR machine learning) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (quantum AND (sensor OR diamond OR qubit)) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (robotics OR "surgical robot") AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND ("drug discovery" OR "cell simulation" OR oncology) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND ("speech" AND (EEG OR silent OR neural)) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"SZTAKI" AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Wigner" AND Budapest AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (battery OR catalysis OR "energy storage") AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (microfluidics OR "lab-on-a-chip" OR sensor) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND ("deep learning" OR "machine learning") AND (medical OR clinical) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND PUB_YEAR:2025',
    'AFF:"Budapest" AND PUB_YEAR:2024',
    'AFF:"Hungary" AND (neuroscience OR neurotechnology) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (Alzheimer OR Parkinson OR epilepsy) AND PUB_YEAR:[2024 TO 2026]',
    'AFF:"Budapest" AND (prosthetic OR rehabilitation OR exoskeleton) AND PUB_YEAR:[2024 TO 2026]',
]

THEME_KEYWORDS = {
    "neuro": ["neural","brain","neuron","cortical","cortex","eeg","ecog","hippocamp","synap"],
    "bci": ["brain-computer","bci","brain-machine","neuroprosthetic","silent speech"],
    "emg": ["emg","electromyograph","myoelectric"],
    "ai": ["machine learning","deep learning","artificial intelligence","neural network","transformer","llm","generative"],
    "imaging": ["imaging","two-photon","microscop","mri","fmri","tomography"],
    "sleep": ["sleep","spindle","circadian"],
    "quantum": ["quantum","qubit","diamond defect","nv center","spintron"],
    "robotics": ["robot","exoskeleton","prosthetic"],
    "medtech": ["clinical","patient","diagnos","therap","disease","cancer","diabetes","cardio"],
    "drug-discovery": ["drug","compound","inhibitor","cell line","oncology","pharma"],
    "materials": ["material","nanoparticle","graphene","polymer","catalyst","battery","perovskite"],
    "speech": ["speech","language","phonetic"],
}
STARTUP_SIGNALS = ["device","sensor","wearable","implant","electrode","algorithm","software","platform",
                   "real-time","portable","clinical trial","patient","diagnostic","prototype","framework",
                   "dataset","open-source","pipeline","interface","prosthetic","stimulation","decoding"]

def get_json(url, timeout=90, attempts=3):
    """Fetch JSON with retries — Europe PMC occasionally times out (~2 failures
    in the first 31 runs); a run should retry internally instead of failing."""
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            last = e
            if i < attempts - 1:
                time.sleep(5 * (i + 1))
    raise last

def themes_for(text):
    t = text.lower(); out=[]
    for theme, kws in THEME_KEYWORDS.items():
        if any(k in t for k in kws): out.append(theme)
    return out or ["general"]

def startup_score(title, abstract, cited):
    text = (title+" "+abstract).lower()
    score = 20
    hits = [s for s in STARTUP_SIGNALS if s in text]
    score += min(35, len(hits)*5)
    th = themes_for(text)
    if any(x in th for x in ("bci","emg")): score += 20
    elif "neuro" in th: score += 12
    if any(x in th for x in ("ai","quantum","robotics")): score += 8
    score += min(15, (cited or 0)//3)
    return max(5, min(98, score)), hits

IDEA_HINTS = {
    "bci": "Interface play: turn the decoding/interface result into a BCI product or dev-kit.",
    "emg": "Wearable play: EMG sensing + decoding could become a gesture / rehab product.",
    "neuro": "Neurotech play: method or device could seed a research tool or clinical spinout.",
    "ai": "Software play: model/pipeline could be productised as an API or vertical SaaS.",
    "imaging": "Imaging play: hardware/method could become a research-tool or diagnostics product.",
    "sleep": "Sleep play: analytics could become consumer/clinical sleep product.",
    "quantum": "Deep-tech play: sensing/compute IP — long horizon, high defensibility.",
    "robotics": "Robotics play: control/hardware could become medtech or automation product.",
    "medtech": "Clinical play: needs validation + regulatory path, but clear buyer if it works.",
    "drug-discovery": "Bio play: platform/compound angle — partner with pharma rather than solo.",
    "materials": "Materials play: process/material IP with industrial licensing potential.",
    "speech": "Speech-interface play: silent/alternative speech input product angle.",
    "general": "Scout note: interesting science — watch the lab for follow-on translational work.",
}
INNOVATION_SIGNALS = ["novel","first-in","first in","first demonstration","unprecedented","breakthrough",
    "we propose","we develop","we introduce","we present a new","new method","new approach","new framework",
    "new platform","state-of-the-art","outperform","paradigm","pioneering","cutting-edge","proof-of-concept","proof of concept"]
IMPORTANCE_SIGNALS = ["patient","clinical trial","randomized","mortality","survival","treatment","diagnos",
    "guideline","public health","burden","prevalence","cohort","meta-analysis","systematic review","large-scale"]
COMPUTE_SIGNALS = ["gpu","supercomput","high-performance computing","hpc","monte carlo","molecular dynamics",
    "simulation","tensor network","density functional","dft","deep learning","neural network","transformer",
    "large language","training data","dataset","benchmark","finite element","computational model","algorithm"]
SPECIALITY_TERMS = ["receptor","isoform","allele","genotype","spindle","two-photon","µecog","ecog","electrode array",
    "optogenetic","chemogenetic","photometry","spike sorting","source localization","connectome","organoid",
    "cryo-em","mass spectrometry","nmr","raman","plasmon","perovskite","qubit","waveguide","catheter","stent"]

def compute_ratings(paper, theme_counts=None):
    """Four 1-10 ratings, transparent heuristics over title+abstract+citations.
    Innovation: novelty language. Importance: citations + clinical/population impact language.
    Speciality: technical-term density + how rare the paper's themes are in the corpus.
    Compute need: simulation / ML / HPC signals (10 = cannot do this without serious compute)."""
    text = (paper.get("title","")+" "+paper.get("abstract","")).lower()
    cited = paper.get("cited_by") or 0
    themes = paper.get("themes",[])
    innov_hits = sum(1 for s in INNOVATION_SIGNALS if s in text)
    innovation = 3 + min(5, innov_hits) + (1 if paper.get("year",0) >= 2026 else 0)
    if any(t in themes for t in ("bci","emg")): innovation += 1
    imp_hits = sum(1 for s in IMPORTANCE_SIGNALS if s in text)
    importance = 2 + min(3, imp_hits) + min(4, cited // 5) + (1 if "review" in paper.get("title","").lower() else 0)
    spec_hits = sum(1 for s in SPECIALITY_TERMS if s in text)
    speciality = 3 + min(4, spec_hits)
    if theme_counts and themes:
        rarest = min(theme_counts.get(t, 50) for t in themes)
        if rarest <= 8: speciality += 2
        elif rarest <= 25: speciality += 1
    comp_hits = sum(1 for s in COMPUTE_SIGNALS if s in text)
    compute = 2 + min(4, comp_hits)
    if "ai" in themes: compute += 2
    if "quantum" in themes and ("simulation" in text or "tensor" in text): compute += 2
    if "imaging" in themes and ("reconstruction" in text or "segmentation" in text): compute += 1
    clamp = lambda v: max(1, min(10, int(round(v))))
    return {"innovation": clamp(innovation), "importance": clamp(importance),
            "speciality": clamp(speciality), "compute": clamp(compute)}

def recompute_all_ratings(papers):
    from collections import Counter
    counts = Counter(t for p in papers for t in p.get("themes",[]))
    for p in papers:
        p["ratings"] = compute_ratings(p, counts)
    return papers

def idea_hint(themes):
    for t in themes:
        if t in IDEA_HINTS: return IDEA_HINTS[t]
    return IDEA_HINTS["general"]

def fetch_europepmc(query, page=25):
    q = urllib.parse.quote(query)
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={q}&format=json&pageSize={page}&resultType=core"
    data = get_json(url)
    papers=[]
    for r in data.get("resultList",{}).get("result",[]):
        title = (r.get("title") or "").strip().rstrip(".")
        if not title: continue
        abstract = re.sub(r"<[^>]+>","", r.get("abstractText") or "")
        authors=[]
        affs=set()
        for a in (r.get("authorList") or {}).get("author",[]):
            authors.append(a.get("fullName",""))
            for d in (a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation",[]):
                affs.add(d.get("affiliation",""))
        year = r.get("pubYear")
        try: year=int(year)
        except: continue
        if year < 2024 or year > 2026: continue
        cited = r.get("citedByCount") or 0
        text = title+" "+abstract
        th = themes_for(text)
        score, hits = startup_score(title, abstract, cited)
        papers.append({
            "id": r.get("doi") or r.get("id"),
            "doi": r.get("doi"),
            "title": title,
            "abstract": abstract[:1400],
            "authors": [a for a in authors if a],
            "affiliations": sorted(affs)[:4],
            "year": year,
            "journal": r.get("journalInfo",{}).get("journal",{}).get("title") or r.get("source",""),
            "cited_by": cited,
            "url": f"https://doi.org/{r.get('doi')}" if r.get("doi") else f"https://europepmc.org/article/MED/{r.get('id')}",
            "source": "Europe PMC",
            "themes": th,
            "startup_score": score,
            "startup_signals": hits,
            "startup_hint": idea_hint(th),
        })
    return papers

def load(name, default):
    p = DATA/name
    return json.loads(p.read_text()) if p.exists() else default
def save(name, obj):
    (DATA/name).write_text(json.dumps(obj, ensure_ascii=False, indent=1))

def enrich_authors(authors_index, limit=4):
    """Best-effort Semantic Scholar lookup for the most frequent not-yet-enriched authors."""
    cands = sorted([a for a in authors_index.values() if not a.get("s2_checked")],
                   key=lambda a: -len(a.get("papers",[])))[:limit]
    for a in cands:
        try:
            q = urllib.parse.quote(a["name"])
            d = get_json(f"https://api.semanticscholar.org/graph/v1/author/search?query={q}&fields=name,paperCount,citationCount,homepage")
            if d.get("data"):
                best = d["data"][0]
                a["s2_paper_count"] = best.get("paperCount")
                a["s2_citation_count"] = best.get("citationCount")
                if best.get("homepage"): a["homepage"] = best["homepage"]
            a["s2_checked"] = True
            time.sleep(1.2)
        except Exception as e:
            a["s2_checked"] = True; a["s2_error"] = str(e)[:120]

def main():
    args = sys.argv[1:]
    if "--ratings-only" in args:
        papers = recompute_all_ratings(load("papers.json", []))
        save("papers.json", papers)
        print(f"Ratings backfilled for {len(papers)} papers.")
        return
    state = load("state.json", {"runs_completed":0, "next_batch":0, "total_papers":0, "history":[]})
    if "--next" in args:
        batch = state.get("next_batch",0) % len(BATCHES)
    elif "--batch" in args:
        batch = int(args[args.index("--batch")+1]) % len(BATCHES)
    else:
        batch = 0
    query = BATCHES[batch]
    print(f"Batch {batch}: {query}")
    papers = load("papers.json", [])
    seen = {p["id"] for p in papers}
    fetched = fetch_europepmc(query)
    # Budapest-link filter: for AFF batches, drop papers whose affiliations are
    # present, non-Hungarian, and contain no known Budapest-lab author.
    KNOWN = ["ulbert","fekete","fiáth","fiath","rózsa","rozsa","simor","bódizs","bodizs","somogyvári","orbán","orban","laczkó","hegyi","gali","vidnyánszky","márton","marton","hangya","komlósi","köllőd","csapó","haidegger","galambos","zimborás"]
    def link(p):
        aff = " ".join(p["affiliations"]).lower()
        if "hungar" in aff or "budapest" in aff: return "strong"
        if any(s in " ".join(p["authors"]).lower() for s in KNOWN): return "author"
        return "unknown" if not p["affiliations"] else "weak"
    new = []
    for p in fetched:
        p["budapest_link"] = link(p)
        if p["id"] in seen: continue
        if query.startswith("AFF:") and p["budapest_link"] == "weak": continue
        new.append(p)
    papers.extend(new)
    papers = recompute_all_ratings(papers)
    papers.sort(key=lambda p: (-p["year"], -p["startup_score"]))
    save("papers.json", papers)
    # authors index
    authors = {}
    for p in papers:
        for name in p["authors"]:
            a = authors.setdefault(name, {"name":name, "papers":[], "affiliations":[], "themes":[], "total_cited_in_set":0})
            a["papers"].append(p["id"]); a["total_cited_in_set"] += p.get("cited_by") or 0
            for af in p["affiliations"]:
                if af not in a["affiliations"]: a["affiliations"].append(af)
            for t in p["themes"]:
                if t not in a["themes"]: a["themes"].append(t)
    old = {a["name"]: a for a in load("authors.json", [])}
    for name, a in authors.items():
        if name in old:
            for k in ("s2_paper_count","s2_citation_count","homepage","s2_checked","notes"):
                if k in old[name]: a[k]=old[name][k]
    notes = load("people_notes.json", {})
    for name, a in authors.items():
        for key, note in notes.items():
            # Europe PMC names look like "Ulbert I" / "Fekete Z"
            if name.lower().startswith(key.split()[0].lower()) or key.lower() in name.lower():
                a["notes"] = note; break
    enrich_authors(authors)
    save("authors.json", sorted(authors.values(), key=lambda a: -len(a["papers"])))
    state["next_batch"] = (batch+1) % len(BATCHES)
    if "--count-run" in args: state["runs_completed"] = state.get("runs_completed",0)+1
    state["total_papers"] = len(papers)
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    state["history"] = (state.get("history",[])+[{"batch":batch,"query":query,"added":len(new),"at":state["last_run"]}])[-80:]
    save("state.json", state)
    print(f"Added {len(new)} new papers. Total {len(papers)}. Authors {len(authors)}.")

if __name__ == "__main__":
    main()
