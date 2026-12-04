#!/usr/bin/env python3
"""FAIR landing pages for the published corpus: one page per data set, plus the release's catalogue files.

For every data set on the catalogue pages, make-s3-index.py calls write_site(), which writes into the site dir
(the bucket root of the release):

    datasets/<id>.html           landing page: HTML, embedded schema.org/Bioschemas Dataset JSON-LD, Signposting <link>s
    datasets/<id>.jsonld         the same JSON-LD as a file (target of rel="describedby")
    datasets/<id>.linkset.json   RFC 9264 linkset for the page, its JSON-LD and every file (rel="collection" etc.)
    catalog.jsonld               DCAT catalogue of the release (every data set and its distributions)
    sitemap.xml, robots.txt      for crawlers (robots.txt only works at the host root: see the handoff)
    fair-gaps.tsv                local report, never uploaded: licences and checksums the pages had to leave out
    cdn-link-headers.tsv         local, never uploaded: the HTTP Link header each data set's folder should get at the CDN

Nothing here touches the network. Every fact comes from the descriptors, the bucket listing and three committed
caches under fair/, which scripts/fair-refresh.py fills (it is the only part that reads the source repositories
and the published objects):

    fair/sources.tsv        one row per source record: title, licence (only as the source states it), creators,
                            publication DOIs, organism/disease terms
    fair/checksums.tsv      SHA-256 per object, valid only while the object's ETag and size are those recorded
    fair/mzpeak-index.json  facts from the mzpeak_index.json inside each PUBLISHED .mzpeak (converter, version,
                            options, input files and their SHA-1, member SHA-512), keyed by the object's ETag
    fair/pids.tsv           optional: a registered PID per data set (DOI, w3id, Handle) that resolves to its page;
                            it then becomes @id, identifier and cite-as. Never filled in by a script.

A value that cannot be verified is left out, never guessed: no licence the source does not state, no checksum of
bytes other than the published ones, no PID (the page URL is the identifier until a real one exists).
"""
import csv, html, json, os, re
from urllib.parse import quote

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAIR = os.path.join(REPO, "fair")
SITE = os.environ.get("FAIR_SITE", "https://data.mzpeak.org")      # canonical host of every identifier and link
GITHUB = "https://github.com/kohlbacherlab/mzpeak-example-data"
MZPEAK = "https://www.mzpeak.org/"
VIEWER = "https://www.mzpeak.org/view/"
PUBLISHER = {"@type": "Organization", "name": "mzPeak project", "url": MZPEAK}   # owner to confirm (handoff)
BIOSCHEMAS_DATASET = "https://bioschemas.org/profiles/Dataset/1.0-RELEASE"
WHITEPAPER = {"doi": "10.1021/acs.jproteome.5c00435", "journal": "Journal of Proteome Research", "date": "2025-10-02",
              "title": "mzPeak: Designing a Scalable, Interoperable, and Future-Ready Mass Spectrometry Data Format"}
OBO = "http://purl.obolibrary.org/obo/"

# Licence URL -> display name. A licence string a source reports is mapped to a URL here (fair-refresh.py); a string
# not in LICENCE_URLS is left out of the pages and listed as a TODO, so nothing is asserted by a guess.
EBI_TERMS = "https://www.ebi.ac.uk/about/terms-of-use/"
LICENCE_NAMES = {
    EBI_TERMS: "EMBL-EBI Terms of Use",
    "https://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
    "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
    "https://spdx.org/licenses/Apache-2.0.html": "Apache License 2.0",
    "https://spdx.org/licenses/GPL-2.0-or-later.html": "GNU GPL v2.0 or later",
}
LICENCE_URLS = {
    "ebi terms of use": EBI_TERMS, "embl-ebi terms of use": EBI_TERMS,
    "creative commons public domain (cc0)": "https://creativecommons.org/publicdomain/zero/1.0/",
    "cc0 1.0": "https://creativecommons.org/publicdomain/zero/1.0/", "cc0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "cc-by-4.0": "https://creativecommons.org/licenses/by/4.0/", "cc by 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "apache-2.0": "https://spdx.org/licenses/Apache-2.0.html",
    "gpl-2.0-or-later": "https://spdx.org/licenses/GPL-2.0-or-later.html",
}

# Where a source URL comes from: (regex over a descriptor file URL, repository, source id format, record URL format)
SOURCE_URLS = [
    (r"ftp\.pride\.ebi\.ac\.uk/.*?/(PXD\d{6})/", "PRIDE", "{0}", "https://www.ebi.ac.uk/pride/archive/projects/{0}"),
    (r"/metabolights/studies/public/(MTBLS\d+)/", "MetaboLights", "{0}", "https://www.ebi.ac.uk/metabolights/{0}"),
    (r"massive\.ucsd\.edu/.*?f\.(MSV\d{9})/", "MassIVE", "{0}", "https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id={0}"),
    (r"zenodo\.org/(?:api/)?records/(\d+)", "Zenodo", "zenodo:{0}", "https://zenodo.org/records/{0}"),
    (r"download\.iprox\.org/(IPX\d{10})/", "iProX", "iprox:{0}", "https://www.iprox.cn/page/project.html?id={0}"),
    (r"ftp\.jpostdb\.org/(JPST\d{6})/", "jPOST", "jpost:{0}", "https://repository.jpostdb.org/entry/{0}"),
    (r"raw\.githubusercontent\.com/([^/]+/[^/]+)/", "GitHub", "github:{0}", "https://github.com/{0}"),
]
# A folder named by its accession (sdrf-examples/PXD009465, general-ms/PXD022801) names its source study even when
# the descriptor's URLs point elsewhere (the SDRF at GitHub, the files at iProX/jPOST).
SOURCE_IDS = [
    (r"^(PXD\d{6})", "ProteomeXchange", "{0}", "https://proteomecentral.proteomexchange.org/cgi/GetDataset?ID={0}"),
    (r"^(MTBLS\d+)", "MetaboLights", "{0}", "https://www.ebi.ac.uk/metabolights/{0}"),
    (r"^(MSV\d{9})", "MassIVE", "{0}", "https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id={0}"),
]
SDRF_REPOS = ("github:bigbio/",)           # SDRF annotation sources: a separate component with its own terms

