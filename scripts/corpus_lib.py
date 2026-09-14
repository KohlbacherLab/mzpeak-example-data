#!/usr/bin/env python3
"""Shared helpers for the YAML dataset-descriptor harness.

A dataset is one folder  data/<tile>/<id>/  holding a descriptor  <id>.yaml :

    id: PXD000155
    tile: general-ms
    title: Thermo LTQ Velos
    description: ...
    files:
      - {url: https://.../run.raw, path: run.raw, bytes: 16809984}
    convert: {flags: --via-msconvert}      # optional

A tile is one folder  data/<tile>/  with a  _tile.yaml  header (slug/title/icon/accent/...).

As a CLI:
    python3 scripts/corpus_lib.py --all | --published | --id PXD000155 | data/<tile>/<id>/<id>.yaml
        one "<descriptor-path>\t<tile>\t<id>" line per matched dataset (--published: synced tiles only)
    python3 scripts/corpus_lib.py --published-tiles
        the tiles synced to the bucket, one per line
    python3 scripts/corpus_lib.py --publish <descriptor> [--listing <list-objects-v2.json>]
        the `aws s3 sync` filter arguments of what the dataset publishes, one per line (publish_filters)
    python3 scripts/corpus_lib.py --stale <list-objects-v2.json> [--pending <key<TAB>bytes file>]
        "<bytes>\t<key>" for every published object no conversion uses, and "held\t<group>\t<reason>" on
        stderr for each dataset it refuses to prune (stale_keys)
    python3 scripts/corpus_lib.py --dryrun-uploads <bucket>  < aws-dry-run-output
        "<key>\t<bytes>" for each "(dryrun) upload:" line
    python3 scripts/corpus_lib.py --verify-prune <before.json> <after.json> <stale.tsv>
        exit 1 unless the bucket after a prune is the bucket before minus exactly the deleted keys
"""
import os, re, sys, glob, json, shlex, tempfile, zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
# Tiles synced to the bucket. pwiz-examples is deliberately EXCLUDED: it is the ProteoWizard
# vendor_readers conformance corpus (many small per-vendor reader-regression archives, kept LOCAL
# only as the converter's broad-format net).
PUBLISHED_TILES = ("imzml-examples", "general-ms", "sdrf-examples", "ims-examples", "tof-grid-examples")


def load(path):
    """Load a descriptor (.yaml/.yml) or a legacy .json."""
    if path.endswith(".json"):
        return json.load(open(path))
    try:
        import yaml
    except ImportError:
        sys.exit("This needs PyYAML.  Install it:  pip install pyyaml")
    return yaml.safe_load(open(path))


def load_dataset(path):
    """Load a dataset descriptor and make the FOLDER authoritative: id and tile are taken from
    data/<tile>/<id>/, and any id:/tile: written in the file must match (else a clear error). So
    copying the template into the right folder is enough -- you can't silently mis-file a dataset."""
    d = load(path) or {}
    rel = os.path.relpath(os.path.abspath(path), DATA).split(os.sep)
    if len(rel) >= 3:                                    # data/<tile>/<id>/<file>
        for key, val in (("tile", rel[0]), ("id", rel[1])):
            if d.get(key) not in (None, "", val):
                sys.exit(f"{path}: '{key}: {d[key]}' does not match its folder '{val}' — "
                         f"rename the folder/file to the id, or fix the field.")
            d[key] = val
    return d


def tiles():
    return sorted(os.path.basename(os.path.dirname(p))
                  for p in glob.glob(os.path.join(DATA, "*", "_tile.yaml")))


# ── local path -> S3 mapping ────────────────────────────────────────────────────────────────────
# ONE definition of where a corpus file lands in the bucket. All three publishers agree on the
# prefix transform -- data/<tile>/<id>/<rel> -> <tile>/<id>/<rel> -- and differ only in WHICH files
# they upload (sync-s3.sh and update.sh: each dataset's converted unit, see publish_filters;
# build-corpus-site.sh: _catalog.md for all 6). Keep the transform here so a TOC, a conversion
# target and a sync can never disagree about an object's address.
DEFAULT_BUCKET = os.environ.get("BUCKET", "v09")
DEFAULT_ENDPOINT = os.environ.get("ENDPOINT", "https://object.storage.eu01.onstackit.cloud")


