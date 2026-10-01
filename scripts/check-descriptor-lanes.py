#!/usr/bin/env python3
"""Compare every descriptor's pinned convert flags with what its archive records. Read-only.

The box harness strips lane flags (`--via-msconvert`, `--tof-grid <mode>`), tries the native reader
first and falls back to msconvert only when that lane refuses or fails — so a descriptor's
`convert.flags` can name a recipe that did not build the archive beside it. Only the archive knows
what built it. For each data/<tile>/<id>/<id>.yaml this script finds the converted unit
(convert.input, else the recorded `unit`, else the one .mzpeak in the folder), opens <stem>.mzpeak
through zipfile (reads mzpeak_index.json only) and pulls out:

  - the `conversion options` parameter of the mzpeak_convert_conversion data-processing method —
    the argv the converter actually ran;
  - software_list ids + versions (pwiz beside a vendor-raw input => the msconvert lane built it);
  - the <stem>.mzpeak.built stamp, for cross-checking (its `options` line must equal the index's).

It then compares the flag SET the descriptor asks for with the flag set the archive records
(the input positional, -o/--force/-f ignored; --image/--sdrf/--config compared by basename) and
prints one row per archive plus a mismatch list that names what is only in the descriptor and what
is only in the archive. pwiz-examples (a deliberately multi-unit tile) is not compared.

Exit status 1 when a PINNED descriptor (one with a `convert:` block) mismatches: the gate D17 asked
for (imaging plan 2026-10-01). Every mismatch is one of three things, and the notes under it say which:
  - a flag only in the descriptor: the recipe changed after the build (or the converter did not know
    the flag yet, as `--pixel-size` until it ships); the next corpus pass rebuilds the archive;
  - `--via-msconvert --tof-grid auto` only in the archive: the box's msconvert FALLBACK built it. Pin
    them when the native lane refuses by design (MRM/SIM dwell runs); a fixed native failure clears on
    the next rebuild (the rc.1 SCIEX archives);
  - anything else only in the archive, `--no-vendor` included: the archive is not what the recipe
    builds, so either pin the flag or accept a different archive at the next rebuild. (Until
    mzPeakConverter eff7e34 the box gave `--no-vendor` to every flag-less recipe; it now does so only
    where no descriptor governs the unit, so a flag-less pin builds bare.)
With the mzPeakConverter harness, `tools/corpus_reconvert.py --restamp` re-stamps an archive whose
recorded options equal its re-pinned recipe, so a descriptor fix alone never forces a rebuild.

Usage:  scripts/check-descriptor-lanes.py [--all]      (--all prints matching rows too)
"""
import glob, json, os, re, shlex, sys, zipfile
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
SHOW_ALL = "--all" in sys.argv
MULTI_UNIT_TILES = {"pwiz-examples"}
VALUE_FLAGS = {"--zstd-level", "--tof-grid", "--sdrf", "--image", "--config", "--sample", "--pixel-size",
               "--mz-grid", "--aux", "--drop-aux", "-o", "--output"}
IGNORE = {"-o", "--output", "--force", "-f"}
BASENAME_FLAGS = {"--image", "--sdrf", "--config"}


def flagset(argv):
    """Normalised set of (flag, value) pairs from an argv list; the input positional is dropped."""
    out, i = set(), 0
    while i < len(argv):
        t = argv[i]
        if t.startswith("-"):
            if t in VALUE_FLAGS and i + 1 < len(argv):
                v = argv[i + 1]
                i += 1
                if t in BASENAME_FLAGS:
                    v = os.path.basename(v)
                if t not in IGNORE:
                    out.add((t, v))
            elif t not in IGNORE:
                out.add((t, None))
        i += 1
    return out


def split_options(s):
    """Tokenise a recorded `conversion options` string into an argv-like list. Paths in it are NOT
    shell-quoted (the box writes them raw, spaces included), so split on whitespace only at flag
    boundaries: the first chunk is the input positional, every later chunk is one flag followed by
    its (possibly space-bearing) value."""
    chunks = re.split(r"\s+(?=--?[A-Za-z])", s.strip())
    argv = [chunks[0]] if chunks else []
    for c in chunks[1:]:
        m = re.match(r"(--?[A-Za-z][\w-]*)\s*(.*)$", c)
        argv.append(m.group(1))
        if m.group(2):
            argv.append(m.group(2))
    return argv


def fmt(fs):
    return " ".join(sorted(f if v is None else f"{f} {v}" for f, v in fs)) or "(none)"


def read_index(mzpeak):
    with zipfile.ZipFile(mzpeak) as z:
        j = json.loads(z.read("mzpeak_index.json"))
    md = j.get("metadata", {})
    sw = [(s.get("id"), s.get("version")) for s in md.get("software_list", [])]
    opts, dps = None, []
    for dp in md.get("data_processing_method_list", []):
        dps.append(dp.get("id"))
        for m in dp.get("methods", []):
            for p in m.get("parameters", []):
                if p.get("name") == "conversion options":
                    opts = p.get("value")
    return opts, sw, dps


def built_stamp(mzpeak):
    try:
        lines = open(mzpeak + ".built", errors="replace").read().splitlines()
        ver = lines[0].split()[-1] if lines else "?"
        opt = next((l.split(" ", 1)[1] for l in lines if l.startswith("options ")), None)
        return ver, opt
    except OSError:
        return None, None


