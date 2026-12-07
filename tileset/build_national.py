#!/usr/bin/env python3
"""Zoom 0-5 layer source: chain touching road segments, drop short chains, simplify.

Reads out/roads.ndjson (already merged per network set) and writes out/roads_national.ndjson.
Segments are chained only when they share an endpoint with exactly one other segment of the same
(networks, access_code) group. Usage: build_national.py [MIN_KM] [TOLERANCE_DEG]
"""
import collections, json, math, os, sys

MIN_KM = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
TOL = float(sys.argv[2]) if len(sys.argv) > 2 else 0.005     # ~500 m


def length_km(c):
    t = 0.0
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        t += math.hypot((x2 - x1) * math.cos(math.radians((y1 + y2) / 2)), y2 - y1) * 111.32
    return t


def dp(c, tol):
    """Douglas-Peucker, iterative."""
    if len(c) < 3:
        return c
    keep = {0, len(c) - 1}
    stack = [(0, len(c) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = c[a], c[b]
        dx, dy = x2 - x1, y2 - y1
        d2 = dx * dx + dy * dy
        best, idx = 0.0, None
        for i in range(a + 1, b):
            px, py = c[i]
            if d2 == 0:
                d = math.hypot(px - x1, py - y1)
            else:
                t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / d2))
                d = math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep.add(idx)
            stack += [(a, idx), (idx, b)]
    return [c[i] for i in sorted(keep)]


def main():
    groups = collections.defaultdict(list)
    for line in open("out/roads.ndjson"):
        f = json.loads(line)
        g = f["geometry"]
        if g["type"] != "LineString":
            continue
        p = f["properties"]
        groups[(p["networks"], p.get("access_code"))].append(g["coordinates"])

    chains = []                      # (networks, access_code, coords)
    for (nets, ac), segs in groups.items():
        ends = collections.defaultdict(list)
        for i, s in enumerate(segs):
            ends[tuple(s[0])].append(i)
            ends[tuple(s[-1])].append(i)
        used = [False] * len(segs)

        def extend(chain, at_end):
            while True:
                pt = tuple(chain[-1] if at_end else chain[0])
                cand = [j for j in ends[pt] if not used[j]]
                # only continue through a plain 2-way joint
                if len(ends[pt]) != 2 or len(cand) != 1:
                    return
                j = cand[0]
                used[j] = True
                s = segs[j]
                if at_end:
                    chain.extend(s[1:] if tuple(s[0]) == pt else s[::-1][1:])
                else:
                    chain[:0] = (s[:-1] if tuple(s[-1]) == pt else s[::-1][:-1])

        for i, s in enumerate(segs):
            if used[i]:
                continue
            used[i] = True
            chain = list(s)
            extend(chain, True)
            extend(chain, False)
            chains.append((nets, ac, chain))

    kept = [(n, a, c) for n, a, c in chains if length_km(c) >= MIN_KM]
    print("segments", sum(len(v) for v in groups.values()), "-> chains", len(chains),
          "-> kept >=%.1f km:" % MIN_KM, len(kept))
    with open("out/roads_national.ndjson", "w") as fh:
        verts = 0
        for nets, ac, c in kept:
            c = [[round(x, 4), round(y, 4)] for x, y in dp(c, TOL)]
            verts += len(c)
            props = {"networks": nets}
            if ac:
                props["access_code"] = ac
            fh.write(json.dumps({"type": "Feature", "geometry": {"type": "LineString", "coordinates": c},
                                 "properties": props}, separators=(",", ":")) + "\n")
    print("vertices after simplify", verts, "| file", os.path.getsize("out/roads_national.ndjson") // 1024, "KiB")


if __name__ == "__main__":
    main()
