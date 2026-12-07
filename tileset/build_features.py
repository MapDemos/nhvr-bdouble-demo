#!/usr/bin/env python3
"""NHVR GeoPackages -> out/features.ndjson (hvn_feature_points: turn restrictions, level crossings, ...).

Same idea as build_ndjson.py: the same point is stored once per network that has it, so copies that agree on
geometry + title + description + access_code + category + subcategory + qualifier become ONE feature with
`networks` = "|330|5126|". Standard library only. Usage: build_features.py [GPKG_DIR] [OUT_DIR]
"""
import glob, json, os, re, sqlite3, sys

sys.argv = sys.argv[:1] + sys.argv[1:3]
from build_ndjson import gpkg_geom, SRC, OUT   # reuse the GeoPackage geometry parser and default paths

DESC_MAX = 500
COLS = ["title", "description", "access_code", "category", "subcategory", "qualifier"]


def main():
    merged = {}
    n_in = 0
    for path in sorted(glob.glob(os.path.join(SRC, "network_*_nhvr_hvn_*.gpkg"))):
        nid = int(re.match(r"network_(\d+)_", os.path.basename(path)).group(1))
        db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        for row in db.execute("select geom, %s from hvn_feature_points" % ", ".join(COLS)):
            g = gpkg_geom(row[0])
            if not g:
                continue
            n_in += 1
            props = {c: (v.strip() if isinstance(v, str) else v) for c, v in zip(COLS, row[1:])}
            props["description"] = (props["description"] or "")[:DESC_MAX]
            props = {k: v for k, v in props.items() if v not in (None, "")}
            key = (json.dumps(g[1]), json.dumps(props, sort_keys=True))
            e = merged.get(key)
            if e is None:
                merged[key] = [g, props, {nid}]
            else:
                e[2].add(nid)
        db.close()
    with open(os.path.join(OUT, "features.ndjson"), "w") as fh:
        for g, props, nets in merged.values():
            props = dict(props, networks="|" + "|".join(map(str, sorted(nets))) + "|")
            fh.write(json.dumps({"type": "Feature", "geometry": {"type": g[0], "coordinates": g[1]},
                                 "properties": props}, separators=(",", ":"), ensure_ascii=False) + "\n")
    print("read", n_in, "points ->", len(merged), "features")


if __name__ == "__main__":
    main()
