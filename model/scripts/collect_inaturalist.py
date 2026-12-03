"""Collect licensed, research-grade candidate photos into an inbox for manual review."""
import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from common import ROOT, save_json

SPECIES = {"brown_rat": (44576, "Rattus norvegicus", "target_rodent"),
           "oriental_house_rat": (44546, "Rattus tanezumi", "target_rodent"),
           "house_mouse": (44705, "Mus musculus", "target_rodent"),
           "cat": (118552, "Felis catus", "non_target"),
           "tree_sparrow": (13851, "Passer montanus", "non_target"),
           "rock_pigeon": (3017, "Columba livia", "non_target"),
           "chipmunk": (520585, "Eutamias sibiricus", "non_target")}
ALLOWED_LICENSES = {"cc0", "cc-by"}


def request(url):
    headers = {"User-Agent": "IoT-Trap-Research/0.1 (licensed-photo dataset collection)"}
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def collect(key, limit, output, dry_run):
    taxon_id, name, label = SPECIES[key]
    accepted = 0
    for page in range(1, 21):
        query = urllib.parse.urlencode({"taxon_id": taxon_id, "quality_grade": "research",
                "photos": "true", "photo_license": "cc0,cc-by", "captive": "false",
                "per_page": 100, "page": page, "order_by": "created_at", "order": "desc"})
        result = json.loads(request("https://api.inaturalist.org/v1/observations?" + query))
        if not result["results"]:
            break
        for observation in result["results"]:
            # Require exact species (or a named subspecies of it) rather than an uncertain genus label.
            taxon = observation.get("taxon") or {}
            if taxon.get("id") != taxon_id and taxon_id not in taxon.get("ancestor_ids", []):
                continue
            photo = next((p for p in observation.get("photos", [])
                          if p.get("license_code") in ALLOWED_LICENSES), None)
            if photo is None:
                continue
            accepted += 1
            folder = output / label / f"inat_{observation['id']}"
            metadata = {"species": name, "label": label, "taxon_id": taxon_id, "observation_id": observation["id"],
                "observation_url": observation["uri"], "photo_id": photo["id"],
                "license": photo["license_code"], "attribution": photo.get("attribution"),
                "image_url": photo["url"].replace("/square.", "/medium."),
                "reviewed": False, "review_note": "Check live animal, identity, visibility, duplicates and relevance before copying to raw."}
            if dry_run:
                print(json.dumps(metadata, ensure_ascii=False))
            else:
                folder.mkdir(parents=True, exist_ok=True)
                image = folder / f"{photo['id']}.jpg"
                sidecar = image.with_suffix(".json")
                if not image.exists():
                    content = request(metadata["image_url"])
                    # Validate decoded pixels; reject HTML error pages and corrupt images.
                    from io import BytesIO
                    from PIL import Image
                    with Image.open(BytesIO(content)) as candidate:
                        candidate.verify()
                    image.write_bytes(content)
                if not sidecar.exists():
                    save_json(sidecar, metadata)
            if accepted >= limit:
                print(f"{name}: {accepted} candidate observations ({'dry-run' if dry_run else output}).")
                return accepted
        time.sleep(1)
    print(f"{name}: found {accepted}/{limit} eligible candidate observations.")
    return accepted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--species", nargs="+", choices=SPECIES, default=list(SPECIES))
    parser.add_argument("--limit", type=int, default=30, help="Maximum candidate observations per species.")
    parser.add_argument("--output", type=Path, default=ROOT / "data/inbox")
    parser.add_argument("--dry-run", action="store_true", help="Inspect metadata without downloading photos.")
    args = parser.parse_args()
    if not 1 <= args.limit <= 500:
        parser.error("Use --limit between 1 and 500; start small and review images first.")
    for key in args.species:
        collect(key, args.limit, args.output, args.dry_run)


if __name__ == "__main__":
    main()