_VENDOR_DIR = re.compile(r"^(.*?[^/]+\.(?:d|raw))/", re.I)     # a vendor raw directory unit: X.d/..., X.raw/...
MEDIA = [  # (suffix, media type, label) — first match wins; lower-case suffixes
    (".mzpeak", "application/zip", "mzPeak (ZIP container)"),
    (".imzml", "application/xml", "imzML"),
    (".mzml", "application/xml", "mzML"),
    (".ibd", "application/octet-stream", "imzML binary data (.ibd)"),
    (".sdrf.tsv", "text/tab-separated-values", "SDRF sample table"),
    (".tsv", "text/tab-separated-values", "tab-separated table"),
    (".wiff.scan", "application/octet-stream", "SCIEX WIFF scan data"),
    (".wiff2", "application/octet-stream", "SCIEX WIFF2"),
    (".wiff", "application/octet-stream", "SCIEX WIFF"),
    (".lcd", "application/octet-stream", "Shimadzu LCD"),
    (".raw.zip", "application/zip", "vendor raw directory (ZIP)"),
    (".d.zip", "application/zip", "vendor .d directory (ZIP)"),
    (".zip", "application/zip", "ZIP archive"),
    (".raw", "application/octet-stream", "Thermo RAW"),
    (".tif", "image/tiff", "TIFF image"), (".tiff", "image/tiff", "TIFF image"),
    (".png", "image/png", "PNG image"), (".jpg", "image/jpeg", "JPEG image"), (".jpeg", "image/jpeg", "JPEG image"),
    (".svs", "application/octet-stream", "Aperio SVS slide image"),
    (".xml", "application/xml", "XML"), (".json", "application/json", "JSON"), (".csv", "text/csv", "CSV table"),
    (".txt", "text/plain", "text"), (".ini", "text/plain", "text"),
]


# ── caches ──────────────────────────────────────────────────────────────────────────────────────────────────────
def read_tsv(path):
    """Rows of a TSV with a header line; lines starting with '#' are comments. Missing file -> []."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t", quoting=csv.QUOTE_NONE))


def write_tsv(path, rows, cols, comment=""):
    with open(path, "w", encoding="utf-8", newline="") as f:
        for line in comment.strip().splitlines():
            f.write("# " + line + "\n")
        w = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore", lineterminator="\n", quoting=csv.QUOTE_NONE,
                           quotechar=None)     # plain TSV: values never hold a tab or newline (replaced below)
        w.writeheader()
        for r in rows:
            w.writerow({c: str(r.get(c, "") or "").replace("\t", " ").replace("\n", " ") for c in cols})


def load_caches(fair_dir=None):
    d = fair_dir or FAIR
    sources = {r["source"]: r for r in read_tsv(os.path.join(d, "sources.tsv"))}
    checksums = {r["key"]: r for r in read_tsv(os.path.join(d, "checksums.tsv"))}
    p = os.path.join(d, "mzpeak-index.json")
    index = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    return sources, checksums, index


PID_PREFIXES = ("https://doi.org/", "https://w3id.org/", "https://hdl.handle.net/", "https://n2t.net/ark:")


def load_pids(fair_dir=None):
    """fair/pids.tsv (dataset, pid): only registered PIDs that resolve to the data set's own landing page."""
    out = {}
    for r in read_tsv(os.path.join(fair_dir or FAIR, "pids.tsv")):
        if not r.get("pid", "").startswith(PID_PREFIXES):
            raise ValueError(f"pids.tsv: {r.get('dataset')}: {r.get('pid')!r} is not a resolvable PID URL")
        out[r["dataset"]] = r["pid"]
    return out


def etag(o):
    return (o.get("ETag") or "").strip('"')


def checksum_for(obj, checksums):
    """The recorded SHA-256 of a listed object, only while the bucket still holds the bytes it was computed from."""
    r = checksums.get(obj["Key"])
    if r and r.get("sha256") and r.get("etag") == etag(obj) and str(r.get("size")) == str(obj["Size"]):
        return r
    return None


def index_for(obj, index):
    r = index.get(obj["Key"])
    return r["facts"] if r and r.get("etag") == etag(obj) and r.get("size") == obj["Size"] else None


def index_facts(idx):
    """The facts a landing page shows, from one mzpeak_index.json (as read from the published object)."""
    m = idx.get("metadata") or {}

    def terms(params):
        return [dict({"accession": p["accession"], "name": p.get("name")}, **({"value": True} if p.get("value") is not None else {}))
                for p in params or [] if isinstance(p, dict) and p.get("accession")]
    software = []
    for s in m.get("software_list") or []:
        p = (s.get("parameters") or [{}])[0]
        software.append({"id": s.get("id"), "name": p.get("value") or p.get("name") or s.get("id"),
                         "accession": p.get("accession"), "version": s.get("version")})
    options = None
    for dp in m.get("data_processing_method_list") or []:
        for meth in dp.get("methods") or []:
            for p in meth.get("parameters") or []:
                if p.get("name") == "conversion options" and p.get("value"):
                    if options is None or meth.get("software_id") == "mzpeak-convert":
                        options = p["value"]
    sources = []
    for sf in (m.get("file_description") or {}).get("source_files") or []:
        ps = sf.get("parameters") or []
        sha1 = next((p.get("value") for p in ps if p.get("accession") == "MS:1000569"), None)
        fmt = next((p.get("name") for p in ps if p.get("accession") and p.get("accession") != "MS:1000569"
                    and "format" in (p.get("name") or "") and "nativeID" not in (p.get("name") or "")), None)
        sources.append({"name": sf.get("name"), "sha1": sha1, "format": fmt})
    instrument = []
    for ic in m.get("instrument_configuration_list") or []:
        instrument += terms(ic.get("parameters"))
        for c in ic.get("components") or []:
            instrument += [dict(t, component=c.get("component_type")) for t in terms(c.get("parameters"))]
    seen, inst = set(), []
    for t in instrument:
        if t["accession"] not in seen:
            seen.add(t["accession"]); inst.append(t)
    img = m.get("imaging") or {}
    peaks = ((m.get("fidelity") or {}).get("spectra_peaks") or {})
    return {
        "format_version": m.get("version"),
        "software": software,
        "options": options,
        "run_id": (m.get("run") or {}).get("id"),
        "run_start": (m.get("run") or {}).get("start_time"),
        "contents": terms((m.get("file_description") or {}).get("contents")),
        "source_files": sources[:60],
        "source_files_total": len(sources),
        "instrument": inst,
        "study": m.get("study") or None,
        "sample_metadata": {k: (m.get("sample_metadata") or {}).get(k) for k in ("member", "sha256", "size_bytes")}
                           if m.get("sample_metadata") else None,
        "imaging": {k: img.get(k) for k in ("pixel_count", "pixel_size_um", "storage_mode")} if img else None,
        "stored_points": peaks.get("stored_points"),
        "entities": sorted({f.get("entity_type") for f in idx.get("files") or [] if f.get("entity_type")}),
        "columns": sorted({c.get("accession") for f in idx.get("files") or [] for c in f.get("column_mapping") or []
                           if c.get("accession")}),
        "members": [{"name": f.get("name"), "sha512": f.get("checksum")} for f in idx.get("files") or []
                    if f.get("checksum")],
    }


