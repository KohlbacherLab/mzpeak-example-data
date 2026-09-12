#!/usr/bin/env python3
"""Emit the WIN/LINUX-BOX manifest: every dataset that still needs an mzML SIZE but whose vendor raw
mzpeak-convert can't read on macOS (Agilent .d, SCIEX .wiff, Shimadzu .lcd, Waters .raw, Bruker BAF/TDF).

A dataset is listed when it has a mzPeak on S3, no mzML on S3, and no `mzml_bytes` in its descriptor.
For each: the raw unit's S3 key(s) and the command to produce the number on a box with vendor readers:
    mzpeak-convert <raw-unit> -o out.mzML --to mzml   # (or msconvert), then record os.path.getsize(out)
Write the resulting size back into the dataset .yaml as `mzml_bytes: <n>` (the index shows it, no code change).

Usage: python3 scripts/mzml-winbox-manifest.py > out/mzml-winbox-manifest.tsv
"""
import json, os, glob, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
listing = json.load(open(os.path.join(ROOT, "out", "v09-listing.json")))
valid = {k.split("/")[0] for k in (o["Key"] for o in listing["Contents"]) if k.endswith("/_catalog.md")}

VENDOR = [(".wiff", "SCIEX (Clearcore2, Win)"), (".lcd", "Shimadzu (LabSolutions, Win)"),
          (".baf", "Bruker BAF (libbaf2sql, Win/Linux)"), (".tdf", "Bruker TDF (timsdata, Win/Linux)"),
          (".raw.zip", "Waters/Thermo .raw (Win)"), (".d.zip", "Bruker/Agilent .d (Win/Linux)"),
          (".d", "Agilent/Bruker .d (Win/Linux)"), (".raw", "Thermo/Waters .raw")]

info = {}
for o in listing["Contents"]:
    k = o["Key"]; p = k.split("/"); low = k.lower()
    if len(p) < 3 or p[0] not in valid or p[0] in ("pwiz-examples", "imzml-examples"):
        continue
    d = info.setdefault((p[0], p[1]), {"mzml": False, "mzpeak": False, "raws": [], "thermo_raw": False})
    if low.endswith(".mzml"): d["mzml"] = True
    elif low.endswith(".mzpeak"): d["mzpeak"] = True
    else:
        d["raws"].append((k, o["Size"]))
        if low.endswith(".raw") and "/raw/" not in low and not low.endswith(".raw.zip"):
            d["thermo_raw"] = True   # bare Thermo .raw → done locally, not a win-box case


def has_bytes(t, ds):
    y = glob.glob(os.path.join(ROOT, "data", t, ds, "*.yaml"))
    return bool(y) and bool(re.search(r"^\s*mzml_bytes\s*:", open(y[0]).read(), re.M))


def vendor_of(raws):
    lows = " ".join(k.lower() for k, _ in raws)
    for ext, name in VENDOR:
        if ext in lows:
            return name
    return "unknown"


print("tile\tdataset\tvendor\traw_bytes\traw_s3_key")
n = 0
for (t, ds), d in sorted(info.items()):
    if not d["mzpeak"] or d["mzml"] or d["thermo_raw"] or has_bytes(t, ds):
        continue
    raws = sorted(d["raws"], key=lambda x: -x[1])
    top = raws[0][0] if raws else ""
    tot = sum(s for _, s in d["raws"])
    print(f"{t}\t{ds}\t{vendor_of(d['raws'])}\t{tot}\t{top}")
    n += 1
import sys
print(f"# {n} datasets need mzML on a vendor-reader box; run: mzpeak-convert <raw> -o out.mzML --to mzml ; then set mzml_bytes in the .yaml", file=sys.stderr)
