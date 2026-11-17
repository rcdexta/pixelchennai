# STARTER_AGENTS.md: build an isometric map of your city

You are a coding agent (Claude Code, Codex, Cursor or similar) helping a person turn their city into one zoomable,
AI-painted isometric map, the way [pixelchennai.com](https://pixelchennai.com) was made. This file is your brief. Read
it all before you change anything, then work through the steps in order. Each step ends with a check: don't move on
until it passes.

## What you are building

```
 open map data ──► plain isometric drawing ──► AI painting, tile by tile ──► stitched map ──► deep-zoom tiles ──► website
 (OSM, Overture,    (render.py, 4 px/m,         (ai_city.py: Gemini image     (seams cut,       (tile.py, DZI       (OpenSeadragon
  heights, trees)    exact layout)               model, 1024 px in, 2048 out)  water, ground)    pyramid, webp)      viewer)
```

The plain drawing is the truth: every building, road and shoreline comes from open data. The AI only paints over it.
Almost every problem you will meet comes from the AI inventing something the drawing doesn't have, or two tiles
disagreeing where they meet. The fixes are rules, not more redraws (see "Lessons").

## Ground rules

- **Ask your person, don't guess:** the map's outline, the view direction, the budget cap, and anything that costs money.
- **Never spend past the cap.** `ai_city.py` stops at `AI_CAP_USD`. Raise it only when your person says so.
- **Pilot before every big run.** Paint about 50 tiles in a few different kinds of places (dense town, coast, open
  land, a landmark), show your person the pictures, and wait for their yes.
- **Look at the result.** Open the map in a browser and look before you say a fix worked. Numbers alone have fooled us.
- **Never commit secrets.** The only secret is `GEMINI_API_KEY` (plus storage keys if you host tiles yourself). Keep them
  in the environment or a gitignored `.env`.

## Budget and size, from Chennai

| | Chennai (652 km²) |
|---|---|
| Plain drawing | about 10 minutes on a laptop |
| AI tiles painted | 16,382 (3,194 open-sea tiles skipped) |
| Paint attempts | 32,430, about two per tile, counting redraws |
| Cost | about $960 on the Gemini Batch API, about $0.03 a tile |
| Batch time | about 3 hours a pass; stitching about 1.5 hours |
| Disk during the run | 250 GB+ of raw tiles; delete attempts you no longer need |
| Final tiles | about 14 GB, 374,000 files (both layers) |

A first pass over a smaller city or one neighbourhood costs a fraction of this. Start small.

## Step 0: set up

```sh
uv sync                                  # Python 3.13, deps in pyproject.toml
export GEMINI_API_KEY=...                # from Google AI Studio; your person sets it
```

Check: `uv run python -c "import rasterio, shapely, pyproj, google.genai"` runs clean.

## Step 1: pick the map's outline

Write a GeoJSON outline of the area (lon/lat) at `data_x/region.geojson`. `region_x.py` is Chennai's version: the city
boundary from OpenStreetMap plus coastal strips. Rewrite it for your city, or draw the outline by hand on geojson.io.
Add a ring of a few km around it as `data_x6/region_wide.geojson` if you want the city to fade into its surroundings
(`edge_x.py`).

Check: the outline plotted on a map is what your person wants, and its area is what you budgeted for.

## Step 2: change the projection to your city

Chennai uses UTM zone 44N (`EPSG:32644`). Find your city's UTM zone and replace `32644` everywhere it appears:
`proj.py`, `render.py`, `region_x.py`, `heights_x.py`, `canopy_x.py`, `beach_x.py`, `edge_x.py`, `viewer_data.py`.
`grep -n 32644 *.py` lists them.

The camera looks from the south-west towards the north-east (`view 'sw'` in `proj.py` and the reflected view frame in
`render.py`). It was chosen so the sea sits along the top right and the city reads correctly, not mirrored. Pick the
direction that suits your city, and check the result against a real map: an early Chennai render was a mirror image
for a day before anyone noticed.

Check: render a small bbox (Step 4) and compare a few streets with a real map. Left must be left.

## Step 3: get the data

| Data | Script | Where to get it |
|---|---|---|
| Roads, buildings, water, land use, coastline | `osm_extract.py` | A `.osm.pbf` extract for your region from [Geofabrik](https://download.geofabrik.de). Overpass works for small areas but times out on big ones |
| Building footprints OSM is missing | (CLI) | `overturemaps download --bbox=W,S,E,N -f geojson --type=building -o data_x/overture_buildings.geojson` |
| Building heights | `heights_x.py` | Google Open Buildings 2.5D rasters into `data/heights_google/`. It covers much of the Global South, not everywhere; elsewhere OSM `height` and `building:levels` tags are what you have |
| Trees | `canopy_x.py` | Meta/WRI 1 m canopy height tiles into `data/canopy/` |
| Beaches OSM missed | `beach_x.py` | ESA WorldCover 2021: change the tile name in `URL` to the one covering your city |
| Named places, as drawing hints | `pois_x.py` | From the same `.osm.pbf` |
| Landmark photos for the painter | `refs_x.py` | Wikimedia Commons, openly licensed. Edit `QUERY` and the landmark list |

Gotchas from Chennai: tags like `building:levels = "1,2,3,4,5,6,7,8,9,10"` (take the largest number, cap at 250 m);
extracts can drag in far-off coastline, so clip it to your area; outlines can be MultiPolygons.

Check: `data_x/` holds `buildings.json`, `landuse.json`, `overture_buildings.geojson`, `heights.json`, `canopy_2m.tif`,
`pois.json`.

## Step 4: draw the plain map

```sh
uv run python render.py --data data_x --region data_x/region.geojson --out out_x6w     # 4 px per metre
uv run python tile.py --src out_x6w --name mycity_plain --ext webp --dst out/tiles
```

`render.py` draws every building as an isometric box with roofs, windows and water tanks, plus trees, roads, rails,
water and a few people and vehicles. It has Chennai-specific shapes (temple gopurams, stone vimanas, lighthouses) in
`draw_gopuram` and friends. Add your city's own shapes the same way: the AI paints much better landmarks when the
drawing already has the right silhouette.

Check: open a few chunks in `out_x6w/chunks/`. Buildings line up with roads; water is where it should be.

## Step 5: teach the painter your city

The painter's instructions are in `ai_tile.py` (`PROMPT`) and `ai_city.py`. They name Chennai and its street life
(auto-rickshaws, tea stalls, Sintex water tanks). Rewrite them for your city in the same plain, specific way. Keep the
strict rules: keep every building, road and shoreline where the input has it, add nothing large, paint detail on the
shapes that are there.

The landmark list at the top of `ai_city.py` gives each landmark a lat/lon and one sentence on what it looks like.
Replace it with your city's. Each landmark is painted by one tile only, and its neighbours are told it is already drawn.

`ai_run_x6/style_ref.png` is the style the whole map copies, and `sea_seamless.png` is the one sea texture laid on open
water. Keep them, or paint your own with `ai_tile.py`.

Check: `uv run python ai_tile.py some_chunk.png out.png` on five different kinds of place. Show your person.

## Step 6: pilot, then the full run

```sh
export AI_BASE=out_x6w AI_RUN=ai_run_x6 AI_OUT=out_ai_x6 AI_DATA=data_x AI_CORE=data_x/region.geojson AI_CAP_USD=50
uv run python ai_city.py plan            # the tile grid, hints, first-pass inputs
uv run python ai_city.py run --limit 50  # pilot: a few blocks, then stop and review with your person
uv run python ai_city.py status
```

How the run works: tiles are 1024 px of the plain drawing, painted at 2048 px, overlapping by 256 px. The first pass
paints a checkerboard from the drawing alone. The second pass paints the rest with the finished neighbours' art in its
four border strips, so the joins continue. Every tile is checked against the drawing (`ai_checks.py`: invented or
lost water, buildings on parks, tiles that barely changed, style-reference copies) and retried if it fails.

After the pilot is approved, raise `AI_CAP_USD` (with your person's yes) and run without `--limit`. It resumes where it
stopped.

Check: `status` shows every tile accepted or explained; the cost is under the cap.

## Step 7: stitch, finish and tile

`finish_x6.sh` is the whole finishing chain: stitch with the rules that fixed Chennai's seams and coast, fade the edge,
build the tile pyramid, rebuild the viewer data. Copy it, change the names, and run it. `regrade_x6.sh` is a faster
re-finish of already stitched chunks.

The stitch flags, all on in `finish_x6.sh`:

| Flag | What it fixes |
|---|---|
| `AI_FEATHER_POW=6` | ghost squares at tile corners |
| `AI_LEVEL=1`, `AI_STALE=1` | square patches where a tile copied a neighbour's border that was later redrawn |
| `AI_PLAIN_WATER=1`, `AI_SEA_RING=1` | one plain water texture on all sea-connected water, so tiles can't move the shore |
| `AI_GROUND=1` | open ground follows the drawing: one sand colour on beaches, one on bare ground |

Check: open the map locally (Step 8) and look along the coast, at town edges and across open land. Those are where
problems show.

## Step 8: the viewer

`viewer_data.py` builds the places list (names, second-language names, pictures cut from the map), a search index of
localities, streets and points of interest, and the lat/lng fit. Replace Chennai's places and the Tamil names with
your city's. `uv run python serve.py`, then open http://127.0.0.1:8793/x6.html.

`site/` is the live site's code: an [agent.cloud](https://agent.cloud) app (FastAPI, Postgres, a worker) serving the
viewer, a visitor counter, reports, memory pins and self-repair. `site/web/public/viewer.js` is the newest viewer.

Check: search finds a street, a place card opens, the language switch works, the map loads on a phone.

## Step 9: host it

- **Tiles:** object storage behind a CDN, cached for a year. `deploy_x6_tiles.sh` uploads to Cloudflare R2 with
  s5cmd and resumes if interrupted. Give every rebuilt pyramid a new name (or a `?v=` on tile URLs): browsers keep tiles.
- **Site:** `site/` runs on agent.cloud as is (`agc init`, `agc up`, `agc ship`; see `site/AGENTS.md`). The viewer is
  static files, so any static host works if you don't need the counter, reports or self-repair.

Check: the live map loads from a phone on mobile data in a few seconds.

## Step 10 (optional): let the map repair itself

`site/app/redraw.py`: when a visitor reports a spot, a vision model checks whether the painting is really wrong
there and marks a box around the fault; the painter repaints only that box with the finished art around it as its
guide; the result is published when the fault is less visible and the picture is no worse. It needs the Gemini key
and storage keys as the app's secrets, and has a daily cap.

## Lessons from Chennai

- **The AI invents, it doesn't forget.** It adds markets, crowds, trains on streets and extra bridges; it rarely loses
  a building. Prompts that say "add nothing large" and checks against the drawing catch most of it.
- **Mostly-sea tiles move the shore.** Under 15% sea, almost no tile got the coast wrong; over 70% sea, about 80% did.
  The fix was to stop painting water at all: one plain texture on every sea-connected water body.
- **Square patches are stale borders.** A tile copies its neighbours' edges, and when a neighbour is redrawn later the
  copy no longer matches. Redrawing more tiles makes it worse; the stitch rules above fixed it.
- **The style image leaks.** Gemini sometimes pastes parts of the style reference into a tile at the same position.
  `ref_leak.py` finds them; `AI_NO_REF=1` describes the palette in words instead.
- **Landmarks get drawn several times** by overlapping tiles unless one tile owns each landmark.
- **Empty land is hard.** A flat beige input gets a different invented ground from every tile. Decide the ground type
  from the data first, then paint.
- **The Gemini Files API caps storage at 20 GB a project.** Delete each batch's input upload when the job finishes
  (`ai_city.py` does).
- **Browsers cache tiles hard.** Bump the pyramid name or tile version after every rebuild, or you'll debug old tiles.
- **OpenSeadragon needs** `OpenSeadragon.setImageFormatsSupported({ webp: true })` for webp tiles.