def find_archive(dd, d):
    cv = d.get("convert") or {}
    inp = cv.get("input")
    unit = inp if inp and inp != "auto" else d.get("unit")
    if unit:
        p = os.path.join(dd, os.path.splitext(unit)[0] + ".mzpeak")
        return (p if os.path.exists(p) else None), unit, "pinned" if inp and inp != "auto" else "recorded"
    found = [p for p in glob.glob(os.path.join(dd, "**", "*.mzpeak"), recursive=True)]
    if len(found) == 1:
        return found[0], os.path.basename(found[0]), "the one .mzpeak in the folder"
    return None, None, f"{len(found)} .mzpeak in the folder"


def main():
    rows, mismatches, missing = [], [], []
    for yml in sorted(glob.glob(os.path.join(DATA, "*", "*", "*.yaml"))):
        if os.path.basename(yml).startswith("_"):
            continue
        d = yaml.safe_load(open(yml))
        did, tile = d["id"], d["tile"]
        if tile in MULTI_UNIT_TILES:
            continue
        dd = os.path.dirname(yml)
        cv = d.get("convert") or {}
        pinned = "convert" in d and d["convert"] is not None
        if cv.get("skip"):
            continue
        mzpeak, unit, how = find_archive(dd, d)
        if not unit:
            missing.append((did, f"no unit ({how})"))
            continue
        if not mzpeak:
            missing.append((did, f"archive of the {how} unit {unit} is not on disk"))
            continue
        asked = flagset(shlex.split(cv.get("flags") or ""))
        try:
            opts, sw, dps = read_index(mzpeak)
        except Exception as e:  # noqa: BLE001
            missing.append((did, f"index unreadable: {e}"))
            continue
        got = flagset(split_options(opts)) if opts else set()
        bver, bopt = built_stamp(mzpeak)
        pwiz = any(s[0] and s[0].startswith("pwiz") for s in sw)
        ext = os.path.splitext(unit)[1].lower()
        if ("--via-msconvert", None) in got:
            lane = "msconvert"            # the box's mzML lane ran (pwiz in software_list confirms)
        elif ext in (".mzml", ".imzml"):
            lane = "mzml-src"             # converted from an mzML/imzML source (pwiz may be ITS maker)
        else:
            lane = "native"
        if lane == "msconvert" and not pwiz:
            lane += "?!"                  # --via-msconvert recorded but no pwiz in software_list
        if lane == "native" and pwiz:
            lane += "?!"                  # pwiz in software_list without --via-msconvert: look at it
        swtxt = ", ".join(f"{i} {v}" for i, v in sw)
        row = dict(id=did, tile=tile, pinned=pinned, asked=fmt(asked), got=fmt(got), lane=lane, sw=swtxt,
                   opts=opts, built=bopt, bver=bver, dps=dps, yml=os.path.relpath(yml, REPO),
                   only_desc=fmt(asked - got) if asked - got else "", only_arch=fmt(got - asked) if got - asked else "",
                   stamp_differs=(bopt is not None and opts is not None and bopt.strip() != opts.strip()))
        rows.append(row)
        if asked != got:
            mismatches.append(row)

    w = max((len(r["id"]) for r in rows), default=10)
    print(f"{'dataset':{w}}  pin  {'descriptor flags':46}  {'archive conversion options (flags only)':46}  {'lane':10} software_list")
    print("-" * (w + 170))
    for r in rows:
        if r in mismatches or SHOW_ALL:
            mark = "MISMATCH" if r in mismatches else "ok"
            print(f"{r['id']:{w}}  {'Y' if r['pinned'] else '-':3}  {r['asked']:46}  {r['got']:46}  {r['lane']:10} {r['sw']}   [{mark}]")
    print()
    npin = sum(1 for r in mismatches if r["pinned"])
    print(f"{len(rows)} archives compared, {len(mismatches)} mismatches ({npin} on pinned descriptors), "
          f"{len(missing)} not comparable")
    for did, why in missing:
        print(f"  not compared: {did}: {why}")
    stamp = [r for r in rows if r["stamp_differs"]]
    if stamp:
        print(f"{len(stamp)} archives whose .built stamp options differ from the index's conversion options:")
        for r in stamp:
            print(f"  {r['id']}: built={r['built']!r} index={r['opts']!r}")
    print()
    print("MISMATCHES in detail:")
    for r in mismatches:
        print(f"- {r['id']} ({r['yml']}) pinned={r['pinned']}")
        print(f"    only in descriptor : {r['only_desc'] or '-'}")
        print(f"    only in archive    : {r['only_arch'] or '-'}")
        print(f"    index  : {r['opts']}")
        print(f"    built  : mzpeak-convert {r['bver']}: {r['built']}")
        print(f"    sw     : {r['sw']}  dp={r['dps']}")
        for note in notes(r):
            print(f"    note   : {note}")
    return 1 if npin else 0


def notes(r):
    """The recurring differences, named so each gets the right fix instead of a reflex re-pin."""
    out = []
    if "--no-vendor" in r["only_arch"]:
        out.append("--no-vendor was the box harness's default for a flag-less recipe until mzPeakConverter "
                   "eff7e34 (now only where no descriptor governs the unit): a flag-less pin builds bare, "
                   "so pin --no-vendor to keep this archive or let the next rebuild embed the vendor side-files")
    if r["only_desc"] and not r["only_arch"]:
        out.append("the descriptor asks for a flag the archive does not record: the recipe changed after the "
                   "build, or the converter did not know the flag yet; the next corpus pass rebuilds this unit")
    if "--via-msconvert" in r["only_arch"]:
        out.append("the msconvert FALLBACK built this archive (native lane refused or failed; the box log says "
                   "which). Re-pin only when the refusal is by design; a fixed native failure clears on rebuild")
    if "--via-msconvert" in r["only_desc"]:
        out.append("the box strips --via-msconvert and the native lane succeeded: re-pin to what the archive "
                   "records (D17)")
    return out


if __name__ == "__main__":
    sys.exit(main())
