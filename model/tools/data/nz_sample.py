"""Sample NZ Trailcams images per category, spread across sites (site = group)."""
import json, random, sys, urllib.request, urllib.parse
from pathlib import Path
API = "https://storage.googleapis.com/storage/v1/b/public-datasets-lila/o?"
BASE = "https://storage.googleapis.com/public-datasets-lila/"
out = Path(sys.argv[1]); rng = random.Random(0)
WANT = {"rat": 48, "mouse": 48, "cat": 24, "blackbird": 8, "thrush": 8, "sparrow": 8}
PER_SITE = 4
def get(q): return json.load(urllib.request.urlopen(API + urllib.parse.urlencode(q), timeout=60))
sites = [p for p in get({"prefix": "nz-trailcams/", "delimiter": "/", "fields": "prefixes"})["prefixes"]]
cats = {}
for s in sites:
    for p in get({"prefix": s, "delimiter": "/", "fields": "prefixes"}).get("prefixes", []):
        c = p.rstrip("/").split("/")[-1]
        if c in WANT: cats.setdefault(c, []).append(p)
for c, prefixes in cats.items():
    rng.shuffle(prefixes); got = 0
    for p in prefixes:
        if got >= WANT[c]: break
        names = [i["name"] for i in get({"prefix": p, "maxResults": 300, "fields": "items(name)"}).get("items", []) if i["name"].lower().endswith(".jpg")]
        # spread picks across the listing to avoid burst near-duplicates
        picks = names[::max(1, len(names) // PER_SITE)][:min(PER_SITE, WANT[c] - got)]
        for n in picks:
            site = n.split("/")[1]
            dest = out / c / f"nz_{site}" / Path(n).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists(): dest.write_bytes(urllib.request.urlopen(BASE + urllib.parse.quote(n), timeout=60).read())
            got += 1
    print(c, got, "images from", len({x for x in prefixes}), "sites available")
