# NHVR B-double networks: data to Mapbox map

Everything used to build the NHVR B-double demo: the conversion scripts, the Mapbox Tiling Service recipe, the upload script and the web page.

## Repo layout

| Path | What |
|------|------|
| `tileset/` | Python scripts, `recipe.json` and `upload.sh` (sections 4-6 below) |
| `nhvr_networks/` | `vehicle_to_networks.csv` (95 rows: which vehicle uses which network; read by `build_ndjson.py`) is included. The GeoPackages are **not**: they belong to NHVR, so download them yourself (see its README) |
| `demo/nhvr-bdouble-networks.html` | The web page (section 7). Set your public token in the file first |
| `demo/data/nhvr-vehicle-networks.json` | Vehicle -> network ids and bounding boxes used by the page |

Run order: `build_ndjson.py`, then `build_features.py`, `build_national.py 5 0.005` and `add_bounds.py`, then `upload.sh` (needs `MAPBOX_USERNAME` and a secret `MAPBOX_ACCESS_TOKEN`). Run the scripts from inside `tileset/`.

**Run the demo locally:** set `mapboxgl.accessToken` in `demo/nhvr-bdouble-networks.html`, then serve the folder over HTTP. Opening the file directly (`file://`) fails because the browser blocks loading `data/nhvr-vehicle-networks.json`.

```bash
cd demo
python3 -m http.server 8000
# open http://localhost:8000/nhvr-bdouble-networks.html
```

If your token has URL restrictions, allow `http://localhost:8000`.

**Note:** NHVR states downloaded copies of its networks are not legally authorised for defining routes. This is a demo, not a routing tool.

---

# NHVR B-double networks on Mapbox: what we built and how

Workshop reference. Audience: NHVR technical team (and anyone who will build or maintain the pilot).
Goal of the session: understand the whole chain from NHVR open data to an interactive Mapbox map, so the team can repeat, change and own it.

---

## 1. The result in one paragraph

A single web page (Mapbox GL JS) where you pick one of 49 B-double general-access vehicles and see every road that vehicle may use, coloured Approved / Approved with Conditions / Restricted, with bridges, culverts, level crossings and rule points (turn, weight and speed restrictions) as clickable icons. About 505,000 road segments for all of Australia render smoothly at every zoom level, because they are served as a Mapbox **vector tileset** and filtered on the client by vehicle.

## 2. The chain at a glance

```
NHVR open data (34 GeoPackages)  +  vehicle -> network list (GraphQL)
            |
   Python: convert, merge duplicates, simplify          (build_*.py)
            |
   line-delimited GeoJSON (ndjson) -> Mapbox Tiling Service (MTS) sources
            |
   MTS recipe -> published tileset  <your-username>.nhvr-bdouble
            |
   Mapbox GL JS page: vehicle picker -> filter on "networks" -> styled layers + popups
```

The tileset built for this demo is public, so you can inspect its layers and attributes in Mapbox Studio: https://console.mapbox.com/studio/tilesets/kenji-shima.nhvr-bdouble

Key idea: **the vehicle is not in the geometry.** Each road feature carries a list of the networks that allow it, and choosing a vehicle just means "show features that belong to any of this vehicle's networks".

## 3. Step 1: getting the data from NHVR

The demo was built only from what NHVR's public National Network Map (`maps.nhvr.gov.au`) already exposes: its open-data downloads and the same API calls the page makes. No private access was used. The pilot's aim is to replace this with NHVR's own feed (see the pilot guide).

| What | How |
|------|-----|
| Road geometry | Each network is a static GeoPackage: `https://maps.nhvr.gov.au/way2go-open-data/hvn/nhvr_hvn_<wkid>.gpkg` (HTTP 307 to Azure blob storage). No login or token. The map's "Download network" button points at the same link. |
| Vehicle list | One GraphQL call (`AccessVehicleExemptionSets`) on `https://maps.nhvr.gov.au/gateway-api-server/graphql` returned the 49 vehicles in category `bdoublegen`. |
| Vehicle -> networks | `GetAccessVehicleExemptionSetPublic`, one call per vehicle, field `accessProductDocuments[].networkId`. 95 vehicle/network pairs over 34 distinct networks. |
| Network id -> file | `NetworkFind` returns `networkWkid`; the file name is `nhvr_hvn_<wkid>.gpkg`. |

Findings worth knowing:
- Download is **per network, not per vehicle**. Four vehicles can share one file.
- The GraphQL API is called with an `ocp-apim-subscription-key` header that the public page sends itself. Keep it out of shared files.
- The site shows a terms-of-use gate. NHVR also states downloaded copies are **not legally authorised for defining routes**. The demo carries that disclaimer.
- The output is `vehicle_to_networks.csv`; the method above is enough to recreate it. For the pilot, NHVR's internal data source replaces this step.