def s3_key(path):
    """data/<tile>/<id>/<rel> -> '<tile>/<id>/<rel>' (POSIX separators, no bucket)."""
    rel = os.path.relpath(os.path.abspath(path), DATA)
    if rel.startswith(os.pardir):
        raise ValueError("%s is outside %s" % (path, DATA))
    return rel.replace(os.sep, "/")


def s3_uri(path, bucket=None):
    return "s3://%s/%s" % (bucket or DEFAULT_BUCKET, s3_key(path))


def public_url(path, endpoint=None, bucket=None):
    """Browsable https URL. Percent-encoded: corpus paths contain spaces and parentheses."""
    try:
        from urllib.parse import quote
    except ImportError:                     # py2 safety net; the harness is py3 everywhere
        from urllib import quote
    ep = (endpoint or DEFAULT_ENDPOINT).rstrip("/")
    return "%s/%s/%s" % (ep, bucket or DEFAULT_BUCKET, quote(s3_key(path)))


def local_path(key):
    """Inverse of s3_key: '<tile>/<id>/<rel>' -> absolute local path under DATA."""
    return os.path.join(DATA, *key.split("/"))


def tile_descriptor(tile):
    return os.path.join(DATA, tile, "_tile.yaml")


def descriptor_for(tile, id_):
    """data/<tile>/<id>/<id>.yaml (or .yml/.json), the descriptor of that folder; None when there is none."""
    folder = os.path.join(DATA, tile, id_)
    if id_ in ("", ".", "..") or not os.path.isdir(folder):
        return None
    names = set(os.listdir(folder))            # exact names: on APFS META.json would also match meta.json
    for ext in ("yaml", "yml", "json"):
        if f"{id_}.{ext}" in names and os.path.isfile(os.path.join(folder, f"{id_}.{ext}")):
            return os.path.join(folder, f"{id_}.{ext}")
    return None


def dataset_descriptors(tile="*"):
    """Every dataset descriptor, one per data/<tile>/<id>/ folder (descriptor_for)."""
    out = []
    for folder in glob.glob(os.path.join(DATA, tile, "*", "")):
        t, i = os.path.normpath(folder).split(os.sep)[-2:]
        p = descriptor_for(t, i)
        if p:
            out.append(p)
    return sorted(out)


def resolve(args):
    """Selector (--all | --id X | explicit descriptor paths) -> list of descriptor paths."""
    if not args or "--all" in args:
        return dataset_descriptors()
    if "--id" in args:
        wid = args[args.index("--id") + 1]
        hits = [p for p in dataset_descriptors() if load_dataset(p).get("id") == wid]
        if not hits:
            sys.exit(f"no dataset descriptor with id {wid}")
        return hits
    return [a for a in args if a.endswith((".yaml", ".yml", ".json"))]


def retired():
    """`<tile>/<id>` of every dataset REMOVED.md records as removed (its '## <tile>/<id> …' headings)."""
    try:
        text = open(os.path.join(REPO, "REMOVED.md"), encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"^##\s+(\S+/\S+)\s", text, re.M))


# ── the conversion unit: the one thing a dataset converts, and so the one thing it publishes ────
RAW_EXTS = (".mzml", ".imzml", ".raw", ".d", ".wiff", ".lcd", ".baf")             # auto: first extension with a hit
RAW_SUFFIXES = (".d", ".raw", ".wiff", ".wiff.scan", ".wiff2", ".lcd", ".baf")   # vendor raw, lower-case
VENDOR_EXTS = (".d", ".raw", ".wiff", ".lcd", ".baf")                            # a vendor raw unit (not a sidecar)
SIDECARS = {".wiff": (".wiff.scan", ".wiff2"), ".wiff2": (".wiff.scan",), ".imzml": (".ibd",)}
NEEDED = {".imzml": ".ibd", ".wiff": ".wiff.scan", ".wiff2": ".wiff.scan"}          # the sidecar no conversion works without
OPTICAL_EXTS = ("tif", "tiff", "png", "jpg", "jpeg")   # mzpeak-convert embeds <stem>-opticalimage.<ext> beside its input
PROBE_STUBS = ("analysis.tdf", "analysis.tsf", "analysis.baf")   # 0 bytes = left by a SQLite probe, not vendor data
FILE_FLAGS = ("--sdrf", "--image", "--config")                   # mzpeak-convert options that take an input file


