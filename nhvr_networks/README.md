> **The GeoPackages are not included in this repository.** Download them from NHVR (URL below) and put them in this folder. `vehicle_to_networks.csv` is included. The scripts expect files named `network_<networkId>_nhvr_hvn_<wkid>.gpkg`.

# NHVR B-double networks (general access)

Road-network GeoPackages downloaded from the NHVR National Network Map
(<https://maps.nhvr.gov.au>), plus a lookup table saying which vehicles may use which network.

**Disclaimer (from NHVR):** downloaded copies of these networks are not legally authorised and
cannot be used to define authorised routes. The only legal source is the NHVR National Network Map.

## What is here

| File | What it is |
|---|---|
| `network_<networkId>_nhvr_hvn_<wkid>.gpkg` | One road network per file (34 files, about 736 MB in total). |
| `vehicle_to_networks.csv` | 95 rows: which networks each of the 49 `bdoublegen` vehicles can use. |

The `.gpkg` files are the real download: `https://maps.nhvr.gov.au/way2go-open-data/hvn/nhvr_hvn_<wkid>.gpkg`.
The `network_<networkId>_` prefix was added here so files are easy to find from the CSV.

## The link: vehicle -> networks -> routes

The GeoPackages contain **roads only**. They do not mention vehicles. The vehicle-to-network
link lives in `vehicle_to_networks.csv`:

| Column | Meaning |
|---|---|
| `exemption_set_id` | NHVR vehicle id (the `exemptionSetId` in the map URL) |
| `vehicle_name`, `length_m`, `width_m`, `height_m` | the vehicle |
| `network_id` | NHVR network id |
| `network_wkid` | key that matches `heavy_vehicle_network_wkid` inside the file |
| `gpkg_file` | the file in this folder to open (`nhvr_hvn_<wkid>.gpkg`) |

To get a vehicle's routes:

1. Filter the CSV on `exemption_set_id` (for example `4` = B-double up to 19m, over 50.5t).
2. Open every `gpkg_file` listed for it.
3. Use layer `hvn_road_segments` (union the layers if there is more than one file).

## Inside each GeoPackage

All layers are EPSG:4326 (lon/lat).

| Layer | Geometry | Notes |
|---|---|---|
| `hvn_road_segments` | LineString | The routes. Columns: `heavy_vehicle_network_wkid`, `network_name`, `road_segment_id`, `access_code`, `access_description`, `osm_way_id`, `road_name`, `road_manager_codes`, `road_manager_names`. |
| `hvn_assets` | Point | Structures on the network (for example bridges), with `asset_type`. |
| `hvn_feature_points` / `hvn_feature_polygons` | Point / Polygon | Small, often empty. |

`access_code` values seen so far include `Approved` and `Approved with Conditions`;
`access_description` holds the condition text (time-of-day limits, direction limits and so on).
It is free text. It has not been parsed here, so read it before treating a segment as unrestricted.

## Using the files

**QGIS:** Layer > Add Layer > Add Vector Layer, pick a `.gpkg`, choose `hvn_road_segments`.
Style by `access_code` to separate "Approved" from "Approved with Conditions".

**Python, geopandas** (not installed or run in the session that built this):

```python
import geopandas as gpd, pandas as pd

m = pd.read_csv("vehicle_to_networks.csv")
files = m.loc[m.exemption_set_id == 4, "gpkg_file"].unique()
routes = pd.concat(gpd.read_file(f, layer="hvn_road_segments") for f in files)
routes.to_file("vehicle_4_routes.gpkg", layer="routes", driver="GPKG")
```

**Python, standard library only** (tested):

```python
import csv, glob, sqlite3

files = {r["gpkg_file"] for r in csv.DictReader(open("vehicle_to_networks.csv"))
         if r["exemption_set_id"] == "4"}
for f in sorted(files):
    path = glob.glob(f"*{f}")[0]  # the file carries a network_<id>_ prefix
    n = sqlite3.connect(f"file:{path}?mode=ro", uri=True).execute(
        "select count(*) from hvn_road_segments").fetchone()[0]
    print(path, n, "segments")
```

**ogr2ogr** (GDAL; not run in the session that built this): export one layer to GeoJSON.

```bash
ogr2ogr -f GeoJSON out.geojson network_330_nhvr_hvn_18000000.gpkg hvn_road_segments
```

## Refreshing

The networks change (the map showed "last updated" dates in Oct and Nov 2026). Re-download from the
URL above. The vehicle-to-network list comes from NHVR's GraphQL API
(`GetAccessVehicleExemptionSetPublic`, field `accessProductDocuments[].networkId`) and can change too.
