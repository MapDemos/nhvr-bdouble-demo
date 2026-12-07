#!/usr/bin/env bash
# Upload the ndjson to Mapbox and publish the combined tileset.
# Needs:  pip install mapbox-tilesets   (Python 3.10+)
#         export MAPBOX_USERNAME=<your username>
#         export MAPBOX_ACCESS_TOKEN=<secret token with tilesets:read, tilesets:write, tilesets:list>
# Re-run after build_ndjson.py to refresh (upload-source --replace, then publish).
set -euo pipefail
cd "$(dirname "$0")"
: "${MAPBOX_USERNAME:?set MAPBOX_USERNAME}" "${MAPBOX_ACCESS_TOKEN:?set MAPBOX_ACCESS_TOKEN}"
TILESET="$MAPBOX_USERNAME.nhvr-bdouble"

# The `tilesets` shim on this Mac points at python3 (3.14), which lacks the package.
# Override with TILESETS="python3.13 -c 'from mapbox_tilesets.scripts.cli import cli; cli()'" if needed.
if [ -z "${TILESETS:-}" ]; then
  if tilesets --version >/dev/null 2>&1; then TILESETS=tilesets
  else TILESETS() { python3.13 -c "from mapbox_tilesets.scripts.cli import cli; cli()" "$@"; }; fi
fi
ts() { if declare -F TILESETS >/dev/null; then TILESETS "$@"; else $TILESETS "$@"; fi; }

sed "s/__USERNAME__/$MAPBOX_USERNAME/g" recipe.json > out/recipe.json

# roads.ndjson is ~600 MB; one request failed with a connection error, so send ~60 MB chunks.
# First chunk replaces the source, the rest are appended to it.
rm -rf out/chunks && mkdir out/chunks
split -l 180000 out/roads.ndjson out/chunks/roads_
first=1
for c in out/chunks/roads_*; do
  if [ $first = 1 ]; then ts upload-source "$MAPBOX_USERNAME" nhvr-roads "$c" --replace --no-validation --quiet
  else ts upload-source "$MAPBOX_USERNAME" nhvr-roads "$c" --no-validation --quiet; fi
  first=0; echo "uploaded $c"
done
rm -rf out/chunks
ts upload-source "$MAPBOX_USERNAME" nhvr-assets out/assets.ndjson --replace
# rule points (turn restrictions, level crossings, ...): python3 build_features.py
[ -f out/features.ndjson ] && ts upload-source "$MAPBOX_USERNAME" nhvr-features out/features.ndjson --replace
# zoom 0-5 national source: python3 build_national.py 5 0.005
[ -f out/roads_national.ndjson ] && ts upload-source "$MAPBOX_USERNAME" nhvr-roads-national out/roads_national.ndjson --replace
ts validate-recipe out/recipe.json

if ts status "$TILESET" >/dev/null 2>&1; then
  ts update-recipe "$TILESET" out/recipe.json
else
  ts create "$TILESET" --recipe out/recipe.json --name "NHVR B-double networks"
fi
ts publish "$TILESET"
echo "Check progress: tilesets status $TILESET   (or Studio > Tilesets)"
