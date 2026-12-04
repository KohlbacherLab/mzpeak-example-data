# Handoff: FAIR landing pages for data.mzpeak.org (release v09)

*Written 2026-12-04 for the agent that deploys the website. Branch `fair-landing-pages`, code commit `0682474`
(local only, not pushed). Nothing was uploaded to the bucket, no CDN setting was changed, nothing was pushed to
GitHub.*

## 1. Goal

F-UJI 4.0.1 (metrics v0.8) scored a bare file URL on data.mzpeak.org at 3/26: there was no landing page, no
metadata and no typed links. A hand-made prototype page for one example (MTBLS1129) scored 25/26. This branch makes
the site generator write such a page for **every data set in the catalogue (61)**, plus a release catalogue,
`sitemap.xml` and `robots.txt`, and links every card on the tile pages to its page.

Rules the generator follows, from the analysis and its reviews:

- Each example is **one run** of a larger study. It gets its own identifier (its page URL) and points to the
  source study with `isBasedOn`, never `sameAs`.
- A licence is stated **only where the source record states one** (PRIDE `license`, MetaboLights
  `datasetLicense`, Zenodo `metadata.license`, GitHub repository licence). EBI-hosted studies under
  "EMBL-EBI Terms of Use" are shown as such, not as CC0. Where the record states none, the page claims none and says
  so.
- A SHA-256 is stated **only for the exact published bytes**, keyed by the object's ETag and size. If an object
  changes, its checksum disappears from the page until it is recomputed.
- **No PID or DOI is invented.** The page URL is `@id`, `identifier` and `cite-as` until a registered PID exists.
- No e-mail addresses anywhere; creator names only as listed on the source record.

## 2. What changed

