# Budapest Science Radar

Browsable site of recent papers (2024–2026) from Budapest science labs, with author profiles and startup-relevance scoring.

**Live site:** https://macat.github.io/budapest-science-radar/

## What's inside
- `index.html` — single-page app (no build step): search, filter by theme / lab / year, sort by startup score, newest, or citations. Tabs for Papers / Authors / Labs.
- `data/papers.json` — papers with title, abstract, authors, affiliations, journal, citations, themes, startup score + scout hint
- `data/authors.json` — aggregated author profiles (papers in set, affiliations, themes, Semantic Scholar totals when enriched)
- `data/labs.json` — curated Budapest labs (PPKE ITK, HUN-REN TTK/KOKI/Wigner/SZTAKI, ELTE, BME, Semmelweis, Óbuda, Femtonics/BrainVisionCenter, MindRove, Turbine, Oncompass…)
- `data/state.json` — enrichment run counter and batch history
- `scripts/harvest.py` — harvester. Each run processes one rotating batch query.

## Sources & scoring
Sources (no API key): Europe PMC (primary), Crossref, Semantic Scholar (author enrichment).
Startup score is a transparent heuristic: translational signals in title/abstract (device, sensor, wearable, decoding, clinical, prototype…), theme bonus (BCI/EMG > neuro > AI/quantum/robotics), plus citations. The “scout hint” on each paper is a hypothesis for follow-up, not a claim by the paper.

## Enrichment schedule
A scheduled agent run every 30 minutes executes the next batch:
```bash
python3 scripts/harvest.py --next --count-run
git add -A && git commit -m "Enrichment run" && git push
```
…for about 50 runs (~25 hours), then the schedule disables itself. Check `data/state.json` for `runs_completed`.

## Run locally
```bash
python3 scripts/harvest.py --batch 0
python3 -m http.server 8000   # then open http://localhost:8000
```
