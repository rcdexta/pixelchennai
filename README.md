# Pixel Chennai

All of Greater Chennai, Ennore to Mahabalipuram, as one zoomable isometric map of diffusion art:
**[pixelchennai.com](https://pixelchennai.com)**

This repo is everything that made it: the pipeline that turns open map data into a painted map, the local viewer, and
the live site's code. Want one for your city? Point your coding agent at **[STARTER_AGENTS.md](STARTER_AGENTS.md)**.

## How it's made

1. **Open data, drawn plain.** OpenStreetMap and Overture building footprints, Google Open Buildings heights and
   Meta/WRI tree canopy are drawn as a plain isometric map at 4 pixels per metre. This drawing is the truth: every
   building, road and shoreline is where the data says.
2. **Painted by AI, tile by tile.** About 16,000 overlapping tiles are painted over the drawing by Google's Gemini image
   model (Nano Banana) through the Batch API. Each tile is checked against the drawing and retried if the AI invented
   water, built on a park or copied its style image.
3. **Stitched and served.** Tiles are stitched with rules for seams, water and open ground, cut into a deep-zoom
   pyramid, and served from Cloudflare R2. The site runs on [agent.cloud](https://agent.cloud), where visitors can
   report a fault and the map repaints that spot by itself.

## What's here

| Path | What |
|---|---|
| `osm_extract.py`, `region_x.py`, `heights_x.py`, `canopy_x.py`, `beach_x.py`, `pois_x.py`, `refs_x.py` | Get and prepare the data |
| `proj.py`, `render.py` | The isometric projection and the plain drawing |
| `ai_city.py`, `ai_tile.py`, `ai_checks.py` | The AI painting run, one-tile tests, and the checks |
| `edge_x.py`, `tile.py`, `finish_x6.sh`, `regrade_x6.sh` | Finishing, the tile pyramid |
| `viewer_data.py`, `serve.py`, `out/` | Places, search and the local viewer |
| `seam_audit.py`, `ref_leak.py`, `qa/` | Tools for finding problems |
| `site/` | The live site: an agent.cloud app with the viewer, visitor counter, reports, memory pins and self-repair |
| `data/`, `data_x/`, `data_x6/` | Overpass queries and Chennai's outlines |

Generated data, renders and tiles are not in the repo (they run to hundreds of GB). The scripts rebuild them.

## Quick start

```sh
uv sync
export GEMINI_API_KEY=...
uv run python serve.py        # then open http://127.0.0.1:8793/x6.html once you have tiles
```

Then follow [STARTER_AGENTS.md](STARTER_AGENTS.md) step by step.

## Licence and credits

Code: MIT ([LICENSE](LICENSE)); `site/` began from agent.cloud's MIT-licensed starter ([site/STARTER-LICENSE](site/STARTER-LICENSE)).
Data and fonts come with their own licences: see [ATTRIBUTION.md](ATTRIBUTION.md). The painted map itself is not in this
repo.

Built by [@rcdexta](https://x.com/rcdexta), with a lot of help from coding agents. Inspired by
[isometriccities.com](https://isometriccities.com).