def _norm(p):
    return os.path.normpath(p).replace(os.sep, "/")


def dsize(p):
    """Bytes of a unit: a directory is summed, a file taken directly."""
    if os.path.isdir(p):
        return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs)
    return os.path.getsize(p) if os.path.exists(p) else 0


def find_unit(dd, spec):
    """The input unit in dataset folder `dd`: `spec` when it names one, or for 'auto' the shallowest file or
    folder with a raw extension, taken in RAW_EXTS order. Case-insensitive (blank1.D is a .d unit); follows
    symlinked folders once."""
    if spec and spec != "auto":
        p = os.path.join(dd, spec)
        return p if os.path.exists(p) else None
    hits, seen = {}, set()
    for root, dirs, files in os.walk(dd, followlinks=True):
        real = os.path.realpath(root)
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for name in dirs + files:
            ext = os.path.splitext(name)[1].lower()
            if ext in RAW_EXTS and not name.startswith("."):
                hits.setdefault(ext, []).append(os.path.join(root, name))
    for ext in RAW_EXTS:
        if ext in hits:
            return sorted(hits[ext], key=lambda h: (h.count(os.sep), h))[0]
    return None


def raw_bytes(unit):
    """Uncompressed bytes of a vendor-raw unit — the raw an mzPeak is measured against, never the
    deposit archive it came in: a .d/.raw bundle summed, a .wiff with its .wiff.scan/.wiff2, or, for a
    unit kept only as a zip holding that one unit, the sizes stored inside the zip. None for an
    mzML/imzML input, which is not raw."""
    if unit.lower().endswith(".zip"):
        import zipfile
        return sum(i.file_size for i in zipfile.ZipFile(unit).infolist() if not i.filename.startswith("__MACOSX/"))
    stem = os.path.splitext(unit)[0]
    if unit[len(stem):].lower() not in RAW_SUFFIXES:
        return None
    return sum(dsize(p) for p in glob.glob(glob.escape(stem) + ".*") if p[len(stem):].lower() in RAW_SUFFIXES)


def _zip_tops(z):
    """The top-level names a zip holds (not __MACOSX), or None when it does not open as a zip."""
    import zipfile
    try:
        return {n.split("/")[0] for n in zipfile.ZipFile(z).namelist() if not n.startswith("__MACOSX/")}
    except (zipfile.BadZipFile, OSError):
        return None


def zip_unit(dd):
    """A unit converted elsewhere and kept here only as its zip: the one local `<stem>.<vendor ext>.zip` that
    holds a single vendor-raw top-level entry and sits beside that stem's .mzpeak (or its .built stamp)."""
    found = []
    for z in glob.glob(os.path.join(glob.escape(dd), "**", "*.zip"), recursive=True):
        stem, ext = os.path.splitext(z[:-len(".zip")])
        if ext.lower() not in VENDOR_EXTS or not (os.path.exists(stem + ".mzpeak") or os.path.exists(stem + ".mzpeak.built")):
            continue
        tops = _zip_tops(z)
        if tops and len(tops) == 1 and os.path.splitext(next(iter(tops)))[1].lower() in VENDOR_EXTS:
            found.append(z)
    return found[0] if len(found) == 1 else None


def set_key(path, key, value):
    """Set a top-level `key: value` in a YAML descriptor, keeping its comments and layout. A string is written
    JSON-quoted (valid YAML whatever the path holds); the file is replaced atomically, keeping its mode."""
    val = json.dumps(value) if isinstance(value, str) else value
    lines, new = open(path).read().splitlines(), f"{key}: {val}"
    hit = [i for i, ln in enumerate(lines) if ln.startswith(key + ":")]
    if hit:
        lines[hit[0]] = new
    else:
        lines.append(new)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".set_key.")
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)


