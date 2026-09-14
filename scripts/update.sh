#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════════════════════════
#  update.sh — ONE command to add or refresh datasets.
#
#  To add data:   copy  data/TEMPLATE.yaml  to  data/<tile>/<id>/<id>.yaml , edit it, then run:
#      scripts/update.sh
#
#  It runs the whole pipeline for the selected datasets:
#      1. download   files          -> data/<tile>/<id>/        (idempotent)
#      2. convert    raw -> mzPeak   -> <unit>.mzpeak           (idempotent; skips if no converter)
#      3. upload     the converted unit only (.mzpeak + its raw + flag inputs) -> s3://$BUCKET/<tile>/<id>/
#      4. catalogs   rebuilt FROM the YAML descriptors          (data/<tile>/_catalog.md)
#      5. publish    the website     -> build-corpus-site.sh
#
#  Usage:
#      scripts/update.sh                                   # all datasets
#      scripts/update.sh data/<tile>/<id>/<id>.yaml ...    # just these
#      scripts/update.sh --id PXD000155
#  Flags:  --no-fetch  --no-convert  --no-upload  --no-publish
#          --dry-run   download, convert, upload and publish nothing (still rebuilds the catalogs and
#                      renders the site locally)
#  Exits non-zero when any step failed. Deleting what no conversion uses is not part of this command:
#  scripts/sync-s3.sh --prune.
#  Env:    ENDPOINT, BUCKET=v09, AWS_PROFILE=stackit, MZPEAK_CONVERT=/path/to/mzpeak-convert
# ════════════════════════════════════════════════════════════════════════════════════════════════
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT"
EP="${ENDPOINT:-https://object.storage.eu01.onstackit.cloud}"; B="${BUCKET:-v09}"
PROFILE="${AWS_PROFILE:-stackit}"
say(){ printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
USAGE="usage: update.sh [--no-fetch] [--no-convert] [--no-upload] [--no-publish] [--dry-run] [--id ID | descriptor.yaml ...]"

FETCH=1; CONVERT=1; UPLOAD=1; PUBLISH=1; DRY=0; SEL=()
for a in "$@"; do case "$a" in
  --no-fetch) FETCH=0 ;; --no-convert) CONVERT=0 ;; --no-upload) UPLOAD=0 ;; --no-publish) PUBLISH=0 ;;
  --dry-run)    DRY=1; FETCH=0; CONVERT=0; UPLOAD=0; PUBLISH=0 ;;
  --id|--all)   SEL+=("$a") ;;          # passed through to the resolver
  --*)          echo "unknown option $a — $USAGE" >&2; exit 2 ;;
  *)            SEL+=("$a") ;;
esac; done
[ "${#SEL[@]}" -eq 0 ] && SEL=(--all)

# resolve the selector once: descriptor path + tile + id per dataset
sel=$(python3 scripts/corpus_lib.py "${SEL[@]}") || { echo "descriptor resolution failed" >&2; exit 1; }
PATHS=(); TILES=(); IDS=()
while IFS=$'\t' read -r p t i; do
  [ -n "$p" ] && { PATHS+=("$p"); TILES+=("$t"); IDS+=("$i"); }
done <<< "$sel"
[ "${#PATHS[@]}" -gt 0 ] || { echo "no datasets matched" >&2; exit 1; }
say "selected ${#PATHS[@]} dataset(s)"

failed=0
if [ "$FETCH" = 1 ]; then say "1/5 download"; python3 scripts/fetch-dataset.py "${PATHS[@]}" || { say "  some downloads failed (see above)"; failed=1; }
else say "1/5 download skipped"; fi

if [ "$CONVERT" = 1 ]; then say "2/5 convert"; python3 scripts/convert-dataset.py "${PATHS[@]}" || { say "  some conversions failed"; failed=1; }; fi

if [ "$UPLOAD" = 1 ]; then
  say "3/5 upload -> s3://$B"
  mkdir -p out
  aws --profile "$PROFILE" --endpoint-url "$EP" s3api list-objects-v2 --bucket "$B" --output json > out/v09-listing.json \
    || { echo "bucket listing failed" >&2; exit 1; }
  fail=0
  for k in "${!IDS[@]}"; do
    # publish ONLY the converted unit (corpus_lib.publish_filters): its .mzpeak, the raw it was made from and
    # the files its flags feed the converter — never a deposit archive, the other runs, READMEs or side files;
    # nothing for a tile that is not published (pwiz-examples)
    filters=$(python3 scripts/corpus_lib.py --publish "${PATHS[$k]}" --listing out/v09-listing.json) \
      || { echo "upload filters for ${IDS[$k]} failed" >&2; exit 1; }
    [ -n "$filters" ] || { say "  skip ${IDS[$k]} (nothing to publish)"; continue; }
    flt=(); while IFS= read -r a; do flt+=("$a"); done <<< "$filters"
    # sync --size-only: (re)upload a file only when its SIZE differs from the bucket copy
    aws --profile "$PROFILE" --endpoint-url "$EP" s3 sync "data/${TILES[$k]}/${IDS[$k]}" "s3://$B/${TILES[$k]}/${IDS[$k]}" \
      --size-only --exclude '*' "${flt[@]}" --only-show-errors && say "  synced ${IDS[$k]}" || { say "  UPLOAD FAIL ${IDS[$k]}"; fail=1; }
  done
  [ "$fail" = 0 ] || { echo "some uploads failed — catalogs and site not rebuilt" >&2; exit 1; }
else say "3/5 upload skipped"; fi

say "4/5 rebuild catalogs from YAML"; python3 scripts/build-catalogs.py || { echo "catalog rebuild failed" >&2; exit 1; }

if [ "$PUBLISH" = 1 ]; then say "5/5 publish site"; bash scripts/build-corpus-site.sh || failed=1
elif [ "$DRY" = 1 ]; then say "5/5 publish (dry-run)"; bash scripts/build-corpus-site.sh --dry-run || failed=1
else say "5/5 publish skipped"; fi
[ "$failed" = 0 ] || { say "=== update finished WITH FAILURES (see above) ==="; exit 1; }
say "=== update complete ==="
