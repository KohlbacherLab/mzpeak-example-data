#!/usr/bin/env bash
# Regenerate the browsable site (index.html + one subpage per example class + README.md) from the
# LIVE s3://v09 listing and upload it to the bucket root, together with the FAIR landing pages
# (datasets/<id>.html + .jsonld + .linkset.json), catalog.jsonld, sitemap.xml and robots.txt (fair_lib.py).
# Every object gets an explicit Content-Type: a plain `aws s3 cp` would store .jsonld and .linkset.json as
# binary/octet-stream. robots.txt lands at /v09/robots.txt; crawlers only read it at the host root, which
# needs a CDN rule (docs/HANDOFF-fair-landing-pages.md).
#
# Public read is provided by the bucket's existing root GetObject policy
# (StackIT StorageGRID scheme: urn:sgws:s3:::v09/*) — so NO per-object ACL is used
# (StackIT object ACLs are unreliable; the bucket policy is the supported public-read route).
#
# Idempotent. Re-lists the bucket each run so the deployed index always matches the live contents.
#
# Env (defaults shown):
#   ENDPOINT=https://object.storage.eu01.onstackit.cloud
#   BUCKET=v09
#   AWS_PROFILE=stackit            credentials profile (aws configure --profile stackit)
#   OUTDIR=out/site               local staging dir for the generated pages
#   DRYRUN=0                      set to 1 to generate locally and print the upload plan WITHOUT uploading
#   LISTING=                      a saved list-objects-v2 JSON to build from instead of listing the bucket
#                                 (offline builds; the deployed site must come from a fresh listing)
#
# Usage:
#   bash scripts/push-index-stackit.sh           # regenerate + deploy
#   DRYRUN=1 bash scripts/push-index-stackit.sh  # generate locally only
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

EP="${ENDPOINT:-https://object.storage.eu01.onstackit.cloud}"
B="${BUCKET:-v09}"
PROFILE="${AWS_PROFILE:-stackit}"
OUT="${OUTDIR:-out/site}"
DRYRUN="${DRYRUN:-0}"
case "$DRYRUN" in 0|1) ;; *) echo "DRYRUN must be 0 or 1, not '$DRYRUN'" >&2; exit 2 ;; esac
AWS=(aws --profile "$PROFILE" --endpoint-url "$EP")

say(){ echo "[$(date +%H:%M:%S)] $*"; }

command -v aws >/dev/null || { echo "ERROR: aws CLI not found (brew install awscli)" >&2; exit 1; }
command -v python3 >/dev/null || { echo "ERROR: python3 not found (needed by make-s3-index.py)" >&2; exit 1; }
mkdir -p out "$OUT"

# 1) list the live bucket  ->  2) generate the multi-page site
L=out/v09-listing.json
if [ -n "${LISTING:-}" ]; then
  [ "$DRYRUN" = 1 ] || { echo "ERROR: LISTING is for dry runs only — a deploy must list the live bucket" >&2; exit 2; }
  L="$LISTING"; say "using the saved listing $L (not the live bucket)"
else
  say "listing s3://$B"
  "${AWS[@]}" s3api list-objects-v2 --bucket "$B" --output json > "$L" \
    || { echo "ERROR: could not list bucket (check the '$PROFILE' profile / endpoint)" >&2; exit 1; }
fi
say "generating site -> $OUT"
python3 scripts/make-s3-index.py "$OUT" < "$L" \
  || { echo "ERROR: site generation failed — nothing deployed" >&2; exit 1; }
# 2b) render per-category compression box-scatter PNGs from the emitted ratios.tsv (needs matplotlib;
#     non-fatal if absent — the pages just won't have an <img> to show).
say "rendering per-category ratio plots -> $OUT/*.png"
python3 scripts/make-ratio-plots.py "$OUT" || say "WARN ratio plots skipped (matplotlib unavailable?)"
python3 scripts/make-corpus-ratio.py "$OUT" || say "WARN corpus-ratios plot skipped (matplotlib unavailable?)"

# 3) upload, each object with its media type. DRYRUN=1 prints the same plan and uploads nothing.
shopt -s nullglob
rc=0; n=0
put(){  # put <local file> <key> <content-type>
  n=$((n + 1))
  if [ "$DRYRUN" = "1" ]; then echo "(dryrun) put s3://$B/$2  [$3]"; return 0; fi
  if "${AWS[@]}" s3 cp "$1" "s3://$B/$2" --content-type "$3" --cache-control "no-cache" --only-show-errors; then
    say "put $2"
  else say "FAIL $2"; rc=1; fi
}
# 3a) the landing pages first, so the tile pages never link to a page that is not there yet
for f in "$OUT"/datasets/*.linkset.json; do put "$f" "datasets/$(basename "$f")" "application/linkset+json"; done
for f in "$OUT"/datasets/*.jsonld;       do put "$f" "datasets/$(basename "$f")" "application/ld+json"; done
for f in "$OUT"/datasets/*.html;         do put "$f" "datasets/$(basename "$f")" "text/html; charset=utf-8"; done
[ -f "$OUT/catalog.jsonld" ] && put "$OUT/catalog.jsonld" "catalog.jsonld" "application/ld+json"
# 3b) every generated page (.html) + README.md, the per-category ratio plots, download helper scripts
for f in "$OUT"/*.html; do put "$f" "$(basename "$f")" "text/html; charset=utf-8"; done
[ -f "$OUT/README.md" ] && put "$OUT/README.md" "README.md" "text/markdown; charset=utf-8"
for f in "$OUT"/*.png; do put "$f" "$(basename "$f")" "image/png"; done
for f in "$OUT"/*.sh;  do put "$f" "$(basename "$f")" "text/x-shellscript; charset=utf-8"; done
# 3c) crawler files last: the sitemap lists the pages uploaded above
[ -f "$OUT/sitemap.xml" ] && put "$OUT/sitemap.xml" "sitemap.xml" "application/xml"
[ -f "$OUT/robots.txt" ]  && put "$OUT/robots.txt" "robots.txt" "text/plain; charset=utf-8"

if [ "$DRYRUN" = "1" ]; then
  say "DRYRUN — generated in $OUT, NOT uploaded ($n objects planned above; fair-gaps.tsv and ratios.tsv stay local)"
  exit 0
fi

# 4) verify the landing page is publicly served as HTML (200 + text/html)
url="$EP/$B/index.html"
read -r code ctype < <(curl -fsS -o /dev/null -w '%{http_code} %{content_type}\n' "$url" 2>/dev/null || echo "000 unreachable")
say "live: $url  (HTTP $code, $ctype)"
for f in "$OUT"/*.html; do [ "$(basename "$f")" = index.html ] && continue; echo "       $EP/$B/$(basename "$f")"; done
for f in "$OUT"/datasets/*.jsonld; do        # one landing page and its JSON-LD: served with the types set above?
  k="datasets/$(basename "$f" .jsonld)"
  for ext in html jsonld; do
    read -r code ctype < <(curl -fsS -o /dev/null -w '%{http_code} %{content_type}\n' "$EP/$B/$k.$ext" 2>/dev/null || echo "000 unreachable")
    say "live: $EP/$B/$k.$ext  (HTTP $code, $ctype)"
  done
  break
done
exit $rc
