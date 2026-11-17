#!/bin/sh
# post_x6.sh without the clash check and redo: stitch, fade the edge, tile, rebuild the viewer data (after `deleak`)
set -eu
cd "$(dirname "$0")"
export AI_BASE=out_x6w AI_RUN=ai_run_x6 AI_OUT=out_ai_x6 AI_DATA=data_x6 AI_CORE=data_x/region.geojson AI_CAP_USD=1050
export AI_FEATHER_POW=6 AI_SEA_ON_WATER=1 AI_TWO_BAND=24   # no corner ghosts, soft tone joins, solid piers and boats (2026-11-11)
export AI_LEVEL=1 AI_STALE=1 AI_SEA_RING=1 AI_PLAIN_WATER=1 AI_GROUND=1   # tone levelling; stale borders; sea ring; plain water on sea-connected water; open ground follows the base (2026-11-13)
PY=.venv/bin/python
[ -n "${KEEP_MASKS:-}" ] || rm -rf ai_run_x6/masks   # masks follow each tile's chosen try; keep them when no choice changed
$PY ai_city.py stitch
$PY edge_x.py out_ai_x6 out_ai_x6e data_x6 data_x/region.geojson 201e1c
$PY tile.py --src out_ai_x6e --name chennai_ai_x6 --ext webp --dst out/tiles --preview out_ai_x6e/preview.png --alpha
rm -rf out/places_x6
$PY viewer_data.py x6
echo "finish done"
