#!/usr/bin/env python3
"""Add "bbox": [w,s,e,n] (union of the vehicle's networks) to out/vehicle_networks.json.
Reads out/roads.ndjson (merged features carry networks="|1|2|"). Run after build_ndjson.py."""
import json
b = {}  # network id -> [w,s,e,n]
with open("out/roads.ndjson") as f:
    for line in f:
        ft = json.loads(line)
        g = ft["geometry"]
        pts = g["coordinates"] if g["type"] == "LineString" else [p for l in g["coordinates"] for p in l]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        bb = [min(xs), min(ys), max(xs), max(ys)]
        for n in ft["properties"]["networks"].strip("|").split("|"):
            c = b.setdefault(n, bb[:])
            c[0] = min(c[0], bb[0]); c[1] = min(c[1], bb[1]); c[2] = max(c[2], bb[2]); c[3] = max(c[3], bb[3])
veh = json.load(open("out/vehicle_networks.json"))
for v in veh.values():
    bbs = [b[str(n)] for n in v["network_ids"] if str(n) in b]
    v["bbox"] = [min(x[0] for x in bbs), min(x[1] for x in bbs), max(x[2] for x in bbs), max(x[3] for x in bbs)] if bbs else None
json.dump(veh, open("out/vehicle_networks.json", "w"), ensure_ascii=False, indent=1)
print(len(b), "networks;", sum(v["bbox"] is None for v in veh.values()), "vehicles without bbox")
print(veh["4"]["name"], veh["4"]["bbox"])
