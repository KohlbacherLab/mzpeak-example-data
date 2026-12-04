#!/usr/bin/env python3
"""Refresh the committed caches the landing pages are built from (fair/, see fair_lib.py). Read-only towards every
remote: it queries source-repository APIs and reads byte ranges of published objects; it uploads nothing.

    python3 scripts/fair-refresh.py sources                      # fair/sources.tsv from the source records
    python3 scripts/fair-refresh.py index     out/v09-listing.json  # fair/mzpeak-index.json from the PUBLISHED .mzpeak
    python3 scripts/fair-refresh.py checksums out/v09-listing.json  # fair/checksums.tsv from ETag-verified local copies
    python3 scripts/fair-refresh.py stream    out/v09-listing.json KEY...  # ... by downloading these objects (costs bytes)

sources   For every source a published descriptor names (fair_lib.source_refs): title, release date, licence as the
          record states it, creator names (names only, never e-mail addresses), publication DOIs and organism/disease
          terms. APIs: PRIDE v3, MetaboLights ws/studies, MassIVE PROXI, ProteomeCentral PROXI, Zenodo, GitHub. A
          licence string fair_lib.LICENCE_URLS cannot name is left empty, with the verbatim value in licence_evidence.
index     For every .mzpeak in a published tile whose ETag is not cached yet: the ZIP central directory and the
          mzpeak_index.json member are read with HTTP range requests from the public object (a few KB each), so the
          page describes the bytes users download, not a newer local build.
checksums SHA-256 of an object is recorded only when a local copy of the same size hashes to the object's ETag
          (MD5, or the multipart ETag at 8/16/32/64 MiB parts). Nothing is downloaded; an object without such a copy
          keeps no checksum. Rows whose ETag no longer matches the listing are dropped.
stream    SHA-256 of the named objects as downloaded from the public bucket (a single-part ETag is checked too). Use it
          for objects without a matching local copy; it downloads every byte of them.
"""
import hashlib, io, json, os, re, sys, time, urllib.request, zipfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus_lib as C
import fair_lib as F

UA = {"User-Agent": "mzpeak-example-data fair-refresh (read-only)", "Accept": "application/json"}
TODAY = date.today().isoformat()


def get_json(url, timeout=60):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.load(r)
        except Exception as e:                                   # noqa: BLE001 - report and retry, then give up
            err = e
            if getattr(e, "code", None) == 404:
                break
            time.sleep(2 * (attempt + 1))
    print(f"  WARN {url}: {err}", file=sys.stderr)
    return None


def doi_of(s):
    m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", s or "")
    return m.group(0).rstrip(".,;)") if m else ""


def lic(name, url=""):
    """(licence name, URL) only for a value fair_lib can name; else ('', '')."""
    u = url if url in F.LICENCE_NAMES else F.LICENCE_URLS.get((name or "").strip().lower(), "")
    return (F.LICENCE_NAMES[u], u) if u else ("", "")


def names(people):
    out = []
    for p in people:
        n = " ".join(x for x in p if x).strip()
        if n and n not in out:
            out.append(n)
    return "; ".join(out)


def taxon(cv):
    acc = (cv.get("accession") or "").replace("NEWT:", "NCBITaxon:")
    if not re.match(r"^NCBITaxon:\d+$", acc):
        return ""
    return f"{acc}={re.sub(r' \(.*\)$', '', cv.get('name') or '')}"