def _on_disk_spelling(dd, rel):
    """`rel` with each component spelled as on disk where only its case differs (APFS matches either way,
    the bucket does not); unchanged where the path does not exist here."""
    cur, parts = dd, []
    for comp in rel.split("/"):
        try:
            names = os.listdir(cur)
        except OSError:
            return rel
        if comp not in names:
            match = [n for n in names if n.lower() == comp.lower()]
            if len(match) != 1:
                return rel
            comp = match[0]
        parts.append(comp)
        cur = os.path.join(cur, comp)
    return "/".join(parts)


def flag_inputs(d):
    """Files a dataset's `convert.flags` hand the converter (FILE_FLAGS: an --sdrf table, --image optical
    images, a --config file), relative to its folder — conversion inputs as much as the unit is. Read from
    the descriptor alone, so they count whether or not the file is on this disk. A path may be written
    against the repo root (data/<tile>/<id>/…) or the dataset folder, and as --flag=value; one that leaves
    the folder is not the dataset's."""
    dd = os.path.join(DATA, d["tile"], d["id"])
    root = os.path.join("data", d["tile"], d["id"]) + os.sep
    toks = shlex.split((d.get("convert") or {}).get("flags") or "")
    vals, i = [], 0
    while i < len(toks):
        flag, eq, val = toks[i].partition("=")
        if flag in FILE_FLAGS:
            if eq:
                vals.append(val)
            elif i + 1 < len(toks):
                vals.append(toks[i + 1])
                i += 1
        i += 1
    out = []
    for v in vals:
        v = os.path.normpath(v)
        if os.path.isabs(v):
            v = os.path.relpath(v, dd)
        elif v.startswith(root):
            v = v[len(root):]
        rel = v.replace(os.sep, "/")
        if rel not in (".", "..") and not rel.startswith("../"):
            out.append(_on_disk_spelling(dd, rel))
    return out


def dataset_unit(d):
    """(how, unit): the conversion unit relative to the dataset folder. how is
      'skip'      convert.skip — the raw is kept as is;
      'input'     convert.input names it;
      'recorded'  the `unit` a conversion recorded in the descriptor — what the mzPeak was made from, whatever
                  files arrive beside it later, and whether or not this disk holds it;
      'local'     auto, found on this disk;
      None        no unit."""
    cv = d.get("convert") or {}
    if cv.get("skip"):
        return "skip", None
    spec = cv.get("input", "auto")
    if spec and spec != "auto":
        return "input", _norm(spec)
    if d.get("unit"):
        return "recorded", _norm(d["unit"])
    dd = os.path.join(DATA, d["tile"], d["id"])
    u = find_unit(dd, "auto") if os.path.isdir(dd) else None
    return ("local", _norm(os.path.relpath(u, dd))) if u else (None, None)


def declares_input(d):
    """Whether a descriptor names something to convert: a convert block that is not skip, or a files: entry that
    is raw, an open format or an archive. One that names none (an SDRF/ISA-only study) converts nothing."""
    cv = d.get("convert")
    if cv and not cv.get("skip"):
        return True
    for f in d.get("files") or []:
        p = (f.get("path") or "").lower()
        if f.get("unpack") or p.endswith(".zip") or os.path.splitext(p)[1] in RAW_EXTS or p.endswith(RAW_SUFFIXES):
            return True
    return False


def group_descriptor(group):
    """The loaded descriptor behind a bucket group `<tile>/<id>`, or None when this checkout has none."""
    tile, _, id_ = group.partition("/")
    p = descriptor_for(tile, id_) if tile else None
    return load_dataset(p) if p else None


def _optical(rel, stem):
    tail = rel[len(stem):]                     # any case: on APFS the converter finds -OpticalImage.TIF too
    return rel.startswith(stem) and tail.lower().startswith("-opticalimage.") and tail.rsplit(".", 1)[-1].lower() in OPTICAL_EXTS


def _stem_match(rel, stem):
    return rel.startswith(stem) and len(rel) > len(stem) and rel[len(stem)] in "./"