Result: 34 GeoPackages, about 736 MB, each with `hvn_road_segments` (lines), `hvn_assets` (bridges etc.), `hvn_feature_points` and `hvn_feature_polygons`.

## 4. Step 2: converting to something Mapbox can ingest

`build_ndjson.py` (stdlib Python only, because local GDAL was broken): read each GeoPackage with `sqlite3`, parse the geometry blobs, write one GeoJSON feature per line.

**The most important trick: merge duplicates.** The same physical road is stored once per network that allows it, about 3.8 copies on average. Copies with identical geometry, access code, conditions, road name and asset type become **one** feature with:

```
networks: "|330|5126|565|"
```

Copies that disagree on access info stay separate, so no per-network condition is lost.

| Output | Features | Size |
|--------|----------|------|
| roads.ndjson | 505,747 | 178 MB |
| assets.ndjson | 13,869 | 3.8 MB |
| features.ndjson (rule points) | 3,647 | 1.7 MB |
| roads_national.ndjson (zoom 0-5) | 9,448 | 2.1 MB |

Rule points (`hvn_feature_points`, red diamonds on the NHVR map) were missed at first and added later. The 450 area-restriction polygons (`hvn_feature_polygons`) are **not** exported yet.

**Naming convention the scripts rely on.** NHVR's downloads are called `nhvr_hvn_<wkid>.gpkg` and the files do not contain their own network id. Before conversion each file was renamed `network_<networkId>_nhvr_hvn_<wkid>.gpkg` (the id comes from `vehicle_to_networks.csv`), and `build_ndjson.py` and `build_features.py` read the network id from that prefix (they only pick up files matching `network_*_nhvr_hvn_*.gpkg`). A fresh download must be renamed the same way, or its roads are skipped.

Core of the merge, from `build_ndjson.py` (simplified): the key is everything that must match for two copies to be "the same road", and the value collects the network ids.

```python
# key = geometry + access info + names; value = [geometry, props, set of network ids]
k = (json.dumps(g[1]), props.get("access_code"), props.get("access_description"),
     props.get("road_name"), props.get("asset_type"))
e = merged[key].get(k)
if e is None:
    merged[key][k] = [g, props, {nid}]      # first time we see this road
else:
    e[2].add(nid)                           # same road in another network: just add its id

# on output
props["networks"] = "|" + "|".join(map(str, sorted(nets))) + "|"
```

Before: the same segment in networks 330, 5126 and 565 = 3 features. After: 1 feature with `"networks": "|330|565|5126|"`.

## 5. Step 3: designing the tileset (MTS recipe)

One tileset, five layers, chosen by zoom range:

| Layer | Zoom | Attributes | Why |
|-------|------|-----------|-----|
| `roads_national` | 0-5 | `networks`, `access_code` | tiny simplified source so the whole country is visible when zoomed out |
| `roads_overview` | 6-10 | `networks`, `access_code` | light layer for the heavy mid zooms |
| `roads` | 11-16 | everything | full detail and conditions text |
| `assets` | 9-16 | everything | bridges, culverts, etc. |
| `features` | 9-16 | everything | rule points |

The full recipe (`recipe.json`; `__USERNAME__` is replaced by `upload.sh`):

```json
{
  "version": 1,
  "layers": {
    "roads_national": {
      "source": "mapbox://tileset-source/__USERNAME__/nhvr-roads-national",
      "minzoom": 0,
      "maxzoom": 5,
      "tiles": {
        "layer_size": 2500
      }
    },
    "roads_overview": {
      "source": "mapbox://tileset-source/__USERNAME__/nhvr-roads",
      "minzoom": 6,
      "maxzoom": 10,
      "features": {
        "attributes": {
          "allowed_output": [
            "networks",
            "access_code"
          ]
        }
      },
      "tiles": {
        "layer_size": 2500
      }
    },
    "roads": {
      "source": "mapbox://tileset-source/__USERNAME__/nhvr-roads",
      "minzoom": 11,
      "maxzoom": 16,
      "tiles": {
        "layer_size": 2500
      }
    },
    "assets": {
      "source": "mapbox://tileset-source/__USERNAME__/nhvr-assets",
      "minzoom": 9,
      "maxzoom": 16
    },
    "features": {
      "source": "mapbox://tileset-source/__USERNAME__/nhvr-features",
      "minzoom": 9,
      "maxzoom": 16
    }
  }
}
```

Points to notice: each layer has its own `minzoom`/`maxzoom`; `roads_overview` and `roads` read the **same** source, but the overview keeps only two attributes via `allowed_output`; `roads_national` reads its own small source; `layer_size` 2500 is the MTS maximum.