def from_pride(acc):
    d = get_json(f"https://www.ebi.ac.uk/pride/ws/archive/v3/projects/{acc}")
    if not d or d.get("accession") != acc:
        return None
    ln, lu = lic(d.get("license"))
    about = [taxon(o) for o in d.get("organisms") or []]
    about += [f"{x['accession']}={x.get('name')}" for x in d.get("diseases") or []        # PRIDE also lists "Disease free"
              if re.match(r"^DOID:\d+$", x.get("accession") or "") and not re.search(r"disease free|not available", x.get("name") or "", re.I)]
    return dict(repository="PRIDE", record_url=f"https://www.ebi.ac.uk/pride/archive/projects/{acc}", title=d.get("title"),
                released=d.get("publicationDate"), licence=ln, licence_url=lu,
                licence_evidence=f"PRIDE API v3 'license': {d.get('license')!r}",
                creators=names([(p.get("name"),) for p in (d.get("submitters") or []) + (d.get("labPIs") or [])]),
                citations=" ".join(dict.fromkeys(x for x in (doi_of(r.get("doi")) for r in d.get("references") or []) if x)),
                about="; ".join(x for x in about if x))


def from_metabolights(acc):
    d = get_json(f"https://www.ebi.ac.uk/metabolights/ws/studies/{acc}", timeout=120)
    if not d:
        return None
    ms, st = d.get("mtblsStudy") or {}, ((d.get("isaInvestigation") or {}).get("studies") or [{}])[0]
    ln, lu = lic(ms.get("datasetLicense"), ms.get("datasetLicenseUrl"))
    return dict(repository="MetaboLights", record_url=f"https://www.ebi.ac.uk/metabolights/{acc}", title=st.get("title"),
                released=st.get("publicReleaseDate"), licence=ln, licence_url=lu,
                licence_evidence=f"MetaboLights ws/studies datasetLicense: {ms.get('datasetLicense')!r}, "
                                 f"datasetLicenseUrl: {ms.get('datasetLicenseUrl')!r}",
                creators=names([(p.get("firstName"), p.get("midInitials"), p.get("lastName")) for p in st.get("people") or []]),
                citations=" ".join(dict.fromkeys(x for x in (doi_of(p.get("doi")) for p in st.get("publications") or []) if x)),
                about="")


def _terms(group):
    """A PROXI term group: a list of terms (MassIVE) or {"terms": [...]} (ProteomeCentral)."""
    group = group.get("terms") if isinstance(group, dict) and "terms" in group else group
    return [x for x in (group if isinstance(group, list) else [group]) if isinstance(x, dict)]


def _proxi(d):
    people, dois = [], []
    for c in d.get("contacts") or []:
        people.append((next((x.get("value") for x in _terms(c) if x.get("accession") == "MS:1000586"), None),))
    for p in d.get("publications") or []:
        for x in _terms(p):
            v = doi_of(str(x.get("value") or ""))
            if v and v not in dois:
                dois.append(v)
    taxa = []
    for s in d.get("species") or []:
        ts = _terms(s)
        tid = next((x.get("value") for x in ts if x.get("accession") == "MS:1001467"), None)
        nm = next((x.get("value") for x in ts if x.get("accession") == "MS:1001469"), None)
        if tid and re.match(r"^\d+$", str(tid)):
            taxa.append(f"NCBITaxon:{tid}={nm or ''}")
    return names(people), " ".join(dois), "; ".join(taxa)


def from_massive(acc):
    d = get_json(f"https://massive.ucsd.edu/ProteoSAFe/proxi/v0.1/datasets/{acc}", timeout=90)
    if not d:
        return None
    cr, ci, ab = _proxi(d)
    return dict(repository="MassIVE", record_url=f"https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id={acc}", title=d.get("title"),
                released="", licence="", licence_url="", licence_evidence="MassIVE PROXI record has no licence field",
                creators=cr, citations=ci, about=ab)


def from_proteomecentral(acc):
    d = get_json(f"https://proteomecentral.proteomexchange.org/api/proxi/v0.1/datasets/{acc}", timeout=90)
    if not d:
        return None
    cr, ci, ab = _proxi(d)
    return dict(repository="ProteomeXchange", record_url=f"https://proteomecentral.proteomexchange.org/cgi/GetDataset?ID={acc}",
                title=d.get("title"), released="", licence="", licence_url="",
                licence_evidence="not in PRIDE; ProteomeCentral PROXI record has no licence field",
                creators=cr, citations=ci, about=ab)


