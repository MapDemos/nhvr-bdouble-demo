#!/usr/bin/env python3
"""NHVR GeoPackages -> line-delimited GeoJSON for Mapbox Tiling Service.

Standard library only (the local GDAL install is broken, so no ogr2ogr).
Writes to ./out :
  roads.ndjson   one LineString per hvn_road_segments row, with `networks` (merged duplicates)
  assets.ndjson  one Point per hvn_assets row, with `networks` (merged duplicates)
  vehicle_networks.json   {"<exemption_set_id>": {"name":..., "network_ids":[...]}}  for the app
Usage: build_ndjson.py [GPKG_DIR] [OUT_DIR]
"""
import csv, glob, json, os, re, sqlite3, struct, sys

SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "../nhvr_networks")
OUT = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else "out")
DESC_MAX = 250          # cap free-text conditions; keeps tiles small
ENV_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def wkb_coords(buf, off=0):
    """Parse a WKB Point/LineString/MultiLineString -> (geojson type, coordinates)."""
    bo = "<" if buf[off] == 1 else ">"
    gtype = struct.unpack_from(bo + "I", buf, off + 1)[0] % 1000
    off += 5
    if gtype == 1:
        x, y = struct.unpack_from(bo + "2d", buf, off)
        return "Point", [round(x, 6), round(y, 6)]
    if gtype == 2:
        n = struct.unpack_from(bo + "I", buf, off)[0]
        v = struct.unpack_from(bo + "%dd" % (2 * n), buf, off + 4)
        return "LineString", [[round(v[i], 6), round(v[i + 1], 6)] for i in range(0, 2 * n, 2)]
    if gtype == 5:
        n = struct.unpack_from(bo + "I", buf, off)[0]
        off += 4
        lines = []
        for _ in range(n):
            t, c = wkb_coords(buf, off)
            lines.append(c)
            off += 9 + 16 * len(c)
        return "MultiLineString", lines
    raise ValueError("unsupported WKB type %d" % gtype)


def gpkg_geom(blob):
    if blob is None or blob[:2] != b"GP":
        return None
    flags = blob[3]
    if flags & 0x10:                      # empty geometry
        return None
    start = 8 + ENV_BYTES[(flags >> 1) & 7]
    return wkb_coords(blob, start)


def cap(s):
    s = (s or "").strip()
    return s if len(s) <= DESC_MAX else s[: DESC_MAX - 1] + "…"


def main():
    os.makedirs(OUT, exist_ok=True)
    # The same road is stored once per network that allows it (~3.8 copies on average).
    # Merge copies that agree on geometry + access_code + description + name + asset_type into ONE
    # feature carrying `networks` = "|330|5126|565|" (sorted). The app filters with substring
    # matches: ["any", ["in", "|330|", ["get","networks"]], ...]. Copies that disagree on
    # access info stay separate, so no per-network condition is lost.
    counts = {"roads_in": 0, "assets_in": 0, "skipped": 0}
    merged = {"roads": {}, "assets": {}}      # key -> [geometry, props, set(network ids)]
    for path in sorted(glob.glob(os.path.join(SRC, "network_*_nhvr_hvn_*.gpkg"))):
        nid = int(re.match(r"network_(\d+)_", os.path.basename(path)).group(1))
        db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        for table, key, cols in (
            ("hvn_road_segments", "roads",
             "geom, road_segment_id, road_name, access_code, access_description, NULL"),
            ("hvn_assets", "assets",
             "geom, road_segment_id, road_name, access_code, access_description, asset_type"),
        ):
            for row in db.execute("select %s from %s" % (cols, table)):
                g = gpkg_geom(row[0])
                if not g:
                    counts["skipped"] += 1
                    continue
                counts[key + "_in"] += 1
                props = {"road_segment_id": row[1], "road_name": row[2],
                         "access_code": row[3], "access_description": cap(row[4]),
                         "asset_type": row[5]}
                props = {k: v for k, v in props.items() if v not in (None, "")}
                k = (json.dumps(g[1]), props.get("access_code"), props.get("access_description"),
                     props.get("road_name"), props.get("asset_type"))
                e = merged[key].get(k)
                if e is None:
                    merged[key][k] = [g, props, {nid}]
                else:
                    e[2].add(nid)
        db.close()
        print("network", nid, "read", counts, flush=True)

    counts["roads"], counts["assets"] = len(merged["roads"]), len(merged["assets"])
    for key in ("roads", "assets"):
        with open(os.path.join(OUT, key + ".ndjson"), "w") as fh:
            for g, props, nets in merged[key].values():
                props = dict(props, networks="|" + "|".join(map(str, sorted(nets))) + "|")
                fh.write(json.dumps({"type": "Feature",
                                     "geometry": {"type": g[0], "coordinates": g[1]},
                                     "properties": props}, separators=(",", ":"),
                                    ensure_ascii=False) + "\n")

    # vehicle -> network ids lookup for the app
    veh = {}
    with open(os.path.join(SRC, "vehicle_to_networks.csv")) as f:
        for r in csv.DictReader(f):
            v = veh.setdefault(r["exemption_set_id"], {"name": r["vehicle_name"],
                                                        "length_m": float(r["length_m"]) if r["length_m"] else None,
                                                        "network_ids": []})
            nid = int(r["network_id"])
            if nid not in v["network_ids"]:
                v["network_ids"].append(nid)
    with open(os.path.join(OUT, "vehicle_networks.json"), "w") as f:
        json.dump(veh, f, ensure_ascii=False, indent=1)
    print("done", counts, len(veh), "vehicles")


if __name__ == "__main__":
    main()