def _raw_missing(unit, size, zip_ok, d):
    """What of a unit's raw is not on the bucket in full (`size`: rel -> bytes of the group's objects). Nothing
    when <unit>.zip is there at its declared size. Otherwise: the unit itself (a file or a bundle); each
    descriptor file under the unit at its declared bytes; each file of the unit on this disk at its size
    (0-byte probe stubs aside); its sidecars as on this disk, and in any case the one no conversion works
    without (NEEDED: an imzML's .ibd, a .wiff's .wiff.scan); and, when raw_bytes is recorded, at least that many
    bytes across the unit and its sidecars."""
    if zip_ok:
        return []
    stem, ext = os.path.splitext(unit)
    sidecars = SIDECARS.get(ext.lower(), ())
    tree = {r: s for r, s in size.items() if r.startswith(unit + "/")}
    side = {r[len(stem):].lower(): s for r, s in size.items() if r.startswith(stem) and r[len(stem):].lower() in sidecars}
    if unit not in size and not tree:
        return [unit + (f" (the bucket's {unit}.zip is not at a declared size)" if unit + ".zip" in size else "")]
    out = [p for p, f in _declared(d).items() if p.startswith(unit + "/") and f.get("bytes") and size.get(p) != f["bytes"]]
    local = os.path.join(DATA, d["tile"], d["id"], unit)
    if os.path.isdir(local):
        for r, _dirs, fs in os.walk(local):
            for f in fs:
                lp = os.path.join(r, f)
                n = os.path.getsize(lp)
                rel = unit + "/" + _norm(os.path.relpath(lp, local))
                if not (f in PROBE_STUBS and n == 0) and size.get(rel) != n:
                    out.append(rel)
    elif os.path.isfile(local):
        if size.get(unit) != os.path.getsize(local):
            out.append(unit)
        for lp in glob.glob(glob.escape(os.path.join(DATA, d["tile"], d["id"], stem)) + ".*"):
            suf = lp[len(os.path.join(DATA, d["tile"], d["id"], stem)):].lower()
            if suf in sidecars and side.get(suf) != os.path.getsize(lp):
                out.append(stem + suf)
    need = NEEDED.get(ext.lower())
    if need and need not in side:
        out.append(stem + need)
    held_bytes = sum(tree.values()) + size.get(unit, 0) + sum(side.values())
    if d.get("raw_bytes") and held_bytes < d["raw_bytes"]:
        out.append(f"{unit} in full ({held_bytes} of {d['raw_bytes']} bytes on the bucket)")
    return sorted(set(out))


def _declared(d):
    return {_norm(f["path"]): f for f in d.get("files") or [] if f.get("path")}