# ── per data set ────────────────────────────────────────────────────────────────────────────────────────────────
def plain(s):
    """Descriptor/catalogue HTML -> plain text for JSON-LD."""
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).replace("`", "").strip()


def media(rel):
    low = rel.lower()
    m = _VENDOR_DIR.match(rel)
    mt, label = next(((t, lb) for suf, t, lb in MEDIA if low.endswith(suf)), ("application/octet-stream", "file"))
    if m:       # a member of a vendor directory: its own type where the extension says (XML, text), else binary
        return (mt if mt.startswith("text/") or mt.endswith(("/xml", "/json")) else "application/octet-stream",
                "vendor raw directory member (%s)" % os.path.basename(m.group(1)))
    return mt, label


def kind(rel):
    """Coarse role of a file: mzpeak | mzml | imzml | sdrf | raw | image | other."""
    low = rel.lower()
    if low.endswith(".mzpeak"):
        return "mzpeak"
    if low.endswith(".mzml"):
        return "mzml"
    if low.endswith((".imzml", ".ibd")):
        return "imzml"
    if low.endswith(".sdrf.tsv"):
        return "sdrf"
    if low.endswith((".tif", ".tiff", ".png", ".jpg", ".jpeg", ".svs")):
        return "image"
    if _VENDOR_DIR.match(rel) or low.endswith((".raw", ".wiff", ".wiff.scan", ".wiff2", ".lcd", ".raw.zip", ".d.zip")):
        return "raw"
    return "other"


KIND_WORDS = {"raw": "vendor raw", "mzml": "mzML", "imzml": "imzML", "mzpeak": "mzPeak"}   # forms of the run itself
# parameters that describe one instrument, not a technique (serial number, customization, generic "instrument model")
NOT_TECHNIQUE = {"MS:1000529", "MS:1000032", "MS:1000031"}


def source_refs(descriptor):
    """[(source id, repository, record URL)] the data set's files come from, primary first, without duplicates."""
    out = []
    for rx, repo, sid, url in SOURCE_IDS:
        m = re.match(rx, str(descriptor.get("id") or ""))
        if m:
            out.append((sid.format(m.group(1)), repo, url.format(m.group(1))))
    for f in descriptor.get("files") or []:
        for rx, repo, sid, url in SOURCE_URLS:
            m = re.search(rx, str(f.get("url") or ""))
            if m:
                out.append((sid.format(m.group(1)), repo, url.format(m.group(1))))
                break
    seen, refs = set(), []
    for r in out:
        if r[0] not in seen:
            seen.add(r[0]); refs.append(r)
    return refs


def file_source(rel, descriptor, refs):
    """The source id a listed file comes from (None for the mzPeak, which is derived)."""
    if rel.lower().endswith(".mzpeak"):
        return None
    for f in descriptor.get("files") or []:
        if f.get("path") == rel:
            for rx, repo, sid, url in SOURCE_URLS:
                m = re.search(rx, str(f.get("url") or ""))
                if m:
                    return sid.format(m.group(1))
    data = [r[0] for r in refs if not r[0].startswith(SDRF_REPOS)]
    if rel.lower().endswith(".sdrf.tsv"):
        sdrf = [r[0] for r in refs if r[0].startswith(SDRF_REPOS)]
        if sdrf:
            return sdrf[0]
    return data[0] if data else (refs[0][0] if refs else None)


def licences_of(source_id, sources):
    """[licence URL] a source record states, [] when it states none we can name."""
    r = sources.get(source_id or "")
    return [r["licence_url"]] if r and r.get("licence_url") else []


def build_model(ds, release, sources, checksums, index, pids=None):
    """Resolve everything one landing page states. `ds`: id, group, category (slug, title), title_html,
    desc_html, descriptor, files [(rel, listing object)]."""
    root = f"{SITE}/{release}"
    did, d = ds["id"], ds["descriptor"] or {}
    page = f"{root}/datasets/{quote(did)}.html"
    refs = source_refs(d)
    data_refs = [r for r in refs if not r[0].startswith(SDRF_REPOS)] or refs
    gaps = []
    files = []
    for rel, o in sorted(ds["files"], key=lambda f: (kind(f[0]) != "mzpeak", f[0].lower())):
        mt, label = media(rel)
        src = file_source(rel, d, refs)
        cs = checksum_for(o, checksums)
        if not cs:
            gaps.append(("checksum", did, o["Key"], "no SHA-256 recorded for this ETag"))
        files.append(dict(rel=rel, key=o["Key"], url=f"{root}/{quote(o['Key'])}", size=o["Size"], media=mt,
                          label=label, kind=kind(rel), source=src, sha256=cs["sha256"] if cs else None,
                          sha_how=cs.get("how") if cs else None, sha_date=cs.get("date") if cs else None,
                          modified=str(o.get("LastModified", ""))[:10],
                          origin=next((f.get("url") for f in d.get("files") or [] if f.get("path") == rel), None),
                          bundle=(_VENDOR_DIR.match(rel).group(1) if _VENDOR_DIR.match(rel) else None)))
    inputs = [f for f in files if f["kind"] != "mzpeak"]
    for f in files:                                 # licence per file: its source's; the mzPeak inherits its inputs'
        if f["kind"] == "mzpeak":
            srcs = sorted({x["source"] for x in inputs if x["source"]}) or [r[0] for r in data_refs]
            lic = [licences_of(s, sources) for s in srcs]
            f["licences"] = [] if any(not l for l in lic) or not lic else sorted({u for l in lic for u in l})
            f["based_on"] = [x["url"] for x in inputs if not x["bundle"]][:12]
        else:
            f["licences"] = licences_of(f["source"], sources)
            f["based_on"] = [f["origin"]] if f["origin"] else []
        if not f["licences"]:
            why = (f"source {f['source']} states no licence we can name" if f["source"] else
                   "derived from inputs whose source states no licence we can name")
            gaps.append(("licence", did, f["key"], why))
    complete = all(f["licences"] for f in files)
    licences = sorted({u for f in files for u in f["licences"]}) if complete else []
    mzp = next((f for f in files if f["kind"] == "mzpeak"), None)
    mzp_obj = next((o for rel, o in ds["files"] if mzp and o["Key"] == mzp["key"]), None)
    facts = index_for(mzp_obj, index) if mzp_obj else None
    if mzp and not facts:
        gaps.append(("index", did, mzp["key"], "mzpeak_index.json of the published object not cached for this ETag"))
    run = os.path.basename(mzp["rel"])[:-len(".mzpeak")] if mzp else ((facts or {}).get("run_id") or did)
    records = []
    for sid, repo, url in refs:
        r = dict(sources.get(sid) or {}, source=sid)
        r["repository"], r["record_url"] = r.get("repository") or repo, r.get("record_url") or url
        records.append(r)
    primary = next((r for r in records if not r["source"].startswith(SDRF_REPOS)), records[0] if records else None)
    kinds = [KIND_WORDS[k] for k in ("raw", "mzml", "imzml", "mzpeak") if any(f["kind"] == k for f in files)]
    n_img = sum(f["kind"] == "image" for f in files)
    extras = (["the study’s SDRF sample table"] if any(f["kind"] == "sdrf" for f in files) else []) \
        + (["an optical image" if n_img == 1 else f"{n_img} optical images"] if n_img else [])
    modified = max((f["modified"] for f in files if f["modified"]), default="")
    return dict(id=did, release=release, root=root, page=page, cite=(pids or {}).get(did) or page, jsonld=f"{root}/datasets/{quote(did)}.jsonld",
                linkset=f"{root}/datasets/{quote(did)}.linkset.json", catalogue=f"{root}/index.html",
                category_url=f"{root}/{ds['category'][0]}.html", category=ds["category"][1], group=ds["group"],
                title=plain(ds["title_html"]) or did, title_html=ds["title_html"] or html.escape(did),
                desc=plain(ds["desc_html"]), desc_html=ds["desc_html"] or "", run=run, files=files, kinds=kinds, extras=extras,
                licences=licences, records=records, primary=primary, facts=facts, modified=modified, gaps=gaps,
                accession_like=bool(re.match(r"^(PXD|MTBLS|MSV)\d", did)),
                descriptor_url=f"{GITHUB}/blob/main/data/{quote(ds['group'])}/{quote(did)}.yaml")