### Lesson: tile-size warnings (W201)
MTS drops features when a tile is too big. The path to zero warnings:

1. Default single layer: 23 tiles dropped features.
2. `layer_size` 2500: it was already at the maximum, no gain.
3. Split into light overview + full layers: 18 tiles.
4. Merge duplicate network copies: 1 tile.
5. Start the overview layer at zoom 6: 0 tiles.

What did **not** help: shortening attribute names (keys are stored once per layer; unique values like segment id and road name are the real cost) and recipe `simplification` on already-short segments (feature count dominates).

### Lesson: the zoom 0-5 layer
Recipe simplification did not shrink the national view. A dedicated source did: chain connected segments into long polylines, drop chains under 5 km, Douglas-Peucker at about 500 m, keep two attributes. 505,747 segments became 9,448 features. Roads under 5 km simply appear from zoom 6.

## 6. Step 4: upload and publish

`upload.sh` does: split roads into 180,000-line chunks (one 602 MB upload failed) -> `upload-source` -> `validate-recipe` -> `create` or `update-recipe` -> `publish`. Last full publish took about 5 minutes. Needs a **secret** token with `tilesets:read/write/list` and the `mapbox-tilesets` CLI (Python 3.10+).

The core of `upload.sh` (abridged):

```bash
split -l 180000 out/roads.ndjson out/chunks/roads_          # 600 MB in one request failed
# first chunk replaces the source, the rest are appended
tilesets upload-source "$USER" nhvr-roads "$chunk" --replace --no-validation --quiet   # first
tilesets upload-source "$USER" nhvr-roads "$chunk" --no-validation --quiet             # others
tilesets upload-source "$USER" nhvr-assets out/assets.ndjson --replace
tilesets validate-recipe out/recipe.json
tilesets create "$USER.nhvr-bdouble" --recipe out/recipe.json --name "NHVR B-double networks"  # or update-recipe
tilesets publish "$USER.nhvr-bdouble"
```

## 7. Step 5: the web page

One HTML file, Mapbox GL JS 3.18, Mapbox Standard style (night preset), mercator projection.

- **Vehicle picker** loads a small lookup JSON (vehicle -> network ids + bounding box), then calls `fitBounds` on the vehicle's extent.
- **The filter** (applied to every layer):
  ```js
  ['any', ['in', '|330|', ['get','networks']], ['in', '|5126|', ['get','networks']]]
  ```
  The `|id|` delimiters stop `33` matching `330`.
- **Road layers**: soft glow line under a bright core line, colour from `access_code`. Layer zoom ranges overlap by one level so there is no blank flash while the next layer's tiles load.
- **Icons** are drawn on a canvas at runtime (diamond sign + glyph per asset type and per rule-point kind, in three access colours), so no sprite sheet is needed.
- **Popups** show asset or rule title, segment, a coloured access banner and the conditions text. That text is CMS HTML, so it goes through a small allow-list sanitiser (p, lists, tables, links; attributes stripped).
- NHVR disclaimer shown in the panel.

**Companion files.** The full scripts are in `tileset/`. This document shows only the key excerpts; the GeoPackage parsing and road-chaining code is plumbing and is left in the scripts.

## 8. What to take away

1. Vector tiles + client-side filter = one tileset serves every vehicle. No per-vehicle data, no server.
2. Tile size, not data volume, is the real constraint. Merge duplicates, split light/heavy layers by zoom, keep unique strings out of overview layers.
3. Data prep is the bulk of the work; the map page is about 340 lines.
4. Refreshing is a re-run of the same scripts. Network update dates were in Oct/Nov 2026, so refresh cadence matters.

## 9. Known gaps

- Area restrictions (`hvn_feature_polygons`) not shown.
- Only B-double general access (49 vehicles); other categories (road trains, PBS, B-triples) not covered.
- Conditions are free text, not parsed.
- The vehicle lookup comes from the public API; the pilot should use an NHVR-supplied file instead.
- The demo is a single file built inside a Mapbox demo project; the pilot version is standalone with NHVR's own tokens (see the pilot guide).

## 10. Suggested workshop flow (60 min)

| Time | Segment |
|------|---------|
| 5 | Demo, what the user sees |
| 10 | Data: NHVR sources, GeoPackage structure, vehicle -> network link |
| 10 | Conversion and duplicate merge (look at one `networks` value) |
| 15 | Tilesets: recipe, zoom layers, W201 story |
| 10 | The web page: filter expression, layers, popups |
| 10 | Pilot proposal, questions |

Exercises to try after the session, easy to hard: change legend colours; add a road-name popup on line click; filter by `access_code`; show only roads for two vehicles at once; export `hvn_feature_polygons` as a new source.
