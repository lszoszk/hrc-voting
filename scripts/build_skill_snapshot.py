"""Refresh the data snapshot bundled inside the Claude skill.

    python scripts/build_skill_snapshot.py

The skill in skills/hrc-voting/ has to work where there is no network (a Claude.ai
sandbox, a train), so it carries a gzipped copy of the four CSVs it reads, a small
countries table and meta.json (version, snapshot date, DOI, counts). Run this after a
re-harvest and before a release; scripts/check_figures.py fails if the snapshot's
version or counts fall behind CITATION.cff and the build.
"""
import csv
import gzip
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "skills" / "hrc-voting" / "assets" / "data"
FILES = ["resolutions.csv", "votes_long.csv", "ga_resolutions.csv", "ga_votes_long.csv"]


def rollcall_ids(payload):
    """Record ids the dashboard build treats as real roll-calls. It holds truncated
    catalogue entries out (its PARTIAL_ROLLCALL), and the CLI has to agree: it counts
    "records with a roll-call" as those present in votes_long, so a record left in
    there would be tallied here and not in meta.json, which reads its figure from
    dataset_stats.json. Derived, not restated, so the three cannot drift."""
    return {str(r["id"]) for r in payload["res"]}


def copy_votes(src, dst_path, keep):
    """Line-filtered copy: the id is the first column, and the CSVs are CRLF, so this
    stays byte-faithful instead of round-tripping through the csv module."""
    data = src.read_bytes().split(b"\n")
    head, rows = data[0], data[1:]
    out = [head] + [r for r in rows
                    if not r.strip() or r.split(b",", 1)[0].strip(b'"') in keep]
    with gzip.GzipFile(dst_path, "wb", compresslevel=9, mtime=0) as dst:
        dst.write(b"\n".join(out))
    return sum(1 for r in rows if r.strip()) - sum(1 for r in out[1:] if r.strip())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = (ROOT / "dashboard" / "data.js").read_text(encoding="utf-8")
    payload = json.loads(raw[len("window.DATA = "):].rstrip().rstrip(";"))
    keep = {i.encode() for i in rollcall_ids(payload)}
    for name in FILES:
        src = ROOT / "data" / "csv" / name
        if name == "votes_long.csv":
            n = copy_votes(src, OUT / (name + ".gz"), keep)
            if n:
                print(f"  {name}: {n} row(s) dropped — records held out of the roll-call set")
            continue
        with open(src, "rb") as fsrc, gzip.GzipFile(OUT / (name + ".gz"), "wb", compresslevel=9, mtime=0) as dst:
            shutil.copyfileobj(fsrc, dst)
    groups = payload["meta"]["groupLabels"]
    hist = {"CSK", "DDR", "GER", "SCG", "SUN", "YMD", "YUG"}
    with open(OUT / "countries.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "name", "group", "historical"])
        for c in sorted(payload["countries"], key=lambda c: c["iso3"]):
            w.writerow([c["iso3"], c["name"], groups.get(c["group"], ""), int(c["iso3"] in hist)])
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    stats = json.loads((ROOT / "huggingface" / "hrc-voting" / "dataset_stats.json").read_text())
    meta = {
        "version": re.search(r'^version:\s*"([^"]+)"', cff, re.M).group(1),
        "snapshot_date": re.search(r'^date-released:\s*"([^"]+)"', cff, re.M).group(1),
        "doi_concept": "10.5281/zenodo.21281232",
        "records": stats["resolutions"],
        "country_votes": stats["votes"],
        "recorded_records": stats["with_rollcall"],
        "amendments": stats["amendments"],
        "ga_resolutions": stats["ga"]["resolutions"],
        "ga_votes": stats["ga"]["votes"],
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in OUT.iterdir())
    print(f"snapshot v{meta['version']} ({meta['snapshot_date']}): {len(list(OUT.iterdir()))} files, {size/1e6:.2f} MB")


if __name__ == "__main__":
    main()
