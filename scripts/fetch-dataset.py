#!/usr/bin/env python3
"""Download a dataset's files from its descriptor (data/<tile>/<id>/<id>.yaml).

Creates  data/<tile>/<id>/  and fetches every entry in `files` into it. IDEMPOTENT: a file already
present at the right size (or non-empty, when no size is given) is skipped, so re-running only
fetches what's missing. Handles FTP/HTTP, MassIVE (no resume), and "unpack: zip": an archive is done
only when every file it holds is unpacked at its stored size — then it is recorded and left in place;
an archive at its declared size is unpacked again without fetching it again.

Usage:
    scripts/fetch-dataset.py <id>.yaml [...]   # specific descriptor(s)
    scripts/fetch-dataset.py --all             # every dataset
    scripts/fetch-dataset.py --id PXD000155
Requires: curl (and unzip for "unpack: zip" entries).
"""
import os, sys, subprocess, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus_lib as C


def _size(p):
    return os.path.getsize(p) if os.path.isfile(p) else -1


def _curl(url, target):
    resume = [] if "DownloadResultFile" in url else ["-C", "-"]   # MassIVE has no range/resume
    rc = subprocess.run(["curl", "-fL", "--retry", "5", "--retry-delay", "3", *resume,
                         "-o", target, url]).returncode
    if rc in (33, 36) and _size(target) > 0:   # resume refused but file already complete
        rc = 0
    return rc


def _unpacked(zip_path, dest):
    """True when every file `zip_path` holds (not __MACOSX) exists in `dest` at its stored size."""
    try:
        infos = [i for i in zipfile.ZipFile(zip_path).infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
    except (zipfile.BadZipFile, OSError):
        return False
    return bool(infos) and all(_size(os.path.join(dest, i.filename)) == i.file_size for i in infos)


def fetch_one(dpath):
    d = C.load_dataset(dpath)
    dest = os.path.join(C.DATA, d["tile"], d["id"])
    os.makedirs(dest, exist_ok=True)
    files = d.get("files") or []
    if not files:
        print(f"[{d['id']}] description-only (no files) — nothing to download")
        return 0
    got = skipped = failed = 0
    for f in files:
        url, rel, want, unpack = f["url"], f["path"], f.get("bytes"), f.get("unpack")
        target = os.path.join(dest, rel)
        if not os.path.abspath(target).startswith(os.path.abspath(dest) + os.sep):
            print(f"[{d['id']}] unsafe path {rel!r} — skipped"); failed += 1; continue
        marker = target + ".extracted"
        if unpack and os.path.exists(marker):
            skipped += 1; continue
        at_size = want is not None and _size(target) == want
        if unpack == "zip" and (at_size or (want is None and _size(target) > 0)) and _unpacked(target, dest):
            open(marker, "w").close(); skipped += 1; continue      # unpacked earlier, marker lost: keep the archive
        if not unpack and os.path.isfile(target) and ((want is None and _size(target) > 0) or at_size):
            skipped += 1; continue
        os.makedirs(os.path.dirname(target) or dest, exist_ok=True)
        if not (unpack == "zip" and at_size):                     # a complete archive is unpacked, not fetched again
            print(f"[{d['id']}] fetch {rel}")
            if _curl(url, target) != 0:
                print(f"[{d['id']}] FAIL {rel}"); failed += 1
                if _size(target) == 0 and os.path.isfile(target): os.remove(target)
                continue
            if want is not None and _size(target) != want:
                print(f"[{d['id']}] WARN {rel}: got {_size(target)} expected {want}")
        if unpack == "zip":
            if subprocess.run(["unzip", "-o", "-q", target, "-d", dest]).returncode != 0 or not _unpacked(target, dest):
                print(f"[{d['id']}] FAIL unzip {rel} — archive kept, not recorded as unpacked"); failed += 1; continue
            os.remove(target); open(marker, "w").close()
        got += 1
    print(f"[{d['id']}] downloaded={got} skipped={skipped} failed={failed}  ->  {dest}")
    return 1 if failed else 0


def main(argv):
    rc = 0
    for p in C.resolve(argv):
        rc |= fetch_one(p)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