def from_zenodo(rid):
    d = get_json(f"https://zenodo.org/api/records/{rid}")
    if not d:
        return None
    md = d.get("metadata") or {}
    lid = (md.get("license") or {}).get("id", "")
    ln, lu = lic(lid)
    rel = [r.get("identifier") for r in md.get("related_identifiers") or []
           if r.get("scheme") == "doi" and r.get("relation") in ("isSupplementTo", "isDescribedBy", "isDocumentedBy", "isCitedBy")]
    return dict(repository="Zenodo", record_url=f"https://zenodo.org/records/{rid}", title=md.get("title"),
                released=md.get("publication_date"), licence=ln, licence_url=lu,
                licence_evidence=f"Zenodo API metadata.license.id: {lid!r}", doi=d.get("doi") or "",
                creators=names([(c.get("name"),) for c in md.get("creators") or []]),
                citations=" ".join(dict.fromkeys(doi_of(x) for x in rel if doi_of(x))), about="")


def from_github(repo):
    d = get_json(f"https://api.github.com/repos/{repo}")
    if not d:
        return None
    spdx = ((d.get("license") or {}).get("spdx_id") or "")
    ln, lu = lic(spdx)
    ev = f"GitHub API repository licence: {spdx or 'none'}"
    return dict(repository="GitHub", record_url=f"https://github.com/{repo}", title=d.get("description") or repo,
                released="", licence=ln, licence_url=lu, licence_evidence=ev, creators="", citations="", about="")


def fetch(sid):
    if re.match(r"^PXD\d{6}$", sid):
        return from_pride(sid) or from_proteomecentral(sid)
    if sid.startswith("MTBLS"):
        return from_metabolights(sid)
    if sid.startswith("MSV"):
        return from_massive(sid)
    kind, _, val = sid.partition(":")
    if kind == "zenodo":
        return from_zenodo(val)
    if kind == "github":
        return from_github(val)
    if kind in ("iprox", "jpost"):
        repo = "iProX" if kind == "iprox" else "jPOST"
        url = dict((r[1], r[3]) for r in F.SOURCE_URLS)[repo].format(val)
        return dict(repository=repo, record_url=url, title="", released="", licence="", licence_url="",
                    licence_evidence=f"{repo} offers no machine-readable licence for {val}; hosting repository of the "
                                     "ProteomeXchange record", creators="", citations="", about="")
    return None


SOURCE_COLS = ["source", "repository", "record_url", "title", "released", "doi", "licence", "licence_url",
               "licence_evidence", "creators", "citations", "about", "checked"]


def overrides():
    """fair/licence-overrides.tsv: a licence a person verified on the record itself where the API states none (or less
    precisely, e.g. GitHub's 'GPL-2.0' for a README that says 'or later'). Only URLs fair_lib can name are accepted."""
    out = {}
    for r in F.read_tsv(os.path.join(F.FAIR, "licence-overrides.tsv")):
        if r.get("licence_url") not in F.LICENCE_NAMES:
            sys.exit(f"licence-overrides.tsv: {r.get('source')}: {r.get('licence_url')!r} is not in fair_lib.LICENCE_NAMES")
        out[r["source"]] = r
    return out


