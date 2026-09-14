#!/usr/bin/env python3
"""Convert a dataset's raw input to mzPeak, writing <unit>.mzpeak NEXT TO the input. Idempotent.

For each dataset it finds the input unit in data/<tile>/<id>/ -- the descriptor's `convert.input`; else the
`unit` a previous conversion recorded; else 'auto' = the first raw unit (.mzML/.imzML/.raw/.d/.wiff/.lcd/.baf)
-- and runs mzpeak-convert. Skips when: the descriptor says `convert.skip: true`, there is no convertible unit
(e.g. a kept .zip or an SDRF .tsv), or the .mzpeak already exists AND was made with the same conversion recipe.
The recipe (input + flags + any convert.* key) is hashed into a `<unit>.mzpeak.sig` stamp; change a
conversion param and the next run reconverts (make-style), while title/description/url edits do not.
Extra flags come from `convert.flags`.

Two sizes and the unit are recorded in the descriptor, outside the recipe: `raw_bytes`, the vendor-raw
unit's uncompressed size (the index page measures the mzPeak against that raw, not the deposit archive it
came in), and — for an auto dataset — `unit`, the input the mzPeak was made from. A recorded unit stays the
unit: a same-named mzML that arrives beside the raw later neither replaces it here nor, through
corpus_lib, on the bucket; set convert.input to change it.

mzpeak-convert is located via $MZPEAK_CONVERT, then PATH, then a local .build/ or a sibling
mzPeakConverter checkout. If none is found, conversion is skipped with a note (not an error).

Usage:  scripts/convert-dataset.py <id>.yaml [...]  |  --all  |  --id <ID>
"""
import os, sys, subprocess, json, hashlib, shlex, time, datetime, platform
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus_lib as C


_CVER = None
def _cver(conv):
    global _CVER
    if _CVER is None:
        try: _CVER = subprocess.run([conv, "--version"], capture_output=True, text=True).stdout.strip() or "?"
        except Exception: _CVER = "?"
    return _CVER


def _bench(row):                                         # append one wall-clock record to the bench TSV
    bp = os.path.join(C.REPO, "out", "bench", "convert-times.tsv")
    os.makedirs(os.path.dirname(bp), exist_ok=True)
    new = not os.path.exists(bp)
    with open(bp, "a") as f:
        if new: f.write("iso_time\tid\ttile\tunit\tconverter\tflags\traw_bytes\tmzpeak_bytes\tseconds\thost\n")
        f.write("\t".join(str(x) for x in row) + "\n")


def _sig(cv, cver=""):
    """Signature of the conversion RECIPE: params (input + flags + skip + any convert.* key)
    AND the converter version. Changing conversion params OR upgrading mzpeak-convert changes
    this, so a converter upgrade reconverts make-style; editing title/description/urls does not."""
    return hashlib.sha256(
        json.dumps({"cv": cv, "converter": cver}, sort_keys=True).encode()
    ).hexdigest()[:16]


def _built_input(out):
    """The input file name a `<out>.built` stamp (the box harness's) records, or None."""
    try:
        for ln in open(out + ".built", errors="replace"):
            if ln.startswith("options "):
                return ln.split()[1]
    except (OSError, IndexError):
        pass
    return None


def converter():
    from shutil import which
    c = os.environ.get("MZPEAK_CONVERT")
    if c and os.path.exists(c): return c
    if which("mzpeak-convert"): return which("mzpeak-convert")
    for p in (os.path.join(C.REPO, ".build/mzPeakConverter/target/release/mzpeak-convert"),
              os.path.expanduser("~/Claude/mzPeak/mzPeakConverter/target/release/mzpeak-convert")):
        if os.path.exists(p): return p
    return None


def convert_one(dpath, conv):
    d = C.load_dataset(dpath)
    cv = d.get("convert") or {}
    if cv.get("skip"):
        return 0
    dd = os.path.join(C.DATA, d["tile"], d["id"])
    auto = cv.get("input", "auto") in (None, "auto")
    spec = d["unit"] if auto and d.get("unit") else cv.get("input", "auto")
    unit = C.find_unit(dd, spec)
    yaml_desc = dpath.endswith((".yaml", ".yml"))
    raw = unit or C.zip_unit(dd)                         # a unit converted elsewhere, kept here only as its zip
    rb = C.raw_bytes(raw) if raw else None
    if rb and yaml_desc and d.get("raw_bytes") != rb:
        C.set_key(dpath, "raw_bytes", rb)
    if not unit:
        if auto and d.get("unit"):
            print(f"[{d['id']}] recorded unit {d['unit']} is not on this disk — fetch it first; skipping")
        return 0                                         # nothing convertible here
    rel = os.path.relpath(unit, dd).replace(os.sep, "/")
    out = os.path.splitext(unit)[0] + ".mzpeak"

    def record_unit(converted):
        # an auto dataset records the unit its mzPeak was made from: always after converting it, and on a skip
        # only when the box harness's .built stamp (if any) names the same input
        if auto and yaml_desc and not d.get("unit") or (converted and auto and yaml_desc and d.get("unit") != rel):
            if converted or _built_input(out) in (None, os.path.basename(unit)):
                C.set_key(dpath, "unit", rel)

    sigf, sig = out + ".sig", _sig(cv, _cver(conv))
    # MZPC_RECONVERT_ALL=1 forces a full rebuild (e.g. after a converter upgrade, to also pick up
    # legacy .mzpeak files that carry no stamp and would otherwise just be adopted).
    force = os.environ.get("MZPC_RECONVERT_ALL") == "1"
    if os.path.exists(out) and not force:
        old = open(sigf).read().strip() if os.path.exists(sigf) else None
        if old == sig:
            record_unit(False)
            print(f"[{d['id']}] have {os.path.basename(out)} (params+converter unchanged, skip)"); return 0
        if old is None:                                  # legacy .mzpeak with no stamp: adopt, don't mass-reconvert
            open(sigf, "w").write(sig)
            record_unit(False)
            print(f"[{d['id']}] have {os.path.basename(out)} (stamped existing, skip)"); return 0
        print(f"[{d['id']}] recipe/converter changed ({old}->{sig}) — reconverting")
    if not conv:
        print(f"[{d['id']}] mzpeak-convert not found — set $MZPEAK_CONVERT; skipping"); return 0
    flags = shlex.split(cv.get("flags") or "")   # shlex: quoted paths with spaces stay one arg
    print(f"[{d['id']}] convert {os.path.basename(unit)}")
    t0 = time.time()
    rc = subprocess.run([conv, unit, "-o", out, "--force", *flags]).returncode
    dt = round(time.time() - t0, 1)
    if rc == 0:
        open(sigf, "w").write(sig)
        record_unit(True)
        _bench([datetime.datetime.now().isoformat(timespec="seconds"), d["id"], d["tile"],
                os.path.basename(unit), _cver(conv), cv.get("flags") or "", C.dsize(unit),
                os.path.getsize(out) if os.path.exists(out) else 0, dt, platform.node()])
        print(f"[{d['id']}] wrote {os.path.basename(out)} ({dt}s)")
    elif rc == 3:
        print(f"[{d['id']}] SKIP — unsupported on this platform (needs vendor reader / --via-msconvert)")
    else:
        print(f"[{d['id']}] convert FAILED rc={rc}"); return 1
    return 0


def main(argv):
    conv = converter()
    rc = 0
    for p in C.resolve(argv):
        rc |= convert_one(p, conv)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