def _join(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def holds(m):
    """'mzML and mzPeak, with the study's SDRF sample table' (what the example holds of its run)."""
    return _join(m["kinds"] or ["files"]) + (", with " + _join(m["extras"]) if m["extras"] else "")


def name_of(m):
    lead = m["id"] if m["accession_like"] else m["title"]
    sdrf = ", with the study SDRF" if any("SDRF" in x for x in m["extras"]) else ""
    return f"{lead}, run {m['run']}: {_join(m['kinds'] or ['files'])}{sdrf} (mzPeak example data {m['release']})"


def description_of(m):
    p = m["primary"]
    src = f"{p['repository']} {p['source'].split(':', 1)[-1]}" if p else "its source"
    text = f"One acquisition ({m['run']}) from {src}, published as an mzPeak example: the run as {holds(m)}. "
    if m["desc"]:
        text += m["desc"].rstrip(".") + ". "
    text += "The source data set’s other files and its full metadata remain at the source."
    return text


def _term(t):
    return {"@type": "DefinedTerm", "name": t.get("name"), "termCode": t["accession"],
            "url": OBO + t["accession"].replace(":", "_")}


def _person_list(names):
    return [{"@type": "Person", "name": n} for n in names]


def creators_of(m):
    p = m["primary"]
    names = [n.strip() for n in (p or {}).get("creators", "").split(";") if n.strip()]
    if names:
        return _person_list(names), f"as listed in {p['repository']} {p['source'].split(':', 1)[-1]}"
    if p and p["source"].startswith("github:"):
        repo = p["source"].split(":", 1)[1]
        return [{"@type": "Organization", "name": f"Contributors to {repo}", "url": p["record_url"]}], \
            f"the contributors to the GitHub repository {repo}"
    return [], ""


def about_of(m):
    out, seen = [], set()
    for r in m["records"]:
        for item in (r.get("about") or "").split(";"):
            if "=" not in item:
                continue
            curie, name = item.strip().split("=", 1)
            if curie not in seen:
                seen.add(curie); out.append(_term({"accession": curie, "name": name}))
    return out


def variables_of(facts):
    ents = set((facts or {}).get("entities") or [])
    cols = set((facts or {}).get("columns") or [])
    v = []
    if "spectrum" in ents:
        v += [("m/z", "MS:1000514", "m/z array of each spectrum"), ("intensity", "MS:1000515", "intensity array of each spectrum")]
    if "chromatogram" in ents:
        v += [("time", "MS:1000595", "time array of each chromatogram"),
              ("intensity", "MS:1000515", "intensity array of each chromatogram")]
    if "MS:1000016" in cols:
        v.append(("scan start time", "MS:1000016", "retention time of each spectrum"))
    out, seen = [], set()
    for name, acc, desc in v:
        if (name, acc) not in seen:
            seen.add((name, acc))
            out.append({"@type": "PropertyValue", "name": name, "propertyID": OBO + acc.replace(":", "_"), "description": desc})
    return out


def jsonld(m):
    creators, _ = creators_of(m)
    dist = []
    for f in m["files"]:
        e = {"@type": "DataDownload", "@id": f["url"], "name": f["rel"], "contentUrl": f["url"],
             "encodingFormat": f["media"], "contentSize": str(f["size"]), "description": f["label"]}
        if f["sha256"]:
            e["sha256"] = f["sha256"]
        if f["licences"]:
            e["license"] = f["licences"] if len(f["licences"]) > 1 else f["licences"][0]
        if f["modified"]:
            e["dateModified"] = f["modified"]
        if f["based_on"]:
            e["isBasedOn"] = f["based_on"] if len(f["based_on"]) > 1 else f["based_on"][0]
        dist.append(e)
    based = []
    for r in m["records"]:
        x = {"@type": "CreativeWork" if r["repository"] == "GitHub" else "Dataset", "@id": r["record_url"],
             "url": r["record_url"], "identifier": r["source"].split(":", 1)[-1]}
        if r.get("title"):
            x["name"] = r["title"]
        if r.get("licence_url"):
            x["license"] = r["licence_url"]
        if r.get("doi"):
            x["sameAs"] = "https://doi.org/" + r["doi"]          # the source record's own DOI (e.g. Zenodo)
        x["includedInDataCatalog"] = {"@type": "DataCatalog", "name": r["repository"]}
        based.append(x)
    cites = []
    for r in m["records"]:
        for doi in (r.get("citations") or "").split():
            cites.append({"@type": "ScholarlyArticle", "@id": "https://doi.org/" + doi, "identifier": "https://doi.org/" + doi})
    cites.append({"@type": "ScholarlyArticle", "@id": "https://doi.org/" + WHITEPAPER["doi"],
                  "identifier": "https://doi.org/" + WHITEPAPER["doi"], "name": WHITEPAPER["title"],
                  "datePublished": WHITEPAPER["date"], "isPartOf": {"@type": "Periodical", "name": WHITEPAPER["journal"]}})
    seen, citation = set(), []
    for c in cites:
        if c["@id"] not in seen:
            seen.add(c["@id"]); citation.append(c)
    doc = {
        "@context": "https://schema.org/",
        "@type": "Dataset",
        "@id": m["cite"],
        "http://purl.org/dc/terms/conformsTo": {"@id": BIOSCHEMAS_DATASET, "@type": "CreativeWork"},
        "identifier": m["cite"],
        "url": m["page"],
        "name": name_of(m),
        "alternateName": [f"mzPeak example {m['release']}/{m['id']}", m["title"]],
        "description": description_of(m),
        "version": m["release"],
        "inLanguage": "en",
        "keywords": ["mass spectrometry", "mzPeak", "example data", m["category"]]
                    + [k for k in m["kinds"] if k != "mzPeak"] + (["SDRF"] if any("SDRF" in x for x in m["extras"]) else []),
        "publisher": PUBLISHER,
        "isAccessibleForFree": True,
        "conditionsOfAccess": "Open access: the files can be downloaded over HTTPS without registration or login.",
        "includedInDataCatalog": {"@type": "DataCatalog", "@id": m["catalogue"], "url": m["catalogue"],
                                  "name": f"mzPeak example data ({m['release']})"},
        "distribution": dist,
    }
    if m["modified"]:
        doc["datePublished"] = m["modified"]
    if creators:
        doc["creator"] = creators
    if any(r["source"].startswith(SDRF_REPOS) for r in m["records"]):
        doc["contributor"] = [{"@type": "Organization", "name": f"SDRF annotation contributors ({r['source'].split(':', 1)[1]})",
                               "url": r["record_url"]} for r in m["records"] if r["source"].startswith(SDRF_REPOS)]
    if m["licences"]:
        doc["license"] = m["licences"] if len(m["licences"]) > 1 else m["licences"][0]
    if based:
        doc["isBasedOn"] = based
    doc["citation"] = citation
    about = about_of(m)
    if about:
        doc["about"] = about
    tech = [_term(t) for t in (m["facts"] or {}).get("instrument") or []       # ion source, analyser, detector types
            if t.get("component") and not t.get("value") and t["accession"] not in NOT_TECHNIQUE]
    if tech:
        doc["measurementTechnique"] = tech
    var = variables_of(m["facts"])
    if var:
        doc["variableMeasured"] = var
    return doc


def linkset(m):
    page = {"anchor": m["page"], "cite-as": [{"href": m["cite"]}],
            "describedby": [{"href": m["jsonld"], "type": "application/ld+json"}],
            "type": [{"href": "https://schema.org/AboutPage"}, {"href": "https://schema.org/Dataset"}],
            "item": [{"href": f["url"], "type": f["media"]} for f in m["files"]]}
    if m["licences"]:
        page["license"] = [{"href": u} for u in m["licences"]]
    ctx = [page]
    for f in m["files"]:
        c = {"anchor": f["url"], "collection": [{"href": m["page"], "type": "text/html"}]}
        if f["licences"]:
            c["license"] = [{"href": u} for u in f["licences"]]
        ctx.append(c)
    ctx.append({"anchor": m["jsonld"], "describes": [{"href": m["page"], "type": "text/html"}]})
    return {"linkset": ctx}


# ── HTML ────────────────────────────────────────────────────────────────────────────────────────────────────────
CSS = """
:root{--bg:#f7f8fa;--card:#fff;--ink:#16202b;--mut:#4b5867;--faint:#6b7684;--line:#e3e7ec;--accent:#1558d6;
--code-bg:#f2f4f7;--hdr:#0f1720;--hdr-ink:#c2cbd6;--warn:#8a5a00}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0f141a;--card:#161d25;--ink:#e6ebf0;
--mut:#b3bdc8;--faint:#8b97a3;--line:#26313c;--accent:#7aa7ff;--code-bg:#1d2630;--hdr:#0a0f14;--hdr-ink:#c2cbd6;--warn:#e0b060}}
:root[data-theme="dark"]{--bg:#0f141a;--card:#161d25;--ink:#e6ebf0;--mut:#b3bdc8;--faint:#8b97a3;--line:#26313c;
--accent:#7aa7ff;--code-bg:#1d2630;--hdr:#0a0f14;--hdr-ink:#c2cbd6;--warn:#e0b060}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:980px;margin:0 auto;padding:0 16px}
header.nav{background:var(--hdr);color:var(--hdr-ink)}
header.nav .wrap{display:flex;gap:16px;align-items:center;justify-content:space-between;padding-top:12px;padding-bottom:12px;flex-wrap:wrap}
header.nav a{color:var(--hdr-ink)}.brand b{color:#fff}
.crumb{font-size:13px;color:var(--faint);margin:20px 0 6px}
h1{font-size:26px;line-height:1.25;margin:4px 0 6px}
h2{font-size:18px;margin:32px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
.sub{color:var(--mut);margin:0 0 14px}
.lead{font-size:16px;max-width:72ch}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:6px 18px;margin:0}
dl.facts dt{color:var(--mut)}dl.facts dd{margin:0;overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;vertical-align:top;padding:9px 12px;border-bottom:1px solid var(--line)}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);font-weight:600}
td.num{white-space:nowrap;font-variant-numeric:tabular-nums}
code,.hash{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.hash{overflow-wrap:anywhere;color:var(--mut)}
code{background:var(--code-bg);padding:1px 5px;border-radius:4px;overflow-wrap:anywhere}
.btn{display:inline-block;margin-top:12px;padding:6px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card)}
ol.steps li{margin-bottom:8px}
.note{color:var(--mut);font-size:14px}.missing{color:var(--warn);font-size:13.5px}
.tablewrap{overflow-x:auto}
details{margin:6px 0}summary{cursor:pointer;color:var(--mut)}
main p,main li,dd,td{overflow-wrap:anywhere}
footer{margin-top:48px;background:var(--hdr);color:var(--faint);font-size:13px;padding:24px 0}
footer a{color:var(--hdr-ink)}
@media (max-width:640px){dl.facts{grid-template-columns:1fr}dl.facts dt{margin-top:6px}
.files thead{display:none}.files tr{display:block;border-bottom:1px solid var(--line);padding:8px 0}
.files td{display:block;border:0;padding:3px 12px}
.files td[data-label]::before{content:attr(data-label) ": ";color:var(--faint);font-size:12px}}
"""


def human(n):
    for unit, div in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= div:
            return f"{n / div:.1f} {unit}"
    return f"{n} bytes"


def _lic_html(urls, e):
    return "; ".join(f'<a href="{e(u)}">{e(LICENCE_NAMES.get(u, u))}</a>' for u in urls)


def page_html(m, doc):
    e = html.escape
    creators, credit = creators_of(m)
    links = [f'<link rel="canonical" href="{e(m["page"])}">', f'<link rel="cite-as" href="{e(m["cite"])}">',
             f'<link rel="describedby" type="application/ld+json" href="{e(m["jsonld"])}">',
             f'<link rel="linkset" type="application/linkset+json" href="{e(m["linkset"])}">',
             '<link rel="type" href="https://schema.org/AboutPage">', '<link rel="type" href="https://schema.org/Dataset">']
    items = m["files"] if len(m["files"]) <= 25 else [f for f in m["files"] if not f["bundle"]]
    links += [f'<link rel="item" type="{e(f["media"])}" href="{e(f["url"])}">' for f in items]
    links += [f'<link rel="license" href="{e(u)}">' for u in m["licences"]]

    def row(f):
        sha = (f'<span class="hash">{f["sha256"]}</span>' if f["sha256"]
               else '<span class="missing">not recorded yet</span>')
        lic = _lic_html(f["licences"], e) or '<span class="missing">not stated by the source</span>'
        return (f'<tr><td><a href="{e(f["url"])}" download>{e(f["rel"])}</a></td>'
                f'<td data-label="Format">{e(f["label"])}<br><code>{e(f["media"])}</code></td>'
                f'<td class="num" data-label="Size">{f["size"]:,} bytes<br><span class="note">{human(f["size"])}</span></td>'
                f'<td data-label="SHA-256">{sha}</td><td data-label="Terms">{lic}</td></tr>')
    rows, bundles = [], {}
    for f in m["files"]:
        if f["bundle"]:
            bundles.setdefault(f["bundle"], []).append(f)
        else:
            rows.append(row(f))
    for b, fs in bundles.items():
        tot = sum(f["size"] for f in fs)
        rows.append(f'<tr><td colspan="5"><details><summary><b>{e(b)}/</b>: vendor raw directory, {len(fs)} files, '
                    f'{human(tot)} (download every file to rebuild the directory)</summary>'
                    f'<div class="tablewrap"><table class="files"><tbody>{"".join(row(f) for f in fs)}</tbody></table></div>'
                    '</details></td></tr>')
    mzp = next((f for f in m["files"] if f["kind"] == "mzpeak"), None)
    viewer = (f'<p><a class="btn" href="{VIEWER}?file={quote(mzp["url"], safe="")}">Open the mzPeak file in the '
              'mzPeak Viewer</a></p>') if mzp else ""

    based = []
    for r in m["records"]:
        label = f'{e(r["repository"])} <a href="{e(r["record_url"])}">{e(r["source"].split(":", 1)[-1])}</a>'
        if r.get("title"):
            label += f": {e(r['title'])}"
        if r.get("doi"):
            label += f' (<a href="https://doi.org/{e(r["doi"])}">doi:{e(r["doi"])}</a>)'
        based.append(label)
    papers = []
    for r in m["records"]:
        papers += [f'<a href="https://doi.org/{e(d)}">doi:{e(d)}</a>' for d in (r.get("citations") or "").split()]
    terms_rows = []
    for r in m["records"]:
        name = f'{e(r["repository"])} {e(r["source"].split(":", 1)[-1])}'
        if r.get("licence_url"):
            terms_rows.append(f'{name}: {_lic_html([r["licence_url"]], e)}')
        else:
            terms_rows.append(f'{name}: <span class="missing">no licence stated in the source record; see '
                              f'<a href="{e(r["record_url"])}">the record</a> before reuse</span>')
    files_dated = sorted({(f["sha_date"] or "", f["sha_how"] or "") for f in m["files"] if f["sha256"]})
    sha_note = ("Checksums are SHA-256 of the published bytes (" + "; ".join(f"{h}, {d}" for d, h in files_dated if h)
                + "). To check a download, run <code>shasum -a 256 &lt;file&gt;</code> and compare.") if files_dated else ""
    if any(not f["sha256"] for f in m["files"]):
        sha_note += (" A file marked “not recorded yet” has no checksum of its published bytes on record; "
                     "it will be added in a later update of this page.")

    fx = m["facts"] or {}
    prov = []
    acq = [s for s in fx.get("software") or [] if s.get("id") != "mzpeak-convert"]
    conv = next((s for s in fx.get("software") or [] if s.get("id") == "mzpeak-convert"), None)
    p = m["primary"]
    src_txt = f"{e(p['repository'])} {e(p['source'].split(':', 1)[-1])}" if p else "the source"
    inputs = [f for f in m["files"] if f["kind"] in ("raw", "mzml", "imzml") and not f["bundle"]]
    in_txt = ", ".join(f"<code>{e(f['rel'])}</code>" for f in inputs[:4]) + (" and more" if len(inputs) > 4 else "")
    if bundles:
        in_txt = (in_txt + ", " if in_txt else "") + ", ".join(f"<code>{e(b)}/</code>" for b in bundles)
    prov.append(f"<li>The input files ({in_txt or 'see the table above'}) are published here as obtained from {src_txt}"
                + (" (the data set’s descriptor records each original URL)" if any(f["origin"] for f in m["files"]) else "")
                + ".</li>")
    if acq:
        prov.append("<li>Software recorded in the file before conversion: "
                    + ", ".join(f"{e(str(s.get('name')))}" + (f" {e(str(s['version']))}" if s.get("version") else "")
                                for s in acq) + ".</li>")
    if conv:
        prov.append(f"<li>The mzPeak file was written by mzpeak-convert {e(str(conv.get('version') or ''))}"
                    + (f", mzPeak format {e(str(fx.get('format_version')))}" if fx.get("format_version") else "")
                    + (f", with the options <code>{e(fx['options'])}</code>" if fx.get("options") else "")
                    + f". The conversion recipe is the data set’s <a href=\"{e(m['descriptor_url'])}\">descriptor in "
                    "mzpeak-example-data</a>.</li>")
    elif mzp:
        prov.append(f"<li>The mzPeak file was converted with mzpeak-convert; the recipe is the data set’s "
                    f"<a href=\"{e(m['descriptor_url'])}\">descriptor in mzpeak-example-data</a>.</li>")
    if fx.get("sample_metadata") and fx["sample_metadata"].get("member"):
        sm = fx["sample_metadata"]
        prov.append(f"<li>The study’s SDRF is stored inside the mzPeak as <code>{e(sm['member'])}</code>"
                    + (f" (SHA-256 <span class=\"hash\">{e(sm['sha256'])}</span>)" if sm.get("sha256") else "") + ".</li>")
    srcs = [s for s in fx.get("source_files") or [] if s.get("name")]
    extra = []
    if srcs:
        more = fx.get("source_files_total", len(srcs)) - len(srcs)
        extra.append('<details><summary>Input files as recorded in the mzPeak file (SHA-1 computed by the reader)</summary>'
                     '<div class="tablewrap"><table><thead><tr><th>Name</th><th>Format</th><th>SHA-1</th></tr></thead><tbody>'
                     + "".join(f'<tr><td><code>{e(s["name"])}</code></td><td>{e(s.get("format") or "")}</td>'
                               f'<td><span class="hash">{e(s.get("sha1") or "not recorded")}</span></td></tr>' for s in srcs)
                     + "</tbody></table></div>" + (f'<p class="note">and {more} more</p>' if more > 0 else "") + "</details>")
    if fx.get("members"):
        extra.append('<details><summary>Members of the mzPeak archive (SHA-512 as recorded in its mzpeak_index.json)</summary>'
                     '<div class="tablewrap"><table><tbody>'
                     + "".join(f'<tr><td><code>{e(x["name"])}</code></td><td><span class="hash">{e(x["sha512"])}</span></td></tr>'
                               for x in fx["members"]) + "</tbody></table></div></details>")
    if mzp and not m["facts"]:
        extra.append('<p class="missing">The converter details of the published mzPeak file are not on record yet.</p>')

    lic_text = ""
    if m["licences"]:
        lic_text = ("<p>The files are redistributed under the terms of their sources, listed below. The mzPeak file is "
                    "derived from the input files, so the terms of every input apply to it. This site adds no licence "
                    "of its own.</p>")
    else:
        lic_text = ("<p>The files are redistributed under the terms of their sources. At least one source record states "
                    "no licence that this page can name, so no licence is claimed here: check the source record before "
                    "reuse. This site adds no licence of its own.</p>")
    dates = f" (files last changed on {m['modified']})" if m["modified"] else ""
    jsonld_text = json.dumps(doc, indent=1, ensure_ascii=False).replace("</", "<\\/")
    h1 = f"{e(m['id'])}: {m['title_html']}" if m["accession_like"] else m["title_html"]
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(m['id'])} · mzPeak example data {e(m['release'])}</title>
<meta name="description" content="{e(doc['description'])}">
{chr(10).join(links)}
<script type="application/ld+json">
{jsonld_text}
</script>
<style>{CSS}</style>
</head>
<body>
<header class="nav"><div class="wrap">
<a class="brand" href="{MZPEAK}"><b>mzPeak</b> examples</a>
<nav><a href="{e(m['catalogue'])}">Example catalogue</a> · <a href="{e(m['category_url'])}">{e(m['category'])}</a> · <a href="{VIEWER}">Viewer</a></nav>
</div></header>
<main class="wrap">
<p class="crumb"><a href="{MZPEAK}">mzpeak.org</a> › <a href="{e(m['catalogue'])}">examples {e(m['release'])}</a> › <a href="{e(m['category_url'])}">{e(m['category'])}</a> › {e(m['id'])}</p>
<h1>{h1}</h1>
<p class="sub">mzPeak example data, release {e(m['release'])} · run <code>{e(m['run'])}</code></p>
<p class="lead">{e(doc['description'])}</p>