def cmd_sources():
    sids = []
    for p in C.dataset_descriptors():
        d = C.load_dataset(p)
        if d.get("tile") in C.PUBLISHED_TILES:
            sids += [r[0] for r in F.source_refs(d) if r[0] not in sids]
    path = os.path.join(F.FAIR, "sources.tsv")
    old = {r["source"]: r for r in F.read_tsv(path)}
    rows, ov = [], overrides()
    for sid in sorted(sids):
        print(f"  {sid}", file=sys.stderr)
        r = fetch(sid)
        if r is None:
            if sid in old:
                print(f"  keep cached row for {sid} (lookup failed)", file=sys.stderr); rows.append(old[sid]); continue
            r = dict(licence="", licence_url="", licence_evidence="lookup failed")
        if sid in ov:
            o = ov[sid]
            r = dict(r, licence=F.LICENCE_NAMES[o["licence_url"]], licence_url=o["licence_url"],
                     licence_evidence=f"verified by hand on {o.get('checked')}: {o.get('evidence')} (API: {r.get('licence_evidence')})")
        rows.append(dict(r, source=sid, checked=TODAY))
    os.makedirs(F.FAIR, exist_ok=True)
    F.write_tsv(path, rows, SOURCE_COLS,
                "Source records of the published data sets, as their repositories state them (scripts/fair-refresh.py sources).\n"
                "licence/licence_url: only a value the record states and fair_lib can name; empty = not verified, so the pages\n"
                "claim none. creators: names as listed in the record (never e-mail addresses). Do not edit by hand: re-run.")
    print(f"sources: {len(rows)} rows -> {path}; without a licence: "
          + ", ".join(r["source"] for r in rows if not r.get("licence_url")))


class RangeFile(io.RawIOBase):
    """A seekable read-only view of a public object over HTTP range requests (enough for zipfile)."""
    def __init__(self, url, size):
        self.url, self.size, self.pos, self.requests = url, size, 0, 0

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}", "User-Agent": UA["User-Agent"]})
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.status != 206:
                raise IOError(f"{self.url}: range request answered {r.status}")
            data = r.read()
        self.requests += 1
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def published_objects(listing):
    for o in json.load(open(listing))["Contents"]:
        if o["Key"].split("/")[0] in C.PUBLISHED_TILES:
            yield o


def cmd_index(listing):
    path = os.path.join(F.FAIR, "mzpeak-index.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    out, n_new = {}, 0
    for o in published_objects(listing):
        k = o["Key"]
        if not k.lower().endswith(".mzpeak"):
            continue
        if k in old and old[k].get("etag") == F.etag(o) and old[k].get("size") == o["Size"]:
            out[k] = old[k]; continue
        url = C.public_url(os.path.join(C.DATA, *k.split("/")))
        try:
            rf = RangeFile(url, o["Size"])
            with zipfile.ZipFile(io.BufferedReader(rf, buffer_size=1 << 16)) as z:
                idx = json.loads(z.read("mzpeak_index.json"))
        except Exception as e:                                   # noqa: BLE001
            print(f"  WARN {k}: {e}", file=sys.stderr); continue
        out[k] = {"etag": F.etag(o), "size": o["Size"], "read": TODAY, "facts": F.index_facts(idx)}
        n_new += 1
        print(f"  {k}: {rf.requests} range requests", file=sys.stderr)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(out.items())), f, indent=1, ensure_ascii=False); f.write("\n")
    print(f"index: {len(out)} published .mzpeak ({n_new} read now) -> {path}")


PART_SIZES = [8 << 20, 16 << 20, 32 << 20, 64 << 20]


