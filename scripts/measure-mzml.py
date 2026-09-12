#!/usr/bin/env python3
"""Record each dataset's mzML SIZE (bytes) in its .yaml as `mzml_bytes`, WITHOUT storing the mzML.

For every publishable dataset that has a mzPeak but no mzML on the bucket and no `mzml_bytes` yet:
  1. sync the dataset's raw from s3://v09 into a scratch dir (excluding the .mzpeak),
  2. unzip any *.zip / *.d.zip / *.raw.zip vendor archive,
  3. `mzpeak-convert <unit> -o out.mzML --to mzml` (native vendor reader),
  4. write `mzml_bytes: <size>` into the descriptor (text-preserving),
  5. delete the scratch dir.
Vendors mzpeak-convert can't read on this platform (Agilent .d, SCIEX .wiff — Windows-only SDKs) fail
at step 3; those are appended to out/mzml-winbox-manifest.tsv for a Windows/ProteoWizard box and skipped.
Idempotent + resumable: a dataset with `mzml_bytes` already set, or a real mzML on S3, is skipped.

Usage:
  python3 scripts/measure-mzml.py [--max-gb N] [--id ID ...] [--dry-run]
Env: ENDPOINT, BUCKET=v09, AWS_PROFILE=stackit, MZPEAK_CONVERT.
"""
import os, sys, json, glob, subprocess, shutil, re, zipfile, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
EP = os.environ.get("ENDPOINT", "https://object.storage.eu01.onstackit.cloud")
B = os.environ.get("BUCKET", "v09")
PROFILE = os.environ.get("AWS_PROFILE", "stackit")
CONV = os.environ.get("MZPEAK_CONVERT") or shutil.which("mzpeak-convert") or "mzpeak-convert"
AWS = ["aws", "--profile", PROFILE, "--endpoint-url", EP]
RAW_GLOBS = ("*.d", "*.raw", "*.wiff", "*.mzML", "*.imzML", "*.lcd", "*.baf", "*.tdf")
PUBLISH_TILES = ("general-ms", "ims-examples", "tof-grid-examples")   # imaging=imzML(open), sdrf/pwiz ship mzML
MANIFEST = os.path.join(ROOT, "out", "mzml-winbox-manifest.tsv")


def say(*a): print("[measure-mzml]", *a, flush=True)


def has_mzml_on_s3(tile, ds):
    r = subprocess.run(AWS + ["s3", "ls", f"s3://{B}/{tile}/{ds}/", "--recursive"],
                       capture_output=True, text=True)
    return any(ln.lower().rstrip().endswith(".mzml") for ln in r.stdout.splitlines())


def yaml_get_mzml_bytes(path):
    for ln in open(path):
        m = re.match(r"\s*mzml_bytes\s*:\s*(\d+)", ln)
        if m:
            return int(m.group(1))
    return None


def yaml_set_mzml_bytes(path, n):
    lines = open(path).read().splitlines()
    out, done = [], False
    for ln in lines:
        if re.match(r"\s*mzml_bytes\s*:", ln):
            out.append(f"mzml_bytes: {n}"); done = True
        else:
            out.append(ln)
    if not done:
        out.append("# mzML size from convert.input (mzpeak-convert --to mzml); file NOT stored on S3.")
        out.append(f"mzml_bytes: {n}")
    open(path, "w").write("\n".join(out) + "\n")


_UNIT_EXTS = [".d", ".raw", ".wiff", ".mzml", ".imzml", ".lcd", ".baf", ".tdf"]  # priority order
def find_unit(d):
    """Highest-priority, shallowest raw unit under d — case-insensitive (Agilent ships `blank1.D`),
    matching dirs (.d/.raw bundles) as well as files (.wiff/.mzML)."""
    cands = []
    for root, dirs, files in os.walk(d):
        for name in list(dirs) + list(files):
            low = name.lower()
            if low.endswith(".mzpeak"):
                continue
            for pri, e in enumerate(_UNIT_EXTS):
                if low.endswith(e):
                    p = os.path.join(root, name)
                    cands.append((pri, p.count(os.sep), p)); break
    return sorted(cands)[0][2] if cands else None


