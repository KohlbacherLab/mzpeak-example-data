# mzPeak example data

The **describe-don't-store** companion to the [mzPeak](https://mzpeak.org) example
corpus. This repository commits the *structure*, *descriptions* and *scripts* for the
full mzPeak validation/benchmark corpus — but **none of the data itself**. Each dataset
is one small YAML descriptor; one command rebuilds every file by downloading from the
original public repositories (PRIDE, MassIVE, MetaboLights, Zenodo, ProteoWizard) and
running [mzPeakConverter](https://github.com/okohlbacher/mzPeakConverter) to (re)generate
the `.mzpeak` files.

> The corpus is ~330 GB of vendor raw + open-format + converted data. Committing it to
> git is neither possible nor useful. Committing *how to rebuild it* is.

## Quickstart

```sh
git clone https://github.com/kohlbacherlab/mzpeak-example-data.git
cd mzpeak-example-data
pip install pyyaml                       # the only dependency of the YAML tooling

scripts/update.sh                                    # rebuild EVERY dataset + publish
scripts/update.sh data/general-ms/PXD000155/PXD000155.yaml   # just one dataset
scripts/update.sh --dry-run                          # download, convert, upload nothing (rebuilds the catalogs)
```

`update.sh` runs the whole pipeline for the selected datasets and is **idempotent** at
every step: **download → convert → upload → rebuild catalogs → publish site**. Skip steps
with `--no-fetch` / `--no-convert` / `--no-upload` / `--no-publish`. Only what a dataset
converts is uploaded: its `.mzpeak`, the raw unit it was made from, and the files its
convert flags name (`--sdrf`, `--image`, `--config`).

## Add / remove a dataset

See **[`HOW-TO-ADD-DATA.txt`](HOW-TO-ADD-DATA.txt)**. In short:

```sh
scripts/new-dataset.sh <tile> <id>          # scaffold data/<tile>/<id>/<id>.yaml
$EDITOR data/<tile>/<id>/<id>.yaml          # set title, description, file urls
scripts/update.sh data/<tile>/<id>/<id>.yaml
```

## What's in here

```
.
├── README.md                 # this file
├── HOW-TO-ADD-DATA.txt        # how to add / remove a dataset
├── REMOVED.md                # datasets removed from the corpus, and why
├── .gitignore                # commits only YAML + generated _catalog.md; ignores all data
├── cors.json                 # bucket CORS policy (S3 publishing)
├── docs/CORPUS.md            # narrative inventory: every dataset, accession + source
├── docs/pruned/              # one record per `sync-s3.sh --prune`: the keys it deleted
├── data/
│   ├── TEMPLATE.yaml         # copy this to start a new dataset
│   └── <tile>/               # one of: general-ms, ims-examples, imzml-examples,
│       ├── _tile.yaml        #   sdrf-examples, tof-grid-examples, pwiz-examples
│       ├── _catalog.md       #   GENERATED from the YAML (do not hand-edit)
│       └── <id>/<id>.yaml    #   one descriptor per dataset (id/title/desc/files/convert)
└── scripts/
    ├── update.sh             # the one command: download->convert->upload->catalogs->publish
    ├── new-dataset.sh        # scaffold a descriptor from the template
    ├── fetch-dataset.py      # download a dataset's files (idempotent)
    ├── convert-dataset.py    # raw -> mzPeak via mzpeak-convert (idempotent)
    ├── build-catalogs.py     # regenerate every _catalog.md from the YAML
    ├── corpus_lib.py         # loader, selector, and the conversion-unit rule (upload / list / prune)
    ├── test_corpus_lib.py    # self-check for that rule: python3 scripts/test_corpus_lib.py
    ├── build-corpus-site.sh  # canonical site builder (index + per-tile pages + ratio plots)
    ├── make-s3-index.py      # render the site from the live bucket listing (needs PyYAML)
    ├── make-ratio-plots.py   # per-category compression-ratio figures
    ├── sync-s3.sh            # publish each dataset's converted unit; --prune deletes the rest
    └── push-index-stackit.sh # rebuild + deploy index.html
```

## Requirements

- `python3` + **PyYAML** (`pip install pyyaml`), `curl`, `unzip`, `git`, and the AWS CLI
  (for upload/publish; downloading needs no credentials).
- **`mzpeak-convert`** for the convert step: set `$MZPEAK_CONVERT`, put it on `PATH`, or
  build it from [mzPeakConverter](https://github.com/okohlbacher/mzPeakConverter). If it
  isn't found, conversion is skipped (download/publish still work).
- **Vendor raw with no cross-platform reader** (SCIEX `.wiff`, Agilent `.d`, Waters `.raw`,
  Bruker `.d`-BAF) converts only on Windows/Linux with the vendor libraries, or anywhere via
  `--via-msconvert` (ProteoWizard). Thermo `.raw` additionally needs a .NET 8+ runtime.

## Publishing to S3

The bucket holds, per dataset, only **what that dataset converts**: its `.mzpeak`, the raw
unit it was made from, and the files its convert flags name. A `.d`/`.raw` bundle stays a
`<unit>.zip` when the bucket already holds that zip, or when this checkout holds one that
opens and holds just the unit at its declared size. The unit comes from the descriptor —
`convert.input`, or the `unit` a conversion recorded — so the rule is the same on every
machine. The site lists exactly that, with each card's raw size measured on the unzipped unit.

```sh
bash scripts/sync-s3.sh --dry-run --prune   # plan: what would be uploaded and deleted
bash scripts/sync-s3.sh                     # upload each dataset's unit, rebuild + deploy the site
bash scripts/sync-s3.sh --prune             # ... and delete every object no conversion uses
```

`--prune` deletes deposit archives, a deposit's other runs, READMEs, side files, datasets
that name nothing to convert, and datasets recorded in `REMOVED.md`. It refuses to run while
git shows a descriptor or `REMOVED.md` uncommitted (a dry run only warns), holds back any
dataset whose `.mzpeak`, raw (in full: every file at its size, an imzML's `.ibd`, a `.wiff`'s
`.wiff.scan`) or flag inputs are not on the bucket, writes the keys it deletes to `docs/pruned/<UTC time>.tsv` first, and checks
afterwards that exactly those keys are gone. **Bucket versioning is off: a delete cannot be
undone.**

To rebuild the site alone, from the catalogs and the live listing:

```sh
python3 scripts/build-catalogs.py     # YAML        -> _catalog.md
bash    scripts/build-corpus-site.sh  # _catalog.md + bucket -> index.html + per-tile pages
```

Public read is served by the bucket's root GetObject policy; `cors.json` allows Range
requests from the site origin.

### FAIR landing pages

`make-s3-index.py` also writes one landing page per listed dataset
(`datasets/<id>.html` with embedded schema.org/Bioschemas JSON-LD and FAIR Signposting, plus
`<id>.jsonld` and `<id>.linkset.json`), a DCAT `catalog.jsonld`, `sitemap.xml` and `robots.txt`;
`push-index-stackit.sh` uploads them with their media types (build-corpus-site.sh does not).
The facts come from three committed caches in `fair/`, refreshed read-only by:

```sh
python3 scripts/fair-refresh.py sources                        # licences, creators, DOIs from the source records
python3 scripts/fair-refresh.py index     out/v09-listing.json # mzpeak_index.json of the PUBLISHED .mzpeak files
python3 scripts/fair-refresh.py checksums out/v09-listing.json # SHA-256 of local copies whose bytes match the ETag
python3 scripts/test_fair_lib.py
```

A licence is stated only where the source record states one; a checksum only for the exact
published bytes (ETag). See `docs/HANDOFF-fair-landing-pages.md`.

## Relationship to other repos

| Repo | Role |
|---|---|
| [mzpeak.org](https://mzpeak.org) | format overview, rationale, draft spec, viewer |
| [HUPO-PSI/mzPeak-specification](https://github.com/HUPO-PSI/mzPeak-specification) | the specification |
| [mzPeakConverter](https://github.com/okohlbacher/mzPeakConverter) | the `mzpeak-convert` CLI this repo drives |
| [mzPeakValidator](https://github.com/okohlbacher/mzPeakValidator) | independent conformance validation |
| **mzpeak-example-data** (here) | reproducible recipe for the example corpus |

## License

[MIT](LICENSE) for the scripts and descriptions. The underlying datasets are third-party
public deposits, each under its own terms — cite the originating accession (see
[`docs/CORPUS.md`](docs/CORPUS.md)).
