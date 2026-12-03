import csv, json, re, sys
from collections import Counter
from pathlib import Path
inbox, out = Path(sys.argv[1]), Path(sys.argv[2])
REASON = {"D": "사체", "T": "덫에 걸림", "S": "동물이 작거나 잘 안 보임", "X": "기타(합성·깃털·비행·손·흐림)",
          "H": "애매함(작음·흐림·하늘 배경)", "U": "중복 사진"}
EXCL = {"target_rodent": "8D 13D 14D 15D 17T 19D 24D 27D 36T 37D 38D 39S 40S 41S 42S 43D 45S 46D 47S 50D 55D 56D 57D 58D 63D 66S 71S 75S 76S 79S 81X 84D 85D 86S 88D 91D 92D 94D 95D 96D 97S 98S 99D 100D 102X 104D 106S 9S 11S",
        "non_target": "1S 2S 12S 16S 19S 20S 21S 25S 27X 33S 34S 35S 36S 42S 43S 45X 46X 47S 49S 55S 56X 57S 62S 63S 65S 74S 76S 79S 80S 81S 82S 83S 85S 90S 92S 94S 108S 111S 112S 114S 118S 120S 122S 123S 126S 133S 135S 138S 139S 142D 147S 149S 151S 156S 157S 161S 167S 170S 171S 172U 174S 175S 186X 190X 193X 196S 197S 199S"}
HOLD = {"target_rodent": "4 5 7 18 20 22 23 29 48 49 53 73 77 78 89 93 108 109 110 114 119 120 121",
        "non_target": "22 26 38 44 64 72 73 77 86 91 95 98 99 101 115 125 130 132 145 150 152 153 154 165 176 185 187 188 194 195"}
KO = {"Rattus norvegicus": "시궁쥐", "Rattus tanezumi": "곰쥐", "Mus musculus": "생쥐", "Felis catus": "고양이",
      "Passer montanus": "참새", "Columba livia": "비둘기", "Eutamias sibiricus": "다람쥐"}
groups, rows = {}, []
for label in ("target_rodent", "non_target"):
    excl = {int(t[:-1]): t[-1] for t in EXCL[label].split()}
    hold = {int(t) for t in HOLD[label].split()}
    items = []
    for img in sorted((inbox / label).glob("inat_*/*.jpg")):
        meta = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))
        items.append((meta["species"], img.parent.name, img, meta))
    items.sort(key=lambda t: (t[0], t[1]))
    for n, (sp, folder, img, meta) in enumerate(items, 1):
        who = re.sub(r"^\(c\)\s*|,.*$", "", meta.get("attribution") or "?").strip()
        groups.setdefault(who, f"obs_{len(groups) + 1:03d}")
        code = excl.get(n, "H" if n in hold else "")
        verdict = "제외" if code in "DTSXU" and code else "보류" if code == "H" else "사용 가능"
        rows.append({"label": label, "no": n, "species": KO[sp], "verdict": verdict, "reason": REASON.get(code, ""),
                     "suggested_group": groups[who], "path": img.relative_to(inbox.parent.parent).as_posix(),
                     "observation_url": meta["observation_url"]})
with out.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for label in ("target_rodent", "non_target"):
    r = [x for x in rows if x["label"] == label]
    print(label, Counter(x["verdict"] for x in r), "| 사용 가능 종별", Counter(x["species"] for x in r if x["verdict"] == "사용 가능"),
          "| 그룹 수", len({x["suggested_group"] for x in r if x["verdict"] == "사용 가능"}))