def measure_one(tile, ds, yaml_path, scratch):
    dd = os.path.join(scratch, ds)
    os.makedirs(dd, exist_ok=True)
    rc = subprocess.run(AWS + ["s3", "sync", f"s3://{B}/{tile}/{ds}/", dd,
                               "--exclude", "*.mzpeak", "--exclude", "*.yaml", "--exclude", "*.yml",
                               "--only-show-errors"]).returncode
    if rc != 0:
        return ("fetch-failed", None)
    for z in glob.glob(os.path.join(dd, "**", "*.zip"), recursive=True):   # unzip vendor archives
        try:
            with zipfile.ZipFile(z) as zf:
                zf.extractall(os.path.dirname(z))
            os.remove(z)
        except Exception as e:                                             # noqa: BLE001
            say(f"  {ds}: unzip {os.path.basename(z)} failed ({e})")
    unit = find_unit(dd)
    if not unit:
        return ("no-unit", None)
    out_mzml = os.path.join(scratch, f"{ds}.mzML")
    p = subprocess.run([CONV, unit, "-o", out_mzml, "--to", "mzml"], capture_output=True, text=True)
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip().splitlines()[-1] if (p.stderr or p.stdout) else f"rc={p.returncode}"
        return ("convert-failed", err)
    sz = os.path.getsize(out_mzml) if os.path.exists(out_mzml) else 0
    return ("ok", sz) if sz > 0 else ("no-output", None)


def main(argv):
    max_gb = float(argv[argv.index("--max-gb") + 1]) if "--max-gb" in argv else 1e9
    dry = "--dry-run" in argv
    # every non-flag token after a --id (until the next --flag) is a dataset id; --max-gb's value excluded
    only, skip_next = [], False
    for i, a in enumerate(argv):
        if skip_next:
            skip_next = False; continue
        if a == "--max-gb":
            skip_next = True
        elif a.startswith("--"):
            continue
        elif "--id" in argv[:i]:
            only.append(a)

    # per-dataset raw size from the last bucket listing, to order small-first and honour --max-gb
    rawsz = {}
    lj = os.path.join(ROOT, "out", "v09-listing.json")
    if os.path.exists(lj):
        for o in json.load(open(lj)).get("Contents", []):
            p = o["Key"].split("/")
            if len(p) >= 3 and not o["Key"].lower().endswith(".mzpeak"):
                rawsz[(p[0], p[1])] = rawsz.get((p[0], p[1]), 0) + o["Size"]

    # enumerate candidates from local descriptors
    cands = []
    for tile in PUBLISH_TILES:
        for y in glob.glob(os.path.join(DATA, tile, "*", "*.yaml")):
            ds = os.path.basename(os.path.dirname(y))
            if only and ds not in only:
                continue
            if yaml_get_mzml_bytes(y) is not None:
                continue
            gb = rawsz.get((tile, ds), 0) / 1e9
            if gb > max_gb:
                continue
            cands.append((rawsz.get((tile, ds), 0), tile, ds, y))
    cands.sort()                                              # smallest raw first
    cands = [(t, d, y) for _s, t, d, y in cands]
    say(f"{len(cands)} candidate dataset(s) without mzml_bytes (<= {max_gb} GB raw)")
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)

    ok = blocked = skipped = 0
    for tile, ds, y in cands:
        if has_mzml_on_s3(tile, ds):
            say(f"SKIP {ds}: real mzML on S3"); skipped += 1; continue
        say(f"--> {tile}/{ds}")
        if dry:
            continue
        scratch = tempfile.mkdtemp(prefix=f"mzml-{ds}-", dir="/tmp")
        try:
            status, val = measure_one(tile, ds, y, scratch)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        if status == "ok":
            yaml_set_mzml_bytes(y, val); ok += 1
            say(f"    OK  mzml_bytes={val} ({val/1e6:.1f} MB)")
        elif status == "convert-failed":
            with open(MANIFEST, "a") as mf:
                mf.write(f"{tile}\t{ds}\t{val}\n")
            blocked += 1
            say(f"    BLOCKED (win box): {val}")
        else:
            say(f"    {status}")
    say(f"done: {ok} measured, {blocked} deferred to win box, {skipped} already had mzML")
    say(f"win-box manifest: {MANIFEST}")


if __name__ == "__main__":
    main(sys.argv[1:])
