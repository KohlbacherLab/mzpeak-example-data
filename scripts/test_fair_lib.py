#!/usr/bin/env python3
"""Self-check for the FAIR landing pages (fair_lib.py and its use in make-s3-index.py): identifiers, licences only
as the source states them, checksums only for the bytes they were computed from, Signposting, linkset, catalogue,
sitemap and the link from a tile page to its landing page. Offline.
Run:  python3 scripts/test_fair_lib.py"""
import json, os, re, shutil, subprocess, sys, tempfile
from html.parser import HTMLParser
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fair_lib as F

TMP = tempfile.mkdtemp(prefix="fair-lib-test.")
FAIR = os.path.join(TMP, "fair")
os.makedirs(FAIR)
G = "general-ms/PXD999999"
EBI, APACHE = F.EBI_TERMS, "https://spdx.org/licenses/Apache-2.0.html"


def caches(primary_licence=True):
    F.write_tsv(os.path.join(FAIR, "sources.tsv"), [
        dict(source="PXD999999", repository="PRIDE", record_url="https://www.ebi.ac.uk/pride/archive/projects/PXD999999",
             title="A study", licence="EMBL-EBI Terms of Use" if primary_licence else "",
             licence_url=EBI if primary_licence else "", creators="Ada Lovelace; Alan Turing",
             citations="10.1000/xyz123", about="NCBITaxon:9606=Homo sapiens"),
        dict(source="github:bigbio/sdrf-annotated-datasets", repository="GitHub",
             record_url="https://github.com/bigbio/sdrf-annotated-datasets", licence="Apache License 2.0", licence_url=APACHE),
    ], ["source", "repository", "record_url", "title", "licence", "licence_url", "creators", "citations", "about"])
    F.write_tsv(os.path.join(FAIR, "checksums.tsv"), [
        dict(key=f"{G}/run.raw", size=10, etag="aaa", sha256="a" * 64, how="test", date="2026-01-01"),
        dict(key=f"{G}/run.mzpeak", size=5, etag="OLD", sha256="b" * 64, how="test", date="2026-01-01"),  # stale ETag
    ], ["key", "size", "etag", "sha256", "how", "date"])
    idx = {"files": [{"name": "spectra_peaks.parquet", "entity_type": "spectrum", "checksum": "c" * 128}],
           "metadata": {"version": "0.9.0", "run": {"id": "run"},
                        "software_list": [{"id": "mzpeak-convert", "version": "9.9.9",
                                           "parameters": [{"accession": "MS:1000799", "name": "custom", "value": "mzpeak-convert"}]}],
                        "instrument_configuration_list": [{"parameters": [{"accession": "MS:1000529", "name": "instrument serial number", "value": "X1"}],
                                                           "components": [{"component_type": "ionsource", "parameters": [
                                                               {"accession": "MS:1000073", "name": "electrospray ionization", "value": None}]}]}],
                        "file_description": {"source_files": [{"name": "run.raw", "parameters": [
                            {"accession": "MS:1000569", "name": "SHA-1", "value": "d" * 40}]}]}}}
    with open(os.path.join(FAIR, "mzpeak-index.json"), "w") as f:
        json.dump({f"{G}/run.mzpeak": {"etag": "mmm", "size": 5, "facts": F.index_facts(idx)}}, f)


def obj(rel, size, tag):
    return (rel, {"Key": f"{G}/{rel}", "Size": size, "ETag": f'"{tag}"', "LastModified": "2026-06-01T00:00:00+00:00"})


DESC = {"id": "PXD999999", "tile": "general-ms", "title": "Thermo <b>test</b>",
        "description": "replaces Zenodo 18502866 — not a source",
        "files": [{"url": "https://ftp.pride.ebi.ac.uk/pride/data/archive/2020/01/PXD999999/run.raw", "path": "run.raw"},
                  {"url": "https://raw.githubusercontent.com/bigbio/sdrf-annotated-datasets/main/datasets/PXD999999/PXD999999.sdrf.tsv",
                   "path": "PXD999999.sdrf.tsv"}]}