<div class="card"><dl class="facts">
<dt>Cite as</dt><dd><a href="{e(m['cite'])}">{e(m['cite'])}</a></dd>
<dt>Version</dt><dd>{e(m['release'])}{dates}</dd>
<dt>Publisher</dt><dd><a href="{MZPEAK}">mzPeak project</a></dd>
<dt>Based on</dt><dd>{"<br>".join(based) or "see the descriptor"}</dd>
{f"<dt>Source papers</dt><dd>{' · '.join(papers)}</dd>" if papers else ""}
<dt>Terms of use</dt><dd>{"<br>".join(terms_rows) or '<span class="missing">not stated</span>'}</dd>
<dt>Access</dt><dd>Open. Download over HTTPS; no registration or login.</dd>
</dl></div>

<h2 id="files">Files</h2>
<div class="tablewrap"><table class="files">
<thead><tr><th>File</th><th>Format</th><th>Size</th><th>SHA-256</th><th>Terms</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table></div>
<p class="note">{sha_note}</p>
{viewer}

<h2 id="scope">What this example contains</h2>
<p>This is not the whole source data set. It holds one acquisition, run <code>{e(m['run'])}</code>, as {e(holds(m))}.
The source data set’s other runs and its full metadata are at {"; ".join(f'<a href="{e(r["record_url"])}">{e(r["repository"])} {e(r["source"].split(":", 1)[-1])}</a>' for r in m["records"] if not r["source"].startswith(SDRF_REPOS)) or "the source"}.</p>

