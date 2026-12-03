import csv, json, re, sys
from collections import Counter
from pathlib import Path
inbox, review = Path(sys.argv[1]), Path(sys.argv[2]); root = inbox.parent.parent
REASON = {"D": "사체", "T": "덫에 걸림", "S": "동물이 작거나 잘 안 보임", "X": "기타(손·장갑·흐림·다른 동물)", "H": "애매함(작음·흐림·사체 의심)"}
EXCL = ("5S 6D 10T 20T 22X 23D 29S 32X 35D 38S 39S 40S 41S 44D 46D 47D 48D 49S 51D 52X 53D 54T 55D 56D 57D 61D 64S 66T 70S 71D 72D 79S 80T "
        "81T 91D 92X 93D 94X 95S 96S 97T 98T 99T 101S 103T 106T 107D 108T 109T 110D 111T 112T 113T 114T 115T 116T 117T 118S 120T "
        "121T 123S 128D 131D 132D 133D 136S 137S 138S 139S 140D 146X 147S 148S 149D 150T 151D 152D 153D 154D 155S 156S 158D 159D "
        "163D 165D 166S 168S 169S 171D 172T 173S 174D 175X 177X 179S 181S 184D 187D 188D 189D 190D 191D 194X 196S 198S "
        "202D 208D 210D 211S 212S 214S 219S 220S 221D 224S 231D 232D 233S 234S 235D 237D 240S 241D 243S 244S 245D 246D 250D 251D 252S 254D 257D 259D 261D 264D 266D 270X 271D 272S 274D 275D 276D 279S 280D "
        "281D 291S 296S 297D 299D")
HOLD = "3 7 11 17 26 28 33 43 60 65 67 69 73 75 76 77 86 88 100 102 104 135 142 143 176 178 183 193 195 199 200 203 205 215 216 218 223 226 228 229 236 242 247 248 263 268 273 278 292 293"
excl = {int(t[:-1]): t[-1] for t in EXCL.split()}; hold = {int(t) for t in HOLD.split()}
KO = {"Rattus norvegicus": "시궁쥐", "Rattus tanezumi": "곰쥐", "Mus musculus": "생쥐"}
who = lambda m: re.sub(r"^\(c\)\s*|,.*$", "", m.get("attribution") or "?").strip()
rows = list(csv.DictReader(review.open(encoding="utf-8-sig")))
groups = {}
for r in rows:
    groups.setdefault(who(json.loads((root / r["path"]).with_suffix(".json").read_text(encoding="utf-8"))), r["suggested_group"])
nxt = max(int(g[4:]) for g in groups.values()) + 1
new = []
for line in (inbox / "_sheets/new_list.txt").read_text(encoding="utf-8").splitlines():
    n, folder = line.split("\t"); n = int(n)
    img = next((inbox / "target_rodent" / folder).glob("*.jpg")); meta = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))
    w = who(meta)
    if w not in groups: groups[w] = f"obs_{nxt:03d}"; nxt += 1
    code = excl.get(n, "H" if n in hold else "")
    new.append({"label": "target_rodent_new", "no": n, "species": KO[meta["species"]],
                "verdict": "제외" if code and code != "H" else "보류" if code else "사용 가능", "reason": REASON.get(code, ""),
                "suggested_group": groups[w], "path": img.relative_to(root).as_posix(), "observation_url": meta["observation_url"]})
with review.open("w", encoding="utf-8-sig", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows + new)
allr = rows + new
for lab in ("target_rodent", "non_target"):
    r = [x for x in allr if x["label"].startswith(lab)]
    print(lab, dict(Counter(x["verdict"] for x in r)), dict(Counter(x["species"] for x in r if x["verdict"] == "사용 가능")),
          "groups", len({x["suggested_group"] for x in r if x["verdict"] == "사용 가능"}))