def unit_keep(files, d, retired_group=False):
    """Split a dataset's bucket objects `(rel, key, size)` by the one rule for "part of what was converted".
    Returns (kept, how, missing), how being
      'unit'    the descriptor's unit (convert.input, the recorded `unit`, or the auto unit on this disk): kept are
                <stem>.mzpeak, the unit (a file, a <unit>/… bundle, or <unit>.zip — which stands in for the bundle
                when it has its declared size), its sidecars (.wiff.scan/.wiff2, .ibd), the
                <stem>-opticalimage.* the converter embeds, and the flag inputs; a same-named file of another
                kind is not kept;
      'bucket'  no unit known here but the bucket holds .mzpeak (converted elsewhere): each <stem>.mzpeak, objects
                named <stem>.… or <stem>/…, <stem>-opticalimage.*, and the flag inputs;
      'none'    a descriptor, no unit, no .mzpeak: nothing is kept — held unless the descriptor names nothing to
                convert (declares_input);
      'retired' no descriptor, and REMOVED.md records the removal: nothing is kept;
      'skip'    convert.skip, the raw is kept as is: everything is kept;
      'unknown' no descriptor and not in REMOVED.md: everything is kept.
    `missing` names what is not on the bucket in full — the .mzpeak, the raw (_raw_missing), a flag input. The
    site lists `kept`; sync-s3.sh --prune never deletes from a group with anything missing."""
    if d is None:
        return ([], "retired", []) if retired_group else (list(files), "unknown", [])
    how, unit = dataset_unit(d)
    if how == "skip":
        return list(files), "skip", []
    inputs = set(flag_inputs(d))
    size = {r: s for r, _k, s in files}
    if unit:
        stem, ext = os.path.splitext(unit)
        sidecars = SIDECARS.get(ext.lower(), ())
        want = (_declared(d).get(unit + ".zip") or {}).get("bytes")
        zip_ok = want is not None and size.get(unit + ".zip") == want      # a truncated or 0-byte zip never stands in

        def keep(rel):
            if rel in (stem + ".mzpeak", unit, unit + ".zip") or rel in inputs:
                return True
            if rel.startswith(unit + "/"):
                return not zip_ok
            if rel.startswith(stem) and rel[len(stem):].lower() in sidecars:
                return True
            return _optical(rel, stem)

        missing = ([] if stem + ".mzpeak" in size else [stem + ".mzpeak"]) + _raw_missing(unit, size, zip_ok, d) \
            + sorted(i for i in inputs if i not in size)
        return [f for f in files if keep(f[0])], "unit", missing
    stems = sorted(r[:-len(".mzpeak")] for r in size if r.lower().endswith(".mzpeak"))
    if not stems:
        why = ["a conversion — the descriptor names input files, but no unit is on this disk and no .mzpeak on the bucket"]
        return [], "none", why if declares_input(d) else []
    kept = [f for f in files if f[0] in inputs or any(_stem_match(f[0], st) or _optical(f[0], st) for st in stems)]
    missing = [f"the raw beside {st}.mzpeak" for st in stems
               if not any(_stem_match(r, st) and not r.lower().endswith(".mzpeak") and r not in inputs for r in size)]
    return kept, "bucket", missing + sorted(i for i in inputs if i not in size)


def unit_only(files, d, retired_group=False):
    """The objects the site lists for a dataset: what unit_keep() keeps."""
    return unit_keep(files, d, retired_group)[0]


def stale_keys(objects, pending=(), tiles=PUBLISHED_TILES):
    """What `sync-s3.sh --prune` deletes, from a list-objects-v2 `Contents` list plus `pending` (key, bytes)
    uploads a dry run has not made: every object of a published tile that unit_keep() does not keep, and the
    loose <tile>/<file> objects beside the tile's _catalog.md. Returns (stale [(key, bytes)], held
    [(group, reason)]): a group with anything missing, or with no descriptor and no REMOVED.md record, is
    held — nothing of it is deleted. Keys with an empty, '.' or '..' <id> are ignored; a key holding a
    control character stops the plan (ValueError)."""
    pending = dict(pending)
    sizes = {o["Key"]: o["Size"] for o in objects}
    sizes.update(pending)
    bad = [k for k in sizes if any(ord(c) < 32 for c in k)]
    if bad:
        raise ValueError(f"bucket key(s) with a control character — refusing to plan deletions: {bad[:3]!r}")
    groups, stale, held = {}, [], []
    for key, size in sorted(sizes.items()):
        parts = key.split("/", 2)
        if parts[0] not in tiles or len(parts) < 2 or parts[1] in ("", ".", ".."):
            continue
        if len(parts) == 2:
            if parts[1] != "_catalog.md" and key not in pending:
                stale.append((key, size))
        elif parts[2]:
            groups.setdefault(parts[0] + "/" + parts[1], []).append((parts[2], key, size))
    gone = retired()
    for group, files in groups.items():
        d = group_descriptor(group)
        if d is not None and not d.get("title"):
            held.append((group, "its descriptor has no title — empty or malformed, so nothing of it is pruned"))
            continue
        kept, how, missing = unit_keep(files, d, group in gone)
        if how == "unknown":
            held.append((group, "no descriptor in this checkout and not recorded in REMOVED.md"))
        elif missing:
            more = f" (+{len(missing) - 6} more)" if len(missing) > 6 else ""
            held.append((group, f"incomplete on the bucket ({how}), missing: {', '.join(missing[:6])}{more}"))
        else:
            keep = {k for _r, k, _s in kept}
            stale += [(k, s) for _r, k, s in files if k not in keep and k not in pending]
    return stale, held