<h2 id="provenance">How the files were made</h2>
<ol class="steps">
{chr(10).join(prov)}
</ol>
{chr(10).join(extra)}

<h2 id="reuse">Terms of use and citation</h2>
{lic_text}
<p>{"<br>".join(terms_rows)}</p>
{f"<p>Please cite the source data set and its publications when you use these data: {' · '.join(papers)}.</p>" if papers else "<p>Please cite the source data set when you use these data.</p>"}
{f"<p>Data creators ({e(credit)}): {e(', '.join(c['name'] for c in creators))}.</p>" if creators else ""}
<p>To refer to this example, use {"its identifier" if m["cite"] != m["page"] else "its address"}: <a href="{e(m['cite'])}">{e(m['cite'])}</a>. The mzPeak format is described in
“{e(WHITEPAPER['title'])}”, <i>{e(WHITEPAPER['journal'])}</i> (2025), <a href="https://doi.org/{WHITEPAPER['doi']}">doi:{WHITEPAPER['doi']}</a>.</p>

<h2 id="metadata">Machine-readable metadata</h2>
<ul>
<li>Schema.org Dataset in JSON-LD, following the <a href="{BIOSCHEMAS_DATASET}">Bioschemas Dataset 1.0 profile</a>:
embedded in this page and as a file, <a href="{e(m['jsonld'])}">{e(m['id'])}.jsonld</a>.</li>
<li>FAIR Signposting links in this page’s header, and as a linkset for the page and its files:
<a href="{e(m['linkset'])}">{e(m['id'])}.linkset.json</a>.</li>
<li>The whole release as a DCAT catalogue: <a href="{e(m['root'])}/catalog.jsonld">catalog.jsonld</a>.</li>
</ul>
</main>
<footer><div class="wrap">mzPeak example data {e(m['release'])} · <a href="{e(m['catalogue'])}">catalogue</a> ·
<a href="{GITHUB}">mzpeak-example-data on GitHub</a> · <a href="{MZPEAK}">mzpeak.org</a></div></footer>
</body>
</html>
"""


# ── release level ───────────────────────────────────────────────────────────────────────────────────────────────
def catalog(models, release, issued):
    """DCAT catalogue of the release: every data set with its landing page and distributions."""
    root = f"{SITE}/{release}"
    ctx = {"dcat": "http://www.w3.org/ns/dcat#", "dct": "http://purl.org/dc/terms/", "foaf": "http://xmlns.com/foaf/0.1/",
           "xsd": "http://www.w3.org/2001/XMLSchema#", "spdx": "http://spdx.org/rdf/terms#"}
    ds = []
    for m in models:
        dist = []
        for f in m["files"]:
            x = {"@id": f["url"], "@type": "dcat:Distribution", "dct:title": f["rel"],
                 "dcat:downloadURL": {"@id": f["url"]}, "dcat:accessURL": {"@id": m["page"]},
                 "dcat:mediaType": {"@id": "https://www.iana.org/assignments/media-types/" + f["media"]},
                 "dcat:byteSize": {"@value": str(f["size"]), "@type": "xsd:nonNegativeInteger"}}
            if f["licences"]:
                x["dct:license"] = [{"@id": u} for u in f["licences"]]
            if f["sha256"]:
                x["spdx:checksum"] = {"@type": "spdx:Checksum", "spdx:algorithm": {"@id": "spdx:checksumAlgorithm_sha256"},
                                      "spdx:checksumValue": f["sha256"]}
            if f["modified"]:
                x["dct:modified"] = {"@value": f["modified"], "@type": "xsd:date"}
            dist.append(x)
        d = {"@id": m["cite"], "@type": "dcat:Dataset", "dct:identifier": m["cite"], "dct:title": name_of(m),
             "dct:description": description_of(m), "dcat:landingPage": {"@id": m["page"]},
             "dct:publisher": {"@id": MZPEAK}, "dcat:keyword": [m["category"]] + m["kinds"],
             "dct:source": [{"@id": r["record_url"]} for r in m["records"]], "dcat:distribution": dist,
             "foaf:isPrimaryTopicOf": {"@id": m["jsonld"]}}
        if m["modified"]:
            d["dct:issued"] = {"@value": m["modified"], "@type": "xsd:date"}
        if m["licences"]:
            d["dct:license"] = [{"@id": u} for u in m["licences"]]
        ds.append(d)
    return {"@context": ctx, "@id": f"{root}/index.html", "@type": "dcat:Catalog",
            "dct:title": f"mzPeak example data ({release})",
            "dct:description": "Example mass spectrometry data sets in mzPeak, each with the files it was converted from. "
                               "Every data set is one run (or one imaging acquisition) of a public source data set.",
            "dct:publisher": {"@id": MZPEAK, "@type": "foaf:Organization", "foaf:name": PUBLISHER["name"]},
            "foaf:homepage": {"@id": f"{root}/index.html"}, "dct:issued": {"@value": issued, "@type": "xsd:date"},
            "dcat:dataset": ds}


def sitemap(entries):
    """entries: [(url, lastmod or '')] -> sitemap.xml text."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, lastmod in entries:
        out.append(f"<url><loc>{html.escape(url)}</loc>" + (f"<lastmod>{lastmod}</lastmod>" if lastmod else "") + "</url>")
    return "\n".join(out + ["</urlset>", ""])