| File | Change |
| :-- | :-- |
| `scripts/fair_lib.py` (new) | Builds each page: HTML with embedded schema.org Dataset JSON-LD (`dct:conformsTo` Bioschemas Dataset 1.0-RELEASE), FAIR Signposting `<link>`s, the `.jsonld` sidecar, an RFC 9264 linkset, the DCAT `catalog.jsonld`, `sitemap.xml`, `robots.txt`, and two local reports (`fair-gaps.tsv`, `cdn-link-headers.tsv`). No network access. |
| `scripts/fair-refresh.py` (new) | Fills the caches in `fair/` (read-only towards every remote). Subcommands `sources`, `index`, `checksums`, `stream`. |
| `scripts/make-s3-index.py` | Calls `fair_lib.write_site()` before writing the tile pages; each dataset card gets a "Data set page" link; `index.html` gets `<link rel="describedby" href="catalog.jsonld">` and a sentence pointing to the catalogue; `README.md` (bucket manifest) lists each page. |
| `scripts/push-index-stackit.sh` | Uploads `datasets/*.html`, `*.jsonld`, `*.linkset.json`, `catalog.jsonld`, `sitemap.xml`, `robots.txt` with explicit media types (landing pages first, crawler files last). `DRYRUN=1` prints the full upload plan. New `LISTING=` (dry runs only) builds from a saved listing. |
| `scripts/test_fair_lib.py` (new) | Offline tests of the generator and of the tile-page link (see section 9). |
| `fair/sources.tsv` | 63 source records: repository, record URL, title, licence (with the verbatim API value as evidence), creator names, publication DOIs, organism/disease terms. |
| `fair/licence-overrides.tsv` | Licences a person verified on the record itself. One row: `bigbio/proteomics-sample-metadata` is GPL-2.0-or-later per its README (GitHub's licence field says only GPL-2.0). Checked again on 2026-12-04. |
| `fair/mzpeak-index.json` | For all 61 published `.mzpeak` objects: facts from the `mzpeak_index.json` inside the **published** file, read with HTTP range requests (about 4 requests per file), keyed by ETag. |
| `fair/checksums.tsv` | 379 SHA-256 values (see section 7). |
| `README.md` (repo) | Short section "FAIR landing pages". |

URLs (all on the canonical host, independent of `CDN_BASE`):

- `https://data.mzpeak.org/v09/datasets/<descriptor id>.html` (+ `.jsonld`, `.linkset.json`). A plain object key
  outside the tile prefixes: `sync-s3.sh --prune` never touches it and no CDN rewrite is needed. All descriptor ids
  are unique; the generator stops if two collide.
- `https://data.mzpeak.org/v09/catalog.jsonld`, `/v09/sitemap.xml` (66 URLs: index, 4 tile pages, 61 data sets),
  `/v09/robots.txt`.

What each page states, and from where:

| Field | Source |
| :-- | :-- |
| name, description | descriptor title, catalogue text (`_catalog.md`), run = mzPeak file name; says it is one run and that the rest stays at the source |
| `creator` | names on the primary source record (PRIDE submitters and lab heads, MetaboLights study people, Zenodo creators, MassIVE/ProteomeCentral contacts); for a GitHub source, "Contributors to owner/repo" |
| `publisher` | Organization "mzPeak project", https://www.mzpeak.org/ (**owner to confirm**) |
| `license` | per file from its own source; the mzPeak lists the terms of every input; data-set level only when every file has known terms |
| `isBasedOn`, `citation` | source records; their publication DOIs; the mzPeak white paper |
| `about` | NCBITaxon / DOID terms from PRIDE and PROXI records (study level) |
| `measurementTechnique`, `variableMeasured` | PSI-MS terms from the published mzPeak's instrument configuration (ion source, analyser, detector types) and its contents |
| `distribution` | every listed file: `contentUrl`, `encodingFormat`, `contentSize`, `sha256` (if recorded), `license`, `dateModified`, `isBasedOn` |
| provenance section | software chain, mzpeak-convert version (0.17.2 for all 61 published files), mzPeak format 0.9.0, conversion options, input files with the SHA-1 the reader recorded, archive members with their SHA-512 |
| `datePublished` | latest `LastModified` of the data set's objects (**owner to confirm the rule**) |

## 3. Results

Built with `DRYRUN=1 bash scripts/push-index-stackit.sh` from a fresh read-only listing of `s3://v09` (the
`stackit` profile works; the listing equals the cached `out/v09-listing.json` of 2026-10-04 except for two
pwiz-tests files). 61 landing pages, 194 objects in the upload plan.

F-UJI 4.0.1, metrics v0.8, local instance on port 1073, page URL submitted, files relayed read-only from the live
origin ("as-is" headers):

| Page | Score | Missing |
| :-- | :-- | :-- |
| MTBLS1129 | 25/26 | F1-02MD (PID) |
| PXD011799 | 25/26 | F1-02MD |
| zenodo-DESI | 25/26 | F1-02MD |
| thermo-fusion-lumos | 24/26 | F1-02MD, R1.3-02D (only Thermo RAW and mzPeak: F-UJI knows neither format) |
| thermo-qexactive-plus | 24/26 | F1-02MD, R1.3-02D |
| MSV000090203 | 24/26 | F1-02MD, R1.1-01M (MassIVE states no licence) |

Projection for all 61 from the same rules (not measured): 23 pages at 25/26, 31 at 24/26, 7 at 23/26. A PID adds
one point to each. Raw F-UJI JSON: see section 8.

## 4. How to deploy

Run from the repository root on a machine with the `stackit` profile. The branch is based on
`descriptors-2026-10-01` (33 commits ahead of `main`); merge or rebase as the owner decides before deploying.

```sh
git switch fair-landing-pages
python3 scripts/test_corpus_lib.py && python3 scripts/test_fair_lib.py

# 1. Refresh the caches against the bucket as it is now (all read-only; commit fair/ afterwards)
aws --profile stackit --endpoint-url https://object.storage.eu01.onstackit.cloud \
    s3api list-objects-v2 --bucket v09 --output json > out/v09-listing.json
python3 scripts/fair-refresh.py sources                         # ~2 min, source-repository APIs
python3 scripts/fair-refresh.py index     out/v09-listing.json  # ~1 min, range reads of new/changed .mzpeak only
python3 scripts/fair-refresh.py checksums out/v09-listing.json  # local disk only, ~2 min for ~70 GB
git add fair && git commit -m "fair: refresh caches"            # only if something changed

# 2. Build and read the plan (uploads nothing)
DRYRUN=1 bash scripts/push-index-stackit.sh
less out/site/fair-gaps.tsv                                      # what the pages had to leave out

# 3. Deploy (index, tile pages, landing pages, catalogue, sitemap, robots.txt)
bash scripts/push-index-stackit.sh
#   or, with the CDN host in every tile-page link (check Range/CORS on the CDN first):
#   CDN_BASE=https://data.mzpeak.org/v09 bash scripts/push-index-stackit.sh

# 4. Check what is served
for u in datasets/MTBLS1129.html datasets/MTBLS1129.jsonld datasets/MTBLS1129.linkset.json catalog.jsonld sitemap.xml robots.txt; do
  curl -sI "https://data.mzpeak.org/v09/$u" | grep -iE '^(HTTP|content-type)'
done
```

Notes:

- `sync-s3.sh` deploys through `push-index-stackit.sh`, so it uploads the pages too. `build-corpus-site.sh` (marked
  as a locked pipeline) was **not** changed and does **not** upload `datasets/`, `catalog.jsonld`, `sitemap.xml` or
  `robots.txt`. Deploy with `push-index-stackit.sh` or `sync-s3.sh`, or extend `build-corpus-site.sh` if the owner
  wants that path to stay canonical.
- matplotlib is missing on this machine, so the dry run skipped the ratio plots. A deploy without matplotlib leaves
  the PNGs already on the bucket in place.
- `fair-gaps.tsv`, `cdn-link-headers.tsv` and `ratios.tsv` stay local; the push script never uploads them.
- Landing pages of a data set that is later removed are not deleted (identifiers should keep resolving). Replace such
  a page with a short "withdrawn" page if needed.
- **Every local mzPeak (61 of 61) is a newer build than the published one** (local re-conversions with
  mzpeak-convert 0.19.4, per their `.built` markers; the bucket holds 0.17.2 files). If `sync-s3.sh` uploads them, run step 1 again before step 3. If
  you forget, the pages do not show wrong values: facts and checksums keyed to the old ETag simply disappear
  ("not recorded yet").

## 5. CDN and object changes still needed

None of these changes the F-UJI score (measured with a CDN simulation in the prototype), but browsers, the viewer
and other harvesters need them.

### 5.1 Content-Type of existing objects (on the objects, because the viewer reads the bucket host directly)

Today `.mzML`, `.imzML` and `.mzpeak` are `binary/octet-stream`. Rewrite them in place. The plan command below
prints the commands and changes nothing; review it, then run it.

```sh
python3 - > out/retype.sh <<'EOF'
import json, shlex, sys
sys.path.insert(0, "scripts"); import fair_lib as F
AWS = "aws --profile stackit --endpoint-url https://object.storage.eu01.onstackit.cloud"
for o in json.load(open("out/v09-listing.json"))["Contents"]:
    k = o["Key"]; low = k.lower()
    if not low.endswith((".mzml", ".imzml", ".mzpeak")):
        continue
    mt, _ = F.media(k)                      # application/xml or application/zip
    extra = " --content-disposition attachment" if low.endswith((".mzml", ".imzml")) else ""
    uri = shlex.quote(f"s3://v09/{k}")
    print(f"{AWS} s3 cp {uri} {uri} --metadata-directive REPLACE --content-type {mt}{extra} --cache-control no-cache --only-show-errors")
EOF
wc -l out/retype.sh && head -3 out/retype.sh   # 374 objects today, including pwiz-examples and box-convert
# bash out/retype.sh      # when approved
```

- `--metadata-directive REPLACE` drops all other metadata, so the command sets `Cache-Control` again.
- A copy in place can change an object's **ETag** (a multipart copy computes a new one). Afterwards: re-list, run
  `fair-refresh.py index` and `checksums` again, and re-stream the one checksum that came from a download:
  `python3 scripts/fair-refresh.py stream out/v09-listing.json sdrf-examples/MTBLS1129/mzml/menLCCstage2_295.mzpeak`.
- Purge the Bunny pull-zone cache for the changed URLs.
- Optional for the other types: `.ibd`, `.raw`, `.wiff`, `.wiff.scan`, `.lcd` as `application/octet-stream`;
  `.zip` as `application/zip`; `.tif` as `image/tiff` (`fair_lib.media()` gives the type for any key).

### 5.2 BunnyCDN edge rules

1. **Link header on data objects** (Signposting `collection` from content to landing page, plus the linkset).
   `out/site/cdn-link-headers.tsv` has one row per data set: a URL prefix and the exact header value, e.g.

   ```
   https://data.mzpeak.org/v09/sdrf-examples/MTBLS1129/   <https://data.mzpeak.org/v09/datasets/MTBLS1129.html>; rel="collection"; type="text/html", <https://data.mzpeak.org/v09/datasets/MTBLS1129.linkset.json>; rel="linkset"; type="application/linkset+json"
   ```

   One edge rule per row: condition "Request URL" matches `<prefix>*`, action "Set Response Header" `Link` = value.
   If 61 rules exceed the pull zone's limit, use one Bunny edge script that looks the prefix up in this table.
   F-UJI 4.0.1 does not follow `collection`, so bare file URLs keep scoring 3–4/26; submit page URLs.
2. **Root redirect**: condition URL equals `https://data.mzpeak.org/` → redirect (302) to
   `https://data.mzpeak.org/v09/index.html`. Today `/` returns 400.
3. **robots.txt at the host root**: crawlers read only `https://data.mzpeak.org/robots.txt`, which today is the
   S3 service root. Either rewrite the origin path `/robots.txt` → `/v09/robots.txt` (preferred, if the pull zone
   supports it) or redirect it there (Google follows redirects for robots.txt; some crawlers do not). The file
   allows everything and names `https://data.mzpeak.org/v09/sitemap.xml`.
4. Optional: `Link: <page>; rel="describes"` on each `datasets/*.jsonld`, and the page's Signposting as an HTTP
   `Link` header on `datasets/*.html` (redundant with the `<link>` elements for F-UJI; useful for HEAD-only clients).

Check after each change, on GET and HEAD: `curl -sI <url> | grep -i '^link\|^content-type\|^location'`.

## 6. Persistent identifiers

Only a PID changes the score (FsF-F1-02MD, +1 per page). F-UJI credits a PID only if it resolves to the landing
page's own domain.

- **Per data set (what F-UJI needs):** a w3id.org PURL (free; a pull request to `perma-id/w3id.org` with an
  `.htaccess` such as `RewriteRule ^v09/(.+)$ https://data.mzpeak.org/v09/datasets/$1.html [R=302,L]` under
  `mzpeak/`; w3id is on F-UJI's PID list), or a DataCite DOI whose URL is the page (needs a DataCite member, for
  example through the university library).
- **Wiring:** create `fair/pids.tsv` with the columns `dataset` and `pid`, one row per data set, only after
  `curl -sIL <pid>` lands on the page. Rebuild and deploy. The PID then becomes `@id`, `identifier`, the
  `cite-as` link (HTML head and linkset), "Cite as" on the page and `dct:identifier` in the catalogue; `url` stays
  the page. The generator accepts only `https://doi.org/`, `https://w3id.org/`, `https://hdl.handle.net/` and
  `https://n2t.net/ark:` URLs.
- **Per release (Zenodo version DOI):** a Zenodo record per release can hold the 61 published mzPeak files
  (43.2 GB) plus `catalog.jsonld` and `fair/checksums.tsv` (limits: 50 GB, 100 files). Its version DOI identifies the
  release snapshot and resolves to zenodo.org, so it must **not** be used as a page's `cite-as` or `identifier`
  (F-UJI would assess the Zenodo record instead). Cite it as the release: add it to each page's JSON-LD as
  `isPartOf` (`{"@type": "Dataset", "@id": "https://doi.org/<version DOI>"}`) and to the catalogue as
  `dct:isVersionOf`/`dct:identifier` of the release. This is not implemented yet: a few lines in `fair_lib.jsonld()`
  and `fair_lib.catalog()` once the DOI exists. Use the version DOI, not the concept DOI (the concept DOI follows the
  latest version). Do not deposit anything under a DOI before the owner decides.

## 7. Checksums

`fair/checksums.tsv` holds 379 SHA-256 values. Three were computed by streaming the MTBLS1129 files from
data.mzpeak.org on 2026-12-04 (prototype). 376 come from local copies whose bytes were proven equal to the
published object first: the local file's MD5 (single-part ETag) or multipart MD5 (8/16/32/64 MiB parts) had to equal
the bucket's ETag. Nothing was downloaded for them. Member checksums inside `mzpeak_index.json` (SHA-512 per
archive member, and SHA-256 of the embedded SDRF) are shown on the pages as provenance; they are not checksums of
the downloads.