DS = dict(id="PXD999999", group=G, category=("general-ms", "General MS Data"), title_html="Thermo <b>test</b>",
          desc_html="A <b>test</b> run.", descriptor=DESC,
          files=[obj("run.raw", 10, "aaa"), obj("run.mzpeak", 5, "mmm"), obj("PXD999999.sdrf.tsv", 3, "sss")])
PAGE = "https://data.mzpeak.org/v09/datasets/PXD999999.html"

# 1. sources come from the descriptor's URLs and folder accession, never from prose ("replaces Zenodo ...")
assert [r[0] for r in F.source_refs(DESC)] == ["PXD999999", "github:bigbio/sdrf-annotated-datasets"], F.source_refs(DESC)

# 2. identifiers, profile, publisher, access, provenance relations (isBasedOn, never sameAs at the top)
caches()
src, cs, ix = F.load_caches(FAIR)
m = F.build_model(DS, "v09", src, cs, ix)
doc = F.jsonld(m)
assert doc["@id"] == doc["identifier"] == doc["url"] == PAGE
assert doc["http://purl.org/dc/terms/conformsTo"]["@id"] == F.BIOSCHEMAS_DATASET
assert doc["publisher"]["name"] and doc["isAccessibleForFree"] is True and "sameAs" not in doc
assert [b["@id"] for b in doc["isBasedOn"]][0] == "https://www.ebi.ac.uk/pride/archive/projects/PXD999999"
assert [c["name"] for c in doc["creator"]] == ["Ada Lovelace", "Alan Turing"]
assert "https://doi.org/10.1000/xyz123" in [c["@id"] for c in doc["citation"]]
assert [t["termCode"] for t in doc["measurementTechnique"]] == ["MS:1000073"]       # a serial number is no technique
assert doc["about"][0]["url"] == "http://purl.obolibrary.org/obo/NCBITaxon_9606"
assert doc["name"].startswith("PXD999999, run run:") and "with the study SDRF" in doc["name"]

# 3. licences per file from its own source; the mzPeak carries every input's terms; checksum only for its ETag
dist = {d["name"]: d for d in doc["distribution"]}
assert dist["run.raw"]["license"] == EBI and dist["PXD999999.sdrf.tsv"]["license"] == APACHE
assert sorted(dist["run.mzpeak"]["license"]) == sorted([EBI, APACHE]) and sorted(doc["license"]) == sorted([EBI, APACHE])
assert dist["run.raw"]["sha256"] == "a" * 64 and "sha256" not in dist["run.mzpeak"] and "sha256" not in dist["PXD999999.sdrf.tsv"]
assert dist["run.mzpeak"]["encodingFormat"] == "application/zip" and dist["PXD999999.sdrf.tsv"]["encodingFormat"] == "text/tab-separated-values"
assert {g[0] for g in m["gaps"]} == {"checksum"}

# 4. Signposting in the HTML head, the embedded JSON-LD equals the sidecar, no e-mail addresses
page = F.page_html(m, doc)


class Head(HTMLParser):
    def __init__(self):
        super().__init__(); self.links, self.ld, self._in = [], [], False

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "link":
            self.links.append((a.get("rel"), a.get("href"), a.get("type")))
        self._in = tag == "script" and a.get("type") == "application/ld+json"

    def handle_data(self, d):
        if self._in:
            self.ld.append(d)

    def handle_endtag(self, tag):
        self._in = False


h = Head(); h.feed(page)
rels = {r for r, _, _ in h.links}
assert {"cite-as", "describedby", "linkset", "type", "item", "license"} <= rels, rels
assert ("cite-as", PAGE, None) in h.links
assert ("describedby", m["jsonld"], "application/ld+json") in h.links
assert json.loads("".join(h.ld).replace("<\\/", "</")) == doc
assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", page.replace("@context", "").replace("@type", "").replace("@id", ""))

# 5. linkset: page -> items, file -> collection, JSON-LD -> describes
ls = F.linkset(m)["linkset"]
assert ls[0]["anchor"] == PAGE and len(ls[0]["item"]) == 3
assert all(c["collection"][0]["href"] == PAGE for c in ls[1:-1]) and ls[-1]["describes"][0]["href"] == PAGE

