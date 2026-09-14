#!/usr/bin/env python3
"""Self-check for corpus_lib's conversion-unit rules — what the site lists, what sync-s3.sh --prune
deletes and what it refuses to, what gets uploaded, and the raw size an mzPeak is measured against.
Run:  python3 scripts/test_corpus_lib.py"""
import fnmatch, os, shutil, stat, sys, tempfile, time, zipfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus_lib as C

TMP = tempfile.mkdtemp(prefix="corpus-lib-test.")
C.REPO, C.DATA = TMP, os.path.join(TMP, "data")
open(os.path.join(TMP, "REMOVED.md"), "w").write("# Removed datasets\n\n## ims-examples/GONE — retired (removed 2026-09-11)\n")


def dataset(group, yaml_text="", files=()):
    """A descriptor for <tile>/<id> plus local files of the given sizes."""
    tile, id_ = group.split("/")
    dd = os.path.join(C.DATA, tile, id_)
    os.makedirs(dd, exist_ok=True)
    open(os.path.join(dd, id_ + ".yaml"), "w").write(f"id: {id_}\ntile: {tile}\ntitle: {id_}\n{yaml_text}")
    for rel, size in files:
        p = os.path.join(dd, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(b"x" * size)
    return os.path.join(dd, id_ + ".yaml")


def objs(group, **sizes):
    return [{"Key": f"{group}/{r}", "Size": s} for r, s in sizes.items()]


def bucket(group, *rels):
    return [{"Key": f"{group}/{r}", "Size": 1} for r in rels]


def prune(listing, pending=()):
    stale, held = C.stale_keys(listing, pending)
    return sorted(k for k, _ in stale), dict(held)


# 1. only the descriptor's unit is kept: another run, a README and a deposit archive go; sidecars match in any
#    case, and a unit whose local sidecar is not on the bucket at its size is held
g = "general-ms/TWO"
dataset(g, files=[("a.wiff", 3), ("a.wiff.scan", 4), ("b.wiff", 5)])
listing = [{"Key": f"{g}/a.wiff", "Size": 3}, {"Key": f"{g}/a.WIFF.SCAN", "Size": 4}] + \
    bucket(g, "a.mzpeak", "b.mzpeak", "b.wiff", "b.wiff.scan", "README.md", "Deposit.zip")
stale, held = prune(listing)
assert stale == [f"{g}/{r}" for r in ("Deposit.zip", "README.md", "b.mzpeak", "b.wiff", "b.wiff.scan")] and not held, (stale, held)
stale, held = prune([o for o in listing if not o["Key"].endswith("SCAN")])
assert stale == [] and "a.wiff.scan" in held[g], (stale, held)

# 2. a deposit archive is held until the whole unit is on the bucket: the unit itself, every file of the unit on
#    this disk at its size, and the recorded raw_bytes; a dry run's pending uploads count
g = "ims-examples/ZIP"
dataset(g, "convert:\n  input: run.d\n")
stale, held = prune(bucket(g, "run.mzpeak", "Deposit.zip"))
assert stale == [] and "run.d" in held[g], (stale, held)
stale, held = prune(bucket(g, "run.mzpeak", "Deposit.zip"), pending=[(f"{g}/run.d/analysis.tdf", 7)])
assert stale == [f"{g}/Deposit.zip"] and not held, (stale, held)
g = "ims-examples/PART"
dataset(g, "convert:\n  input: p.d\n", files=[("p.d/x", 5), ("p.d/y", 7), ("p.d/analysis.tdf", 0)])
stale, held = prune(objs(g, **{"p.mzpeak": 1, "p.d/x": 5, "Deposit.zip": 9}))
assert stale == [] and "p.d/y" in held[g] and "analysis.tdf" not in held[g], (stale, held)
g = "ims-examples/RB"
dataset(g, "convert:\n  input: q.raw\nraw_bytes: 100\n")
stale, held = prune(objs(g, **{"q.mzpeak": 1, "q.raw/_A": 60, "Deposit.zip": 9}))
assert stale == [] and "60 of 100" in held[g], (stale, held)
stale, held = prune(objs(g, **{"q.mzpeak": 1, "q.raw/_A": 60, "q.raw/_B": 40, "Deposit.zip": 9}))
assert stale == [f"{g}/Deposit.zip"] and not held, (stale, held)

# 3. flag inputs count from the descriptor alone (nothing on this disk); the vendor raw of an mzML unit goes;
#    a missing flag input holds the whole group
g = "sdrf-examples/SDRF"
dataset(g, "convert:\n  input: mzml/x.mzML\n  flags: --zstd-level 12 --sdrf S.sdrf.tsv --image=data/sdrf-examples/SDRF/img/o.png\n")
listing = bucket(g, "mzml/x.mzML", "mzml/x.mzpeak", "S.sdrf.tsv", "img/o.png", "mzml/y.mzML", "raw/x.raw", "raw/urls.txt")
stale, held = prune(listing)
assert stale == [f"{g}/mzml/y.mzML", f"{g}/raw/urls.txt", f"{g}/raw/x.raw"] and not held, (stale, held)
stale, held = prune([o for o in listing if not o["Key"].endswith("S.sdrf.tsv")])
assert stale == [] and "S.sdrf.tsv" in held[g], (stale, held)

# 4. the optical image mzpeak-convert embeds beside its input stays; other pictures go; an imzML without its .ibd,
#    or a .wiff without its .wiff.scan, is held — with nothing of it on this disk too
g = "imzml-examples/MSI"
dataset(g, "convert:\n  input: m.imzML\n")
listing = bucket(g, "m.imzML", "m.ibd", "m.mzpeak", "m-opticalimage.tif", "m-OpticalImage.TIF", "m.jpg", "m-results.csv")
stale, held = prune(listing)
assert stale == [f"{g}/m-results.csv", f"{g}/m.jpg"] and not held, (stale, held)
stale, held = prune([o for o in listing if not o["Key"].endswith(".ibd")])
assert stale == [] and "m.ibd" in held[g], (stale, held)
g = "tof-grid-examples/WS"
dataset(g, "convert:\n  input: w.wiff\n")
stale, held = prune(bucket(g, "w.wiff", "w.mzpeak", "Deposit.zip"))
assert stale == [] and "w.wiff.scan" in held[g], (stale, held)

# 5. <unit>.zip stands in for the <unit>/ bundle — only for it, and only at the zip's declared size: a truncated zip
#    or one of no declared size (a 0-byte object here) does not, and a unit on the bucket only as such a zip is held
g = "ims-examples/UZ"
dataset(g, "convert:\n  input: u.d\nfiles:\n- {url: 'https://x/u.d.zip', path: u.d.zip, bytes: 1, unpack: zip}\n")
stale, _ = prune(bucket(g, "u.d.zip", "u.d/analysis.tdf", "u.mzpeak"))
assert stale == [f"{g}/u.d/analysis.tdf"], stale
g = "ims-examples/UZB"
dataset(g, "convert:\n  input: u.d\nfiles:\n- {url: 'https://x/u.d.zip', path: u.d.zip, bytes: 99, unpack: zip}\n")
stale, held = prune(bucket(g, "u.d.zip", "u.d/analysis.tdf", "u.mzpeak"))
assert stale == [] and not held, (stale, held)
g = "ims-examples/UZN"
dataset(g, "convert:\n  input: u.d\n")
stale, held = prune(objs(g, **{"u.d.zip": 0, "u.d/analysis.tdf": 1, "u.mzpeak": 1}))
assert stale == [] and not held, (stale, held)
stale, held = prune(objs(g, **{"u.d.zip": 0, "u.mzpeak": 1, "Deposit.zip": 9}))
assert stale == [] and "u.d.zip" in held[g], (stale, held)

# 6. the recorded unit wins over a same-named mzML that arrives later (the auto order would pick the mzML)
g = "general-ms/REC"
dataset(g, "unit: a.raw\n", files=[("a.raw", 3), ("a.mzML", 2)])
assert C.dataset_unit(C.load_dataset(C.descriptor_for("general-ms", "REC"))) == ("recorded", "a.raw")
stale, held = prune(objs(g, **{"a.mzpeak": 1, "a.raw": 3, "a.mzML": 2}))
assert stale == [f"{g}/a.mzML"] and not held, (stale, held)

# 7. retired (REMOVED.md) goes whole; no descriptor and not retired is held; converted-nothing goes whole unless the
#    descriptor names input files; a unit converted elsewhere keeps its .mzpeak, zip and optical image; loose tile-root
#    files go; other tiles, the tile's _catalog.md and 'tile//x', 'tile/./x' keys are left alone
dataset("sdrf-examples/NONE", "files: []\n")
dataset("general-ms/NEWRAW", "files:\n- {url: 'https://x/r.raw', path: r.raw}\n")
dataset("ims-examples/ELSE")
listing = (bucket("ims-examples/GONE", "En.mzpeak", "En.wiff") + bucket("ims-examples/NEW", "n.mzpeak")
           + bucket("sdrf-examples/NONE", "mzml/a.mzML") + bucket("general-ms/NEWRAW", "r.raw")
           + bucket("ims-examples/ELSE", "k.mzpeak", "k.raw.zip", "k-opticalimage.png", "README.md")
           + [{"Key": k, "Size": 1} for k in ("general-ms/README.md", "general-ms/_catalog.md", "pwiz-examples/X/y.zip",
                                               "ims-examples//x", "ims-examples/./x", "index.html")])
stale, held = prune(listing)
assert stale == ["general-ms/README.md", "ims-examples/ELSE/README.md", "ims-examples/GONE/En.mzpeak",
                 "ims-examples/GONE/En.wiff", "sdrf-examples/NONE/mzml/a.mzML"], stale
assert sorted(held) == ["general-ms/NEWRAW", "ims-examples/NEW"], held
stale, held = prune(bucket("ims-examples/ELSE", "k.mzpeak", "README.md"))
assert stale == [] and "raw beside k.mzpeak" in held["ims-examples/ELSE"], (stale, held)

# 8. publish: a local bundle goes up as a tree without probe stubs, with its optical image and flag inputs; once the
#    bucket holds <unit>.zip at its declared size it stays that zip; a truncated download, a file an unzip cut short
#    beside its archive, or an older .mzpeak than the bucket's, never goes up; pwiz-examples publishes nothing
y = dataset("ims-examples/PUB", "convert:\n  input: r[1].d\n  flags: --sdrf t.tsv --image \"img dir/a b.png\"\n"
            "files:\n- {url: 'https://x/t.tsv', path: t.tsv, bytes: 5}\n",
            files=[("r[1].d/analysis.tdf", 0), ("r[1].d/analysis.tdf_bin", 9), ("img dir/a b.png", 1), ("t.tsv", 3),
                   ("r[1]-opticalimage.tif", 2)])
flt = C.publish_filters(y)
assert flt == ["--include", "r[[]1[]].mzpeak", "--include", "r[[]1[]].d/*", "--include", "r[[]1[]]-opticalimage.tif",
               "--include", "t.tsv", "--include", "img dir/a b.png",
               "--exclude", "r[[]1[]].d/analysis.tdf", "--exclude", "t.tsv"], flt
assert fnmatch.fnmatch("r[1].d/analysis.tdf_bin", flt[3]) and not fnmatch.fnmatch("r1.d/analysis.tdf_bin", flt[3])
assert C.publish_filters(y, {"ims-examples/PUB/r[1].d.zip": (1, 0.0)})[3] == "r[[]1[]].d/*"   # that zip has no declared size
y = dataset("ims-examples/PUBZ", "convert:\n  input: z.d\nfiles:\n- {url: 'https://x/z.d.zip', path: z.d.zip, bytes: 99, unpack: zip}\n",
            files=[("z.d/analysis.tdf_bin", 4), ("z.d.zip", 10), ("z.mzpeak", 5)])
flt = C.publish_filters(y, {"ims-examples/PUBZ/z.mzpeak": (6, time.time() + 1000)})
assert flt[:4] == ["--include", "z.mzpeak", "--include", "z.d/*"] and flt[-4:] == ["--exclude", "z.d.zip", "--exclude", "z.mzpeak"], flt
assert C.publish_filters(y, {"ims-examples/PUBZ/z.d.zip": (99, 0.0)})[3] == "z.d.zip"
g = "general-ms/HALF"
os.makedirs(os.path.join(C.DATA, g))
with zipfile.ZipFile(os.path.join(C.DATA, g, "TD.zip"), "w") as z:
    z.writestr("TD/run.raw/_F1.DAT", b"a" * 10)
    z.writestr("TD/run.raw/_F2.DAT", b"b" * 10)
nz = os.path.getsize(os.path.join(C.DATA, g, "TD.zip"))
y = dataset(g, "convert:\n  input: TD/run.raw\nfiles:\n- {url: 'https://x/TD.zip', path: TD.zip, bytes: %d, unpack: zip}\n" % nz,
            files=[("TD/run.raw/_F1.DAT", 4)])                  # unzip cut short after 4 bytes, archive kept
assert C.publish_filters(y)[-2:] == ["--exclude", "TD/run.raw/_F1.DAT"], C.publish_filters(y)
stale, held = prune(objs(g, **{"TD/run.mzpeak": 1, "TD/run.raw/_F1.DAT": 10, "TD/run.raw/_F2.DAT": 10, "TD.zip": nz}))
assert stale == [] and "TD/run.raw/_F1.DAT" in held[g], (stale, held)
assert C.publish_filters(dataset("pwiz-examples/PW", "convert:\n  input: p.mzML\n", files=[("p.mzML", 1)])) == []

# 9. auto units match their extension in any case; sidecars are published as spelled on disk
dd = os.path.dirname(dataset("general-ms/UP", files=[("blank1.D/AcqData/MSScan.bin", 2)]))
assert C.find_unit(dd, "auto") == os.path.join(dd, "blank1.D")
y = dataset("general-ms/WF", files=[("S.WIFF", 2), ("S.WIFF.SCAN", 3)])
assert C.publish_filters(y) == ["--include", "S.mzpeak", "--include", "S.WIFF", "--include", "S.WIFF.SCAN"], C.publish_filters(y)

# 10. flag values: --opt=value, repo-root and folder-relative paths; a path that leaves the folder is not an input
d = C.load_dataset(dataset("general-ms/FL", "convert:\n  flags: --sdrf=../other.tsv --image data/general-ms/FL/o.tif "
                                            "--image ./p.png --zstd-level 3\n"))
assert C.flag_inputs(d) == ["o.tif", "p.png"], C.flag_inputs(d)

# 11. raw_bytes: a .wiff counts its sidecars, mzML is not raw, a zip counts what it stores (not __MACOSX);
#     zip_unit takes vendor raw only
two = os.path.join(C.DATA, "general-ms", "TWO")
assert C.raw_bytes(os.path.join(two, "a.wiff")) == 7
open(os.path.join(two, "m.mzML"), "w").write("x")
assert C.raw_bytes(os.path.join(two, "m.mzML")) is None
z = os.path.join(two, "k.raw.zip")
with zipfile.ZipFile(z, "w") as zf:
    zf.writestr("k.raw/_FUNC001.DAT", b"x" * 10)
    zf.writestr("__MACOSX/k.raw/._FUNC001.DAT", b"x" * 4)
assert C.raw_bytes(z) == 10
mz = os.path.dirname(dataset("general-ms/MZZ", files=[("run.mzpeak", 1)]))
with zipfile.ZipFile(os.path.join(mz, "run.mzML.zip"), "w") as zf:
    zf.writestr("run.mzML", b"x" * 100)
assert C.zip_unit(mz) is None
with zipfile.ZipFile(os.path.join(mz, "run.raw.zip"), "w") as zf:
    zf.writestr("run.raw/_FUNC001.DAT", b"x" * 100)
assert C.zip_unit(mz) == os.path.join(mz, "run.raw.zip")

# 12. set_key quotes strings, keeps comments, other keys and the file mode; descriptors are <id>.yaml only;
#     control characters in keys stop the plan; the dry-run reader and the post-prune check
y = os.path.join(C.DATA, "ims-examples", "ZIP", "ZIP.yaml")
open(y, "w").write("# a comment\nid: ZIP\ntile: ims-examples\nconvert:\n  input: run.d\n")
os.chmod(y, 0o644)
C.set_key(y, "raw_bytes", 42)
C.set_key(y, "raw_bytes", 43)
C.set_key(y, "unit", "dir/a b, c: d.raw")
text = open(y).read()
assert text.startswith("# a comment\n") and text.count("raw_bytes:") == 1 and stat.S_IMODE(os.stat(y).st_mode) == 0o644
assert C.load(y)["raw_bytes"] == 43 and C.load(y)["unit"] == "dir/a b, c: d.raw" and C.load(y)["convert"]["input"] == "run.d"
os.makedirs(os.path.join(C.DATA, "general-ms", "META"))
open(os.path.join(C.DATA, "general-ms", "META", "meta.json"), "w").write("{}")
assert C.descriptor_for("general-ms", "META") is None and C.descriptor_for("general-ms", ".") is None
try:
    C.stale_keys([{"Key": "general-ms/TWO/a\nb", "Size": 1}])
    raise AssertionError("a key with a newline must stop the plan")
except ValueError:
    pass
assert C.dryrun_uploads([f"(dryrun) upload: {z} to s3://v09/general-ms/TWO/k.raw.zip\n", "noise\n"], "v09") == \
    [("general-ms/TWO/k.raw.zip", os.path.getsize(z))]
before = [{"Key": k, "Size": 1} for k in ("a", "b", "c")]
assert C.verify_prune(before, [{"Key": "a", "Size": 1}], ["b"]) == (["c"], [])
assert C.verify_prune(before, [{"Key": "a", "Size": 1}, {"Key": "b", "Size": 1}, {"Key": "c", "Size": 1}], ["c"]) == ([], ["c"])

# 13. an empty or title-less descriptor holds its dataset instead of pruning it as converted-nothing
g = "general-ms/NOTITLE"
os.makedirs(os.path.join(C.DATA, g), exist_ok=True)
open(os.path.join(C.DATA, g, "NOTITLE.yaml"), "w").write("")
stale, held = prune(bucket(g, "x.raw", "README.md"))
assert stale == [] and "title" in held[g], (stale, held)

shutil.rmtree(TMP)
print("corpus_lib unit rules: ok")
