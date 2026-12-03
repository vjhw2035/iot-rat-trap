import csv, sys
from collections import Counter
from pathlib import Path
root, review = Path(sys.argv[1]), Path(sys.argv[2])
S = """13 19 22 24 27 49 50 76 78 90 109 120 126 129 137 138 143 151 158 160 175 185 194 210 220 221 224 225 250 257 262 275 276 278 283 284
293 305 307 323 330 332 333 336 338 340 343 354 358 370 376 380 381 383 384 385 391 408 420 427 428 433 440 447 449 451 453 456 460 462 463
484 485 493 494 496 509 517 530 531 532 533 534 541 543 544 545 549 550 551 552 553 554 579 580 583 588 589
594 610 612 615 621 624 632 633 636 637 643 644 649 653 662 664 665 666 669 672 675 684 702 742 746 757 759 764
771 781 782 786 792 795 798 802 803 804 805 806 807 808 809 810 815 827 834 835 836 837 841 842 844 846 849 850 856 859 862 863
867 869 871 881 895 897 898 899 902 903 904 906 908 913 915 919 920 926 936 939 942 943 946 953 955 956 957 959 960
961 963 964 965 967 970 972 973 977 978 980 981 982 983 985 987 989 993 1004 1005 1010 1013 1015 1016 1020 1021 1023 1025 1027 1029 1030 1031 1037 1039 1041 1048 1049 1050 1053 1054 1055
1057 1059 1060 1062 1065 1068 1069 1072 1075 1076 1077 1078 1085 1088 1090 1091 1092 1093 1095 1096 1097 1100 1103 1104 1105 1106 1107 1109 1112 1113 1114 1115 1116 1117 1118 1119 1120 1121 1122 1123 1128 1129 1131 1132 1134 1136 1138 1140 1142 1143 1152
1154 1161 1165 1167 1168 1169 1170 1173 1174 1176 1179 1184 1185 1192 1195 1201 1202 1203 1206 1210 1213 1216 1218 1219 1220 1221 1223 1225 1239 1242 1243 1244 1245 1246 1247 1248
1249 1250 1252 1253 1254 1258 1260 1263 1266 1267 1268 1269 1272 1278 1279 1283 1292 1295 1296 1297 1298 1303 1305 1306 1312 1313 1317 1318 1322"""
U = "655 656 657 725 726 727 729 730 731 733 734 735 736 775 777 778 780 1082 1083 1231 1232"
H = """1 25 56 77 80 88 98 117 121 128 146 159 170 180 212 213 222 241 254 258 260 303 312 339 394 410 413 414 415 416 431 434 466
482 497 504 512 519 546 548 555 556 585 609 630 631 640 641 652 660 661 667 670 671 699 703 740 744 749 752 755 756 763 768
774 783 796 811 814 826 829 848 852 857 865 877 880 883 884 891 893 905 907 912 916 924 925 928 932 937 949 958 969 971 975 1045 1047
1064 1080 1124 1125 1151 1155 1159 1160 1163 1164 1166 1171 1186 1204 1211 1212 1222 1227 1251 1257 1261 1262 1264 1273 1277 1282 1286 1291 1300 1302 1311 1314 1316"""
s, u, h = ({int(x) for x in t.split()} for t in (S, U, H))
assert not (s & u) and not (s & h) and not (u & h), (s & h, u & h)
KO = {"rat": "쥐(NZ)", "mouse": "생쥐(NZ)", "cat": "고양이(NZ)", "bird": "새(NZ)", "mustelid": "족제비류·고슴도치(NZ)"}
new = []
def add(rel, no, verdict, reason):
    p = Path(rel); label = p.parts[0]; key = p.stem.split("_")[0]
    new.append({"label": f"nz_{label}", "no": no, "species": KO[key], "verdict": verdict, "reason": reason,
                "suggested_group": p.parts[1], "path": "data/inbox_nz_crop/" + rel, "observation_url": "https://lila.science/datasets/nz-trailcams"})
for line in (root / "_review/list.txt").read_text(encoding="utf-8").splitlines():
    n, rel = line.split("\t"); n = int(n)
    if n in s: add(rel, n, "제외", "동물이 작거나 잘 안 보임")
    elif n in u: add(rel, n, "제외", "연속 촬영 중복")
    elif n in h: add(rel, n, "보류", "애매함(흐림·어두움·일부만 보임)")
    else: add(rel, n, "사용 가능", "")
for line in (root / "_review/dups.txt").read_text(encoding="utf-8").splitlines():
    rel, _ = line.split("\t"); add(rel, "dup", "제외", "연속 촬영 중복(자동)")
rows = list(csv.DictReader(review.open(encoding="utf-8-sig")))
rows = [r for r in rows if not r["label"].startswith("nz_")] + new
with review.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
out = []
for lab in ("target_rodent", "non_target"):
    for src in ("", "nz_"):
        r = [x for x in rows if x["label"] == src + lab or (src == "" and x["label"] == "target_rodent_new" and lab == "target_rodent")]
        out.append(f"{src or 'inat_'}{lab}: {dict(Counter(x['verdict'] for x in r))} use-by-species {dict(Counter(x['species'] for x in r if x['verdict']=='사용 가능'))} groups {len({x['suggested_group'] for x in r if x['verdict']=='사용 가능'})}")
Path(sys.argv[3]).write_text("\n".join(out), encoding="utf-8")