def robots(release):
    return f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/{release}/sitemap.xml\n"


def write_site(outdir, datasets, release, other_pages=(), fair_dir=None):
    """Write every landing page, the catalogue, sitemap.xml, robots.txt and fair-gaps.tsv into `outdir` (the bucket
    root of `release`). `other_pages`: site-relative pages that belong in the sitemap (index.html, tile pages).
    Returns {id: page path relative to outdir} and the gap rows."""
    sources, checksums, index = load_caches(fair_dir)
    pids = load_pids(fair_dir)
    os.makedirs(os.path.join(outdir, "datasets"), exist_ok=True)
    models, pages, gaps = [], {}, []
    for ds in datasets:
        m = build_model(ds, release, sources, checksums, index, pids)
        doc = jsonld(m)
        base = os.path.join(outdir, "datasets", ds["id"])
        with open(base + ".jsonld", "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False); f.write("\n")
        with open(base + ".linkset.json", "w", encoding="utf-8") as f:
            json.dump(linkset(m), f, indent=1); f.write("\n")
        with open(base + ".html", "w", encoding="utf-8") as f:
            f.write(page_html(m, doc))
        models.append(m); pages[ds["id"]] = f"datasets/{quote(ds['id'])}.html"; gaps += m["gaps"]
    issued = max((m["modified"] for m in models if m["modified"]), default="")
    with open(os.path.join(outdir, "catalog.jsonld"), "w", encoding="utf-8") as f:
        json.dump(catalog(models, release, issued), f, indent=1, ensure_ascii=False); f.write("\n")
    root = f"{SITE}/{release}"
    entries = [(f"{root}/{p}", issued) for p in other_pages] + [(m["page"], m["modified"]) for m in models]
    with open(os.path.join(outdir, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(sitemap(entries))
    with open(os.path.join(outdir, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(robots(release))
    write_tsv(os.path.join(outdir, "cdn-link-headers.tsv"),
              [dict(prefix=f"{root}/{quote(m['group'])}/", link=f'<{m["page"]}>; rel="collection"; type="text/html", '
                    f'<{m["linkset"]}>; rel="linkset"; type="application/linkset+json"') for m in models],
              ["prefix", "link"], "Link header for every object under prefix (Signposting 'collection'; CDN edge rule).")
    write_tsv(os.path.join(outdir, "fair-gaps.tsv"), [dict(zip(("what", "dataset", "key", "why"), g)) for g in gaps],
              ["what", "dataset", "key", "why"], "What the landing pages had to leave out (local report, not uploaded).")
    return pages, gaps