# 6. a source without a licence it states: no licence claimed for its files, the mzPeak or the data set
caches(primary_licence=False)
src, cs, ix = F.load_caches(FAIR)
m2 = F.build_model(DS, "v09", src, cs, ix)
d2 = F.jsonld(m2)
dist2 = {d["name"]: d for d in d2["distribution"]}
assert "license" not in d2 and "license" not in dist2["run.raw"] and "license" not in dist2["run.mzpeak"]
assert dist2["PXD999999.sdrf.tsv"]["license"] == APACHE
assert {(g[0], g[2].rsplit("/", 1)[1]) for g in m2["gaps"] if g[0] == "licence"} == {("licence", "run.raw"), ("licence", "run.mzpeak")}
assert 'rel="license"' not in F.page_html(m2, d2)

# 7. a registered PID (fair/pids.tsv) becomes @id, identifier and cite-as; the page URL stays the url
m3 = F.build_model(DS, "v09", src, cs, ix, {"PXD999999": "https://w3id.org/mzpeak/v09/PXD999999"})
d3 = F.jsonld(m3)
assert d3["@id"] == d3["identifier"] == "https://w3id.org/mzpeak/v09/PXD999999" and d3["url"] == PAGE
assert F.linkset(m3)["linkset"][0]["cite-as"] == [{"href": "https://w3id.org/mzpeak/v09/PXD999999"}]

# 8. write_site: pages, sidecars, DCAT catalogue, sitemap, robots.txt, gap report
caches()
out = os.path.join(TMP, "site")
pages, gaps = F.write_site(out, [DS], "v09", other_pages=["index.html"], fair_dir=FAIR)
assert pages == {"PXD999999": "datasets/PXD999999.html"}
for f in ("datasets/PXD999999.html", "datasets/PXD999999.jsonld", "datasets/PXD999999.linkset.json", "fair-gaps.tsv",
          "cdn-link-headers.tsv"):
    assert os.path.isfile(os.path.join(out, f)), f
cat = json.load(open(os.path.join(out, "catalog.jsonld")))
assert cat["@type"] == "dcat:Catalog" and cat["dcat:dataset"][0]["dcat:landingPage"]["@id"] == PAGE
assert PAGE in open(os.path.join(out, "sitemap.xml")).read()
assert "Sitemap: https://data.mzpeak.org/v09/sitemap.xml" in open(os.path.join(out, "robots.txt")).read()

# 9. make-s3-index.py: the tile page links its dataset to the landing page (real descriptor + catalogue of MTBLS1129)
listing = {"Contents": [
    {"Key": "sdrf-examples/_catalog.md", "Size": 1, "ETag": '"x"', "LastModified": "2026-06-01T00:00:00+00:00"},
    {"Key": "sdrf-examples/MTBLS1129/MTBLS1129.sdrf.tsv", "Size": 106421, "ETag": '"593364875cb1d49eeec5d349f826ed90"',
     "LastModified": "2026-06-09T05:07:13+00:00"},
    {"Key": "sdrf-examples/MTBLS1129/mzml/menLCCstage2_295.mzML", "Size": 84280260,
     "ETag": '"dfcc4ae867a777f1e1a2d7b44dffc6ec-11"', "LastModified": "2026-06-11T10:09:17+00:00"},
    {"Key": "sdrf-examples/MTBLS1129/mzml/menLCCstage2_295.mzpeak", "Size": 38198195,
     "ETag": '"bd80291952b575eb21ae23730ec5eda4"', "LastModified": "2026-10-03T04:50:42+00:00"}]}
site = os.path.join(TMP, "site2")
r = subprocess.run([sys.executable, os.path.join(HERE, "make-s3-index.py"), site], input=json.dumps(listing),
                   capture_output=True, text=True)
assert r.returncode == 0, r.stderr
assert 'href="datasets/MTBLS1129.html"' in open(os.path.join(site, "sdrf.html")).read()
lp = json.load(open(os.path.join(site, "datasets", "MTBLS1129.jsonld")))
assert lp["@id"] == "https://data.mzpeak.org/v09/datasets/MTBLS1129.html" and len(lp["distribution"]) == 3
assert "https://data.mzpeak.org/v09/datasets/MTBLS1129.html" in open(os.path.join(site, "sitemap.xml")).read()

shutil.rmtree(TMP)
print("fair_lib landing pages: ok")
