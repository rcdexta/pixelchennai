#!/bin/zsh
# finishing pass over every stitched chunk, then edge fade, pyramid, viewer data
cd "$(dirname "$0")"
export AI_BASE=out_x6w AI_RUN=ai_run_x6 AI_OUT=out_ai_x6 AI_DATA=data_x6 AI_CORE=data_x/region.geojson
{ .venv/bin/python ai_city.py regrade && \
  .venv/bin/python edge_x.py out_ai_x6 out_ai_x6e data_x6 data_x/region.geojson 201e1c && \
  .venv/bin/python tile.py --src out_ai_x6e --name chennai_ai_x6 --ext webp --dst out/tiles --preview out_ai_x6e/preview.png --alpha && \
  rm -rf out/places_x6 && .venv/bin/python viewer_data.py x6 ; } > ai_run_x6/regrade.log 2>&1
echo "finish exit $?" >> ai_run_x6/regrade.log