def listing_map(objects):
    """{key: (bytes, LastModified in epoch seconds)} of a list-objects-v2 `Contents` list."""
    from datetime import datetime
    out = {}
    for o in objects:
        try:
            t = datetime.fromisoformat(str(o.get("LastModified", "")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            t = 0.0
        out[o["Key"]] = (o["Size"], t)
    return out


def publish_filters(dpath, listing=None):
    """`aws s3 sync` filter arguments (to follow `--exclude '*'`, relative to the dataset folder) for what a
    dataset publishes — the objects unit_keep() keeps, taken from this disk: <stem>.mzpeak; the unit as a file,
    or as a bundle — <unit>.zip when the bucket holds that zip at its declared size, or this disk holds one at
    that size that opens and holds just the unit; else <unit>/* without the 0-byte analysis.tdf/.tsf/.baf stubs
    a SQLite probe left; its sidecars and <stem>-opticalimage.* as on disk; and the flag inputs. A unit converted
    elsewhere and kept here only as its zip publishes the local .mzpeak and that zip. Never uploaded: a file
    whose size differs from the descriptor's `bytes` (a truncated download) or from its copy in the `unpack: zip`
    archive still beside it (an unzip cut short), or a local .mzpeak of another size than an object the bucket
    got later. Nothing for a tile outside PUBLISHED_TILES, for convert.skip, or for a
    dataset that converted nothing. `listing`: listing_map() of the bucket before syncing."""
    listing = listing or {}
    d = load_dataset(dpath)
    if d["tile"] not in PUBLISHED_TILES:
        return []
    how, unit = dataset_unit(d)
    if how == "skip":
        return []
    dd = os.path.join(DATA, d["tile"], d["id"])
    prefix = f"{d['tile']}/{d['id']}/"
    declared = _declared(d)
    esc = lambda s: re.sub(r"([][*?])", r"[\1]", s)     # aws filters are fnmatch patterns

    def truncated(rel):
        want, lp = (declared.get(rel) or {}).get("bytes"), os.path.join(dd, rel)
        return bool(want) and os.path.isfile(lp) and os.path.getsize(lp) != want

    inc, exc = [], []
    if unit:
        stem, ext = os.path.splitext(unit)
        local = os.path.join(dd, unit)
        inc.append(esc(stem) + ".mzpeak")
        want = (declared.get(unit + ".zip") or {}).get("bytes")
        local_zip = want is not None and os.path.isfile(local + ".zip") and os.path.getsize(local + ".zip") == want \
            and _zip_tops(local + ".zip") == {os.path.basename(unit)}
        if (want is not None and (listing.get(prefix + unit + ".zip") or (None,))[0] == want) or local_zip:
            inc.append(esc(unit) + ".zip")
        elif os.path.isdir(local):
            inc.append(esc(unit) + "/*")
            exc += [esc(_norm(os.path.relpath(os.path.join(r, f), dd))) for r, _, fs in os.walk(local) for f in fs
                    if f in PROBE_STUBS and os.path.getsize(os.path.join(r, f)) == 0]
        else:
            inc.append(esc(unit))
        beside = sorted(_norm(os.path.relpath(p, dd)) for p in glob.glob(glob.escape(os.path.join(dd, stem)) + "*"))
        inc += [esc(r) for r in beside if r[len(stem):].lower() in SIDECARS.get(ext.lower(), ()) or _optical(r, stem)]
    else:
        stems = [_norm(os.path.relpath(p, dd))[:-len(".mzpeak")]
                 for p in sorted(glob.glob(os.path.join(glob.escape(dd), "**", "*.mzpeak"), recursive=True))]
        if not stems:
            return []
        inc += [pat for st in stems for pat in (esc(st) + ".mzpeak", esc(st) + ".*.zip", esc(st) + "-opticalimage.*")]
    inc += [esc(i) for i in flag_inputs(d)]
    for rel in sorted(declared):
        if truncated(rel):
            exc.append(esc(rel))
            print(f"WARN {prefix}{rel}: {os.path.getsize(os.path.join(dd, rel))} B here, {declared[rel]['bytes']} B in "
                  f"the descriptor — not uploaded", file=sys.stderr)
        elif declared[rel].get("unpack") == "zip" and os.path.isfile(os.path.join(dd, rel)):
            try:                                        # the archive is still here: check what an unzip left of it
                with zipfile.ZipFile(os.path.join(dd, rel)) as z:
                    infos = [i for i in z.infolist() if not i.is_dir()]
            except (zipfile.BadZipFile, OSError):
                infos = []
            for i in infos:
                lp = os.path.join(dd, i.filename)
                n = os.path.getsize(lp) if os.path.isfile(lp) else i.file_size
                if n != i.file_size and not (n == 0 and os.path.basename(lp) in PROBE_STUBS):
                    exc.append(esc(_norm(i.filename)))
                    print(f"WARN {prefix}{_norm(i.filename)}: {n} B here, {i.file_size} B in {rel} beside it — "
                          f"not uploaded", file=sys.stderr)
    for lp in sorted(glob.glob(os.path.join(glob.escape(dd), "**", "*.mzpeak"), recursive=True)):
        rel = _norm(os.path.relpath(lp, dd))
        on_bucket = listing.get(prefix + rel)
        if on_bucket and on_bucket[0] != os.path.getsize(lp) and on_bucket[1] > os.path.getmtime(lp):
            exc.append(esc(rel))
            print(f"WARN {prefix}{rel}: the bucket copy ({on_bucket[0]} B) is newer than this one "
                  f"({os.path.getsize(lp)} B) — not uploaded", file=sys.stderr)
    return [a for p in inc for a in ("--include", p)] + [a for p in exc for a in ("--exclude", p)]


def dryrun_uploads(lines, bucket):
    """(key, bytes) of each '(dryrun) upload: <local> to s3://<bucket>/<key>' line of an aws dry run."""
    out = []
    for ln in lines:
        m = re.match(r"\(dryrun\) upload: (.+) to s3://" + re.escape(bucket) + r"/(.+)$", ln.rstrip("\n"))
        if m and os.path.isfile(m.group(1)):
            out.append((m.group(2), os.path.getsize(m.group(1))))
    return out


def verify_prune(before, after, deleted):
    """(lost, still): keys a prune should not have touched that are gone, and deleted keys still listed."""
    b, a, dl = {o["Key"] for o in before}, {o["Key"] for o in after}, set(deleted)
    return sorted((b - dl) - a), sorted(dl & a)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--publish"]:
        listing = {}
        if "--listing" in args:
            listing = listing_map(json.load(open(args[args.index("--listing") + 1])).get("Contents", []))
        for a in publish_filters(args[1], listing):
            print(a)
    elif args[:1] == ["--stale"]:
        pending = []
        if "--pending" in args:
            pending = [(k, int(s)) for k, s in
                       (ln.rstrip("\n").split("\t") for ln in open(args[args.index("--pending") + 1]) if ln.strip())]
        stale, held = stale_keys(json.load(open(args[1])).get("Contents", []), pending)
        for group, why in held:
            print(f"held\t{group}\t{why}", file=sys.stderr)
        for key, s in stale:
            print(f"{s}\t{key}")
    elif args[:1] == ["--dryrun-uploads"]:
        for key, s in dryrun_uploads(sys.stdin, args[1]):
            print(f"{key}\t{s}")
    elif args[:1] == ["--verify-prune"]:
        before = json.load(open(args[1])).get("Contents", [])
        after = json.load(open(args[2])).get("Contents", [])
        deleted = [ln.rstrip("\n").split("\t", 1)[1] for ln in open(args[3]) if ln.strip() and not ln.startswith("#")]
        lost, still = verify_prune(before, after, deleted)
        for k in lost:
            print(f"lost (not deleted by the prune, yet gone)\t{k}")
        for k in still:
            print(f"still listed after its delete\t{k}")
        sys.exit(1 if lost or still else 0)
    elif args[:1] == ["--published-tiles"]:
        print("\n".join(PUBLISHED_TILES))
    else:
        for p in resolve([a for a in args if a != "--published"]):
            d = load_dataset(p)
            if "--published" not in args or d["tile"] in PUBLISHED_TILES:
                print(f"{p}\t{d['tile']}\t{d['id']}")
