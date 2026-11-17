#!/bin/sh
# Upload the x6 pyramids (procedural base chennai_x6b, AI layer chennai_ai_x6) to R2. Safe to run again: s5cmd skips what is
# already up (same size). Tiles are cached for a year, so a re-rendered map needs new names, never an overwrite.
set -eu
cd "$(dirname "$0")"
B=${1:-pixelchennai}; ACCOUNT=<your-r2-account-id>; E="https://$ACCOUNT.r2.cloudflarestorage.com"
set -a; . ./.env; set +a
export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY" AWS_DEFAULT_REGION=auto AWS_REGION=auto
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
CC='public, max-age=31536000, immutable'
for n in chennai_x6b chennai_ai_x6; do
  s5cmd --endpoint-url "$E" --numworkers 32 --retry-count 20 --log error sync --size-only \
    --content-type image/webp --cache-control "$CC" "out/tiles/${n}_files/" "s3://$B/tiles/${n}_files/"
  aws s3 --endpoint-url "$E" --only-show-errors cp "out/tiles/$n.dzi" "s3://$B/tiles/$n.dzi" --content-type application/xml --cache-control "$CC"
  echo "tiles $n uploaded $(date +%H:%M)"
done
echo "x6 tiles done"