**Gaps: 105 objects (43.2 GB) have no SHA-256:** 60 of 61 mzPeak files (every local copy is a newer build than the
published file; MTBLS1129's was streamed), 32 members of `bruker-timstof-pro`'s `.d` directory that are not on this disk, 12 small members of
other `.d` directories, and `zenodo-LTP`'s `.imzML`, whose same-size local copy differs from the published bytes.
To fill them:

- after the new mzPeaks are synced: `python3 scripts/fair-refresh.py checksums out/v09-listing.json` (local, free);
- otherwise download and hash: `python3 scripts/fair-refresh.py stream out/v09-listing.json <key> ...`
  (downloads every byte of each key).

The full list is in Appendix B and, after any build, in `out/site/fair-gaps.tsv`.

## 8. How to re-run F-UJI

Always submit the **page URL**, never a file URL, and always pass `metric_version: metrics_v0.8`.

Against the live site after deployment (any F-UJI 4.0.1 instance, no proxy needed):

```sh
curl -s -u "<user>:<password>" -H 'Content-Type: application/json' \
  -d '{"object_identifier": "https://data.mzpeak.org/v09/datasets/MTBLS1129.html", "test_debug": true,
       "metric_version": "metrics_v0.8", "use_datacite": false, "use_github": false}' \
  http://127.0.0.1:1073/fuji/api/v1/evaluate > MTBLS1129.fuji.json
```

Before deployment, with the local harness from this session (scratch directory; it may be gone after a reboot,
then install F-UJI 4.0.1 again):

```sh
L=/private/tmp/claude-501/-Users-kohlbach-AI-mzPeak-Spec/2adcf4f6-6ec8-4914-ba35-8b21133af497/scratchpad
mkdir -p $L/fair/siteroot && rm -rf $L/fair/siteroot/v09 && cp -R out/site $L/fair/siteroot/v09
SITE_ROOT=$L/fair/siteroot $L/landing/fuji/start.sh as-is     # F-UJI :1073, CDN simulation :3130, Tika :9994/:9995
$L/fuji/venv/bin/python -I $L/landing/fuji/evaluate.py https://data.mzpeak.org/v09/datasets/MTBLS1129.html /tmp/x.json
$L/landing/fuji/stop.sh
```

The CDN simulation serves the new files from `siteroot` under the real host name and relays everything else
read-only from the live origin. Results of this session: `$L/fair/fuji-results/final_*.json`.

## 9. Tests

```sh
python3 scripts/test_corpus_lib.py    # existing: conversion-unit rules          -> "corpus_lib unit rules: ok"
python3 scripts/test_fair_lib.py      # new: landing pages, offline              -> "fair_lib landing pages: ok"
```

`test_fair_lib.py` checks: sources come from URLs and folder accessions, not from prose; `@id` = `identifier` = `url`;
Bioschemas profile, publisher, `isAccessibleForFree`, `isBasedOn` and no `sameAs`; licences per file, the mzPeak
inheriting its inputs' terms, and no licence at all where the source states none; a checksum only for its ETag;
Signposting links in the head; embedded JSON-LD equal to the sidecar; no e-mail addresses; linkset relations; a PID
from `pids.tsv`; `write_site` outputs; and, through `make-s3-index.py`, that the tile page links MTBLS1129 to its page.

## 10. Acceptance criteria

1. `https://data.mzpeak.org/v09/datasets/<id>.html` answers 200 `text/html` for all 61 ids in
   `out/site/sitemap.xml`; `.jsonld` answers `application/ld+json`; `.linkset.json` answers
   `application/linkset+json`; `catalog.jsonld`, `sitemap.xml` (`application/xml`) and `robots.txt` (`text/plain`)
   answer 200.
2. Every card on the four tile pages links to its data set page; no link is broken
   (`grep -o 'datasets/[^"]*\.html' out/site/*.html | sort -u` against the bucket listing).
3. F-UJI 4.0.1 with metrics v0.8 on the live page URLs: MTBLS1129, PXD011799 and zenodo-DESI score 25/26; no page
   scores below 23/26; every page earns F2, F3, F4, A1, A1.1, A1.2, I1, I2, I3, R1, R1.2 and R1.3-01M.
4. No page or JSON-LD states a licence that is not in `fair/sources.tsv` or `fair/licence-overrides.tsv`; no
   e-mail address appears in any generated file.
5. For three SHA-256 values on the pages, `curl -s <contentUrl> | shasum -a 256` matches.
6. After section 5: `.mzML`/`.imzML` objects are served as `application/xml`, `.mzpeak` as `application/zip`; a data
   object on data.mzpeak.org carries `Link: <…/datasets/<id>.html>; rel="collection"`; `https://data.mzpeak.org/`
   redirects to `/v09/index.html`; `https://data.mzpeak.org/robots.txt` returns the file.
7. After section 6: each PID in `fair/pids.tsv` resolves to its page, and F-UJI then scores that page one point
   higher.

## 11. Open decisions for the owner

- Publisher name ("mzPeak project", https://www.mzpeak.org/).
- Creators: the source record's people (chosen so that data credit goes to the people who made the data). For
  ProteomeXchange/PRIDE these are the submitter and lab head; the mzPeak project appears as publisher.
- `datePublished` = latest upload of the data set's objects.
- The unlisted ProteoWizard test corpus (`pwiz-tests.html`) has no landing pages; its current page text claims an
  Apache-2.0 redistribution licence that this work did not verify.
- The licence TODOs in Appendix A.

## Appendix A: licence TODOs

14 data sets have files whose source record states no licence that the generator can name. Their pages say
"no licence stated in the source record; see the record before reuse" and claim none. To resolve one, read the
licence statement on the record itself (MassIVE dataset page, iProX/jPOST project page, ProteomeXchange record,
or the ms-imaging.org page behind `beny/imzml`), then add a row to `fair/licence-overrides.tsv` (`source`,
`licence_url` from `fair_lib.LICENCE_NAMES`, `evidence` quoting the statement, `checked` date) and re-run
`fair-refresh.py sources`. If the licence is not in `LICENCE_NAMES`, add it there first. For PXD022801, PXD065872
and PXD076001 the ProteomeXchange record (ProteomeCentral) states no licence either.

| Data set page | Source record(s) without a stated licence | What the record API returned |
| :-- | :-- | :-- |
| `MSV000090203` | [MSV000090203](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000090203) | MassIVE PROXI record has no licence field |
| `MSV000090684` | [MSV000090684](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000090684) | MassIVE PROXI record has no licence field |
| `MSV000092457` | [MSV000092457](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000092457) | MassIVE PROXI record has no licence field |
| `MSV000093587` | [MSV000093587](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000093587) | MassIVE PROXI record has no licence field |
| `MSV000095995` | [MSV000095995](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000095995) | MassIVE PROXI record has no licence field |
| `MSV000096674` | [MSV000096674](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000096674) | MassIVE PROXI record has no licence field |
| `MSV000099123` | [MSV000099123](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000099123) | MassIVE PROXI record has no licence field |
| `PXD022801` | [iprox:IPX0002633000](https://www.iprox.cn/page/project.html?id=IPX0002633000) | iProX offers no machine-readable licence for IPX0002633000; hosting repository of the ProteomeXchange record |
| `PXD065872` | [jpost:JPST003923](https://repository.jpostdb.org/entry/JPST003923) | jPOST offers no machine-readable licence for JPST003923; hosting repository of the ProteomeXchange record |
| `PXD076001` | [iprox:IPX0016302000](https://www.iprox.cn/page/project.html?id=IPX0016302000) | iProX offers no machine-readable licence for IPX0016302000; hosting repository of the ProteomeXchange record |
| `bruker-timstof-pro` | [MSV000101607](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000101607) | MassIVE PROXI record has no licence field |
| `example1-continuous` | [github:beny/imzml](https://github.com/beny/imzml) | GitHub API repository licence: none |
| `example1-processed` | [github:beny/imzml](https://github.com/beny/imzml) | GitHub API repository licence: none |
| `thermo-orbitrap-astral` | [MSV000100943](https://massive.ucsd.edu/ProteoSAFe/QueryMSV?id=MSV000100943) | MassIVE PROXI record has no licence field |

## Appendix B: objects without a SHA-256 (105 objects, 43.2 GB)

Keys are relative to `v09/<tile>/<data set>/`.

| Data set | Objects without a SHA-256 (bytes) |
| :-- | :-- |
| `MSV000090203` | `FM_01_Pos.mzpeak` (1,111,800,313) |
| `MSV000092457` | `DIrwin_spleen_macrophages_aged_b-thal_3133_S2-F12_1_13373.mzpeak` (1,569,869,452)<br>`DIrwin_spleen_macrophages_aged_b-thal_3133_S2-F12_1_13373.d/13373.m/lock.file` (0)<br>`DIrwin_spleen_macrophages_aged_b-thal_3133_S2-F12_1_13373.d/chromatography-data.sqlite-journal` (0) |
| `MSV000096674` | `ec04479_qy_4cell_SanJose_A1.mzpeak` (92,677,728) |
| `MSV000099123` | `20240812_NW-NBSD-kgg_30min-Veh-A_rep1_S3-A1_1_8225.mzpeak` (1,346,924,494)<br>`20240812_NW-NBSD-kgg_30min-Veh-A_rep1_S3-A1_1_8225.d/8225.m/backup-2024-08-12.m/lock.file` (0)<br>`20240812_NW-NBSD-kgg_30min-Veh-A_rep1_S3-A1_1_8225.d/8225.m/backup-2024-08-12_1.m/lock.file` (0)<br>`20240812_NW-NBSD-kgg_30min-Veh-A_rep1_S3-A1_1_8225.d/8225.m/lock.file` (0)<br>`20240812_NW-NBSD-kgg_30min-Veh-A_rep1_S3-A1_1_8225.d/chromatography-data.sqlite-journal` (0) |
| `MTBLS11742` | `blank1.mzpeak` (1,063,357) |
| `MTBLS243` | `03_D24062013T1259_1399CBU_01QC_A3.mzpeak` (442,747) |
| `MTBLS5861` | `HEK_PosOAD1.mzpeak` (19,755,587) |
| `PXD018751` | `SZB8102938.mzpeak` (3,323,090) |
| `PXD022801` | `IPX0002633001_D-239.mzpeak` (140,172) |
| `PXD045201` | `20200214_rmi049_75umPLRPS_Allen_CD3_F6_b.mzpeak` (11,353,400) |
| `PXD053710` | `230120-Exposome_A10-526-C_EX_1ul_zSWATH_37m_r01.mzpeak` (587,955,281) |
| `PXD057269` | `LD401_001fmol_r1.mzpeak` (2,219,569) |
| `PXD059353` | `TD/08Jan2022_InMu_TD.mzpeak` (151,901,280) |
| `PXD065872` | `241213_Ozaki_Brain_1_SWATH.mzpeak` (2,011,087,621) |
| `PXD073126` | `250501_ZMM_KMI_sFtsk_2.mzpeak` (668,118,250) |
| `PXD076001` | `Astral-3_24_FPEP250646839-1A.mzpeak` (1,106,231,299) |
| `PXD076861` | `NreB_PAS_DECONV.mzpeak` (39,519,017) |
| `agilent-6490-triplequad` | `PC_Allan1.mzpeak` (752,974) |
| `agilent-8890-gc-ei` | `EFWS-1.mzpeak` (1,562,085) |
| `agilent-qtof` | `240319-LL-LeeMaire_c18-isoflavone-pos-S25.mzpeak` (233,027,652) |
| `bruker-impact-ii-qtof` | `FM_1-1_01_20254.mzpeak` (108,667,103)<br>`FM_1-1_01_20254.d/icta_11min_neg_semfrag_20254.m/lock.file` (0)<br>`FM_1-1_01_20254.d/ProjectCreationHelper` (0)<br>`FM_1-1_01_20254.d/SyncHelper` (0) |
| `bruker-microtof-q2` | `neg_01_Fistax_1-A,2_01_5715.mzpeak` (21,234,406) |
| `bruker-timstof-pro` | `SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.mzpeak` (1,913,795,248)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/system-info_2026-04-08_01-43-11-AM.txt` (2,323)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/system_activity.txt` (287,615)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/valve-a_angle.txt` (2,310,101)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/valve-b_angle.txt` (2,324,795)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/valve-i_angle.txt` (227,481)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/2026-04-08_01-43-12_Two-column-separation/valve-t_angle.txt` (232,746)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/diaSettings.diasqlite` (24,576)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/hystar.method` (36,991)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/Maldi.method` (1,347)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/microTOFQImpacTemAcquisition.method` (192,651)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/prmSettings.prmsqlite` (36,864)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08.m/submethods.xml` (933)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/diaSettings.diasqlite` (24,576)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/hystar.method` (36,991)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/Maldi.method` (1,347)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/microTOFQImpacTemAcquisition.method` (198,229)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/prmSettings.prmsqlite` (36,864)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/backup-2026-04-08_1.m/submethods.xml` (939)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/desktop.ini` (156)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/diaSettings.diasqlite` (24,576)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/hystar.method` (36,991)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/InstrumentSetup.isset` (3,103)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/Maldi.method` (2,696)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/microTOFQImpacTemAcquisition.method` (196,675)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/prmSettings.prmsqlite` (45,056)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/submethods.xml` (1,001)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/8271.m/synchroSettings.syncsqlite` (4,096)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/chromatography-data-pre.sqlite` (131,072)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/chromatography-data.sqlite` (1,454,080)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/desktop.ini` (140)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/HyStarMetadata.xml` (113,324)<br>`SBA415_Try.d/SBA415(1) Try_Slot1-2_1_8271.d/SampleInfo.xml` (4,908) |
| `sciex-tripletof-6600` | `12_80.mzpeak` (124,605,821) |
| `shimadzu-lcms-9030-qtof` | `Blind_P1_pos_012.mzpeak` (3,939,516) |
| `thermo-fusion-lumos` | `01_CPTAC_TMTS1-NCI7_P_JHUZ_20170509_LUMOS.mzpeak` (369,379,806) |
| `thermo-ltq-ft-ultra-fticr` | `mtab_BIOS_CRAM1620_1_072617_34.mzpeak` (89,318,753) |
| `thermo-ltq-orbitrap-velos` | `TMT_Erwinia_1uLSike_Top10HCD_isol2_45stepped_60min_01.mzpeak` (131,458,657) |
| `thermo-ltq-xl-iontrap` | `2013_30_Amrutha_050713_1.mzpeak` (57,785,449) |
| `thermo-orbitrap-astral` | `20240912_WFB_exp01_magnet_5_0.mzpeak` (3,104,614,317) |
| `thermo-qexactive-plus` | `NEG_Hg22CP_GPSC_1.mzpeak` (70,445,613) |
| `waters-pda-uv` | `QC_LCMS2-2_23_268-1-1.mzpeak` (237,795) |
| `waters-synapt-g2si-hdmse` | `20181203_Capan2_1.mzpeak` (413,989,810) |
| `waters-xevo-g2s-qtof` | `QC01.mzpeak` (39,781,498) |
| `PXD052561` | `20231129_NM4_Xevo_MSe.mzpeak` (186,512,158) |
| `PXD059079` | `20230830_100SPD_NCI7_0p12ng_HS_01_S1-B1_1_2485.mzpeak` (118,047,954)<br>`20230830_100SPD_NCI7_0p12ng_HS_01_S1-B1_1_2485.d/2485.m/backup-2023-08-30.m/lock.file` (0)<br>`20230830_100SPD_NCI7_0p12ng_HS_01_S1-B1_1_2485.d/2485.m/lock.file` (0)<br>`20230830_100SPD_NCI7_0p12ng_HS_01_S1-B1_1_2485.d/chromatography-data.sqlite-journal` (0) |
| `PXD076703` | `20240726_HTnew_RSLC_AU25_Leitner_Martinez_MPL_MUW_MPLID24183_s19_98C_C_1_450ng_GD7_1_2095.mzpeak` (9,100,284,793) |
| `PXD077098` | `2024_08_15_Clicia_Milho_A1_B.mzpeak` (7,131,107,589) |
| `PXD078573` | `20250305_AI_Rui_Xlink_F19_Slot1-28_1_9629.mzpeak` (1,347,628,345) |
| `PXD079072` | `Xinyi3.mzpeak` (812,404,434) |
| `PXD079300` | `25NP03340023_RD8_1_27806.mzpeak` (2,346,463,461) |
| `PXD079445` | `240617_SAR186_A1_EVs.mzpeak` (524,085,370) |
| `agilent-6560-dtims-imqtof` | `CEMS_10ppm.mzpeak` (287,273) |
| `MSV000090684` | `9611_NSMF_CBF_BR1_BioID_20180119_TOF6600_AS13_SWATH.mzpeak` (738,419,669) |
| `MSV000093587` | `Sample002.mzpeak` (818,088,536) |
| `MSV000095995` | `20240826_RNAseB_Reduced_50ngul_1ul_MRM_03.mzpeak` (48,928,116) |
| `PXD011326` | `VD_170826_SWATH_6600_PD_01.mzpeak` (1,108,203,666) |
| `PXD071869` | `08_SWATH_1E_1H.mzpeak` (1,931,718,973) |
| `PXD001283-HR2MSI-urinary-bladder` | `HR2MSImouseurinarybladderS096.mzpeak` (174,428,134) |
| `example1-continuous` | `Example_Continuous.mzpeak` (238,522) |
| `example1-processed` | `Example_Processed.mzpeak` (233,889) |
| `zenodo-18187395-GBM-multimodal` | `imzml/Test_P15_r2.mzpeak` (230,029,922) |
| `zenodo-AP-SMALDI` | `imzML_AP_SMALDI/HR2MSImouseurinarybladderS096.mzpeak` (174,428,134) |
| `zenodo-DESI` | `imzML_DESI/ColAd_Individual/120TopL, 90TopR, 110BottomL, 100BottomR/120TopL, 90TopR, 110BottomL, 100BottomR-centroid.mzpeak` (34,570,680) |
| `zenodo-LA-ESI` | `imzML_LA-ESI/180817_NEG_Thaliana_Leaf_bottom_1_0841.mzpeak` (61,964,396) |
| `zenodo-LTP` | `imzML_LTP/ltpmsi-chilli.mzpeak` (105,157,760)<br>`imzML_LTP/ltpmsi-chilli.imzML` (11,612,702) |
| `PXD009465` | `mzml/t04176_EH_Malaria_WT_PK7_KO_Phos_SCX2.mzpeak` (45,527,551) |
| `PXD011799` | `mzml/20170131_Lumos_RSLC4_Maurer_Hartl_UW_MFPL_TiO2_TMT_fr9.mzpeak` (84,843,285) |
| `PXD014145` | `mzml/MFA381.mzpeak` (309,945,940) |
| `PXD020187` | `mzml/D2_Nat_2.mzpeak` (303,361,805) |