def local_sha256(path, o):
    """SHA-256 of a local file if its bytes are the object's (ETag = MD5, or multipart MD5 at a candidate part size)."""
    tag = F.etag(o)
    parts = int(tag.split("-")[1]) if "-" in tag else 0
    cands = [ps for ps in PART_SIZES if parts and -(-o["Size"] // ps) == parts]
    if parts and not cands:
        return None
    sha, whole = hashlib.sha256(), hashlib.md5()
    pmd5 = {ps: [] for ps in cands}
    cur = {ps: hashlib.md5() for ps in cands}
    done = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            sha.update(b)
            if parts:
                for ps in cands:
                    cur[ps].update(b)
                    if (done + len(b)) % ps == 0:
                        pmd5[ps].append(cur[ps].digest()); cur[ps] = hashlib.md5()
            else:
                whole.update(b)
            done += len(b)
    if not parts:
        return sha.hexdigest() if whole.hexdigest() == tag else None
    for ps in cands:
        if done % ps:
            pmd5[ps].append(cur[ps].digest())
        if hashlib.md5(b"".join(pmd5[ps])).hexdigest() + f"-{len(pmd5[ps])}" == tag:
            return sha.hexdigest()
    return None


CHECKSUM_COLS = ["key", "size", "etag", "sha256", "how", "date"]


def cmd_checksums(listing):
    path = os.path.join(F.FAIR, "checksums.tsv")
    old = {r["key"]: r for r in F.read_tsv(path)}
    rows, made, mismatch = [], 0, []
    for o in published_objects(listing):
        k, r = o["Key"], old.get(o["Key"])
        if r and r.get("etag") == F.etag(o) and str(r.get("size")) == str(o["Size"]):
            rows.append(r); continue
        p = C.local_path(k)
        if not os.path.isfile(p) or os.path.getsize(p) != o["Size"]:
            continue
        h = local_sha256(p, o)
        if h:
            rows.append(dict(key=k, size=o["Size"], etag=F.etag(o), sha256=h, how="local copy matching the object's ETag",
                             date=TODAY)); made += 1
        else:
            mismatch.append(k)
    F.write_tsv(path, sorted(rows, key=lambda r: r["key"]), CHECKSUM_COLS,
                "SHA-256 of published objects, valid only for the ETag and size given (scripts/fair-refresh.py checksums).\n"
                "how: 'local copy matching the object's ETag' = a same-size local file whose MD5/multipart MD5 equals the\n"
                "ETag was hashed; 'streamed from ...' = the published bytes were downloaded and hashed.")
    print(f"checksums: {len(rows)} rows ({made} new) -> {path}; {len(mismatch)} same-size local copies differ from the bucket")
    for k in mismatch:
        print(f"  differs: {k}", file=sys.stderr)


def cmd_stream(listing, keys):
    path = os.path.join(F.FAIR, "checksums.tsv")
    objs = {o["Key"]: o for o in published_objects(listing)}
    rows = {r["key"]: r for r in F.read_tsv(path)}
    for k in keys:
        o = objs.get(k) or sys.exit(f"{k}: not a published object in {listing}")
        sha, md5, n = hashlib.sha256(), hashlib.md5(), 0
        req = urllib.request.Request(C.public_url(C.local_path(k)), headers={"User-Agent": UA["User-Agent"]})
        with urllib.request.urlopen(req, timeout=120) as r:
            for b in iter(lambda: r.read(8 << 20), b""):
                sha.update(b); md5.update(b); n += len(b)
        tag = F.etag(o)
        if n != o["Size"] or ("-" not in tag and md5.hexdigest() != tag):
            print(f"  {k}: {n} bytes / MD5 {md5.hexdigest()} do not match the listing — not recorded", file=sys.stderr); continue
        rows[k] = dict(key=k, size=o["Size"], etag=tag, sha256=sha.hexdigest(), how="streamed from the public bucket", date=TODAY)
        print(f"  {k}: {sha.hexdigest()}", file=sys.stderr)
    F.write_tsv(path, sorted(rows.values(), key=lambda r: r["key"]), CHECKSUM_COLS,
                "SHA-256 of published objects, valid only for the ETag and size given (scripts/fair-refresh.py checksums).\n"
                "how: 'local copy matching the object's ETag' = a same-size local file whose MD5/multipart MD5 equals the\n"
                "ETag was hashed; 'streamed from ...' = the published bytes were downloaded and hashed.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["sources"]:
        cmd_sources()
    elif a[:1] == ["index"] and len(a) == 2:
        cmd_index(a[1])
    elif a[:1] == ["checksums"] and len(a) == 2:
        cmd_checksums(a[1])
    elif a[:1] == ["stream"] and len(a) >= 3:
        cmd_stream(a[1], a[2:])
    else:
        sys.exit(__doc__)
