#!/usr/bin/env bash
# sync-s3.sh — publish the corpus and refresh the browsable site. A dataset publishes what it CONVERTED:
#   1) per dataset of the published tiles (corpus_lib.PUBLISHED_TILES), an idempotent `aws s3 sync` of its
#      converted unit (corpus_lib.py --publish): the .mzpeak, the raw it was made from and the files its flags
#      feed the converter — never a deposit archive, the deposit's other runs, READMEs or side files. A bundle
#      the bucket already holds as <unit>.zip stays that zip. Not uploaded: a file whose size differs from its
#      descriptor's bytes, or an .mzpeak of another size than a newer bucket copy.
#   2) --prune: delete every object of the published tiles that no conversion uses (corpus_lib.py --stale over
#      a listing taken after the syncs). A dataset whose .mzpeak, raw (in full) or flag inputs are not all on
#      the bucket is HELD: nothing of it is deleted. The keys are recorded in docs/pruned/<UTC time>.tsv
#      before the first delete; afterwards the bucket must be the pre-prune listing minus exactly those keys,
#      with nothing stale left. Bucket versioning is OFF — a delete cannot be undone. The prune decides from
#      the descriptors and REMOVED.md, so it runs only when git has every one of them committed: a descriptor
#      cut short or half edited must not decide a delete (a dry run warns instead).
#   3) upload the published tiles' _catalog.md, rebuild index.html (+ subpages) from the LIVE listing into a
#      fresh directory and deploy it (push-index-stackit.sh).
#   Every step fails closed: a Python error, or a failed listing, sync or delete, stops the run before any
#   later step.
#
#   bash scripts/sync-s3.sh                      # sync + rebuild + deploy
#   bash scripts/sync-s3.sh --prune              # sync + delete what no conversion uses + rebuild + deploy
#   bash scripts/sync-s3.sh --dry-run [--prune]  # plan only: upload, delete and deploy nothing
#
# Env (defaults): ENDPOINT, BUCKET=v09, AWS_PROFILE=stackit, DRYRUN=0|1, OUTDIR=<fresh temp dir>.
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

EP="${ENDPOINT:-https://object.storage.eu01.onstackit.cloud}"
B="${BUCKET:-v09}"
PROFILE="${AWS_PROFILE:-stackit}"
DRYRUN="${DRYRUN:-0}"; PRUNE=0
for a in "$@"; do case "$a" in
  --dry-run) DRYRUN=1 ;; --prune) PRUNE=1 ;;
  *) echo "usage: sync-s3.sh [--dry-run] [--prune]" >&2; exit 2 ;;
esac; done
case "$DRYRUN" in 0|1) ;; *) echo "DRYRUN must be 0 or 1, not '$DRYRUN'" >&2; exit 2 ;; esac
AWS=(aws --profile "$PROFILE" --endpoint-url "$EP")
say(){ echo "[$(date +%H:%M:%S)] $*"; }
die(){ say "ERROR: $* — stopped here"; exit 1; }

if [ "$PRUNE" = 1 ]; then   # deletes are decided from the descriptors and REMOVED.md: only from committed ones
  st=$(git status --porcelain --untracked-files=all -- data REMOVED.md) || die "git status failed — --prune needs the corpus git checkout"
  dirty=$(printf '%s\n' "$st" | grep -E '(\.ya?ml|REMOVED\.md)"?$' || true)
  if [ -n "$dirty" ]; then
    printf '%s\n' "$dirty" | head -20
    msg="$(printf '%s\n' "$dirty" | wc -l | tr -d ' ') descriptor/REMOVED.md change(s) not committed (up to 20 listed above)"
    if [ "$DRYRUN" = 1 ]; then say "WARN: $msg — a real --prune refuses to run until they are"
    else die "$msg — commit them first, --prune decides its deletes from them"; fi
  fi
fi

command -v aws >/dev/null || { echo "ERROR: aws CLI not found (brew install awscli)" >&2; exit 1; }
mkdir -p out
L=out/v09-listing.json; DS=out/datasets.tsv; PEND=out/pending-uploads.tsv; STALE=out/stale.tsv
: > "$PEND"

# the bucket as it is before syncing: a bundle it already holds as <unit>.zip is published as that zip
"${AWS[@]}" s3api list-objects-v2 --bucket "$B" --output json > "$L" || die "bucket listing failed"
python3 scripts/corpus_lib.py --published > "$DS" || die "descriptor resolution failed"

quiet=(--only-show-errors); [ "$DRYRUN" = 1 ] && quiet=(--dryrun)   # a dry run prints its plan
n=0
while IFS=$'\t' read -r y t id; do
  filters=$(python3 scripts/corpus_lib.py --publish "$y" --listing "$L" </dev/null) || die "upload filters for $t/$id failed"
  [ -n "$filters" ] || continue                                      # converted nothing: nothing to publish
  flt=(); while IFS= read -r a; do flt+=("$a"); done <<< "$filters"
  # --size-only: compare SIZE, not mtime. Without it `aws s3 sync` re-uploads every archive whose
  # local mtime is newer than the bucket copy — and a corpus reconvert refreshes every mtime, so a
  # no-op sync re-sent all 62 archives (39 GB) of byte-identical data, taking an hour and giving a
  # network blip an hour-long window to kill the run before the site rebuild. update.sh already
  # syncs this way. An archive that changes content always changes size here (zstd frame + index).
  out=$("${AWS[@]}" s3 sync "data/$t/$id" "s3://$B/$t/$id" --size-only --exclude '*' "${flt[@]}" "${quiet[@]}" </dev/null 2>&1) \
    || { printf '%s\n' "$out"; die "sync of $t/$id failed"; }
  [ -z "$out" ] || printf '%s\n' "$out"
  if [ "$DRYRUN" = 1 ]; then
    printf '%s\n' "$out" | python3 scripts/corpus_lib.py --dryrun-uploads "$B" >> "$PEND" || die "reading the dry-run plan of $t/$id failed"
  fi
  n=$((n + 1))
done < "$DS"
[ "$n" -gt 0 ] || die "no dataset has anything to publish — is this the corpus checkout?"
say "synced $n dataset(s)"

if [ "$PRUNE" = 1 ]; then
  if [ "$DRYRUN" = 1 ]; then
    say "prune (dry run): planned from the listing above plus $(wc -l < "$PEND" | tr -d ' ') pending upload(s)"
  else
    "${AWS[@]}" s3api list-objects-v2 --bucket "$B" --output json > "$L" || die "bucket listing after the syncs failed"
  fi
  python3 scripts/corpus_lib.py --stale "$L" --pending "$PEND" > "$STALE" 2> out/stale-held.txt \
    || { cat out/stale-held.txt >&2; die "working out the stale objects failed"; }
  awk -F'\t' '$1 == "held" {print "  held: " $2 " — " $3; next} {print}' out/stale-held.txt
  held=$(grep -c '^held' out/stale-held.txt || true)
  k=$(wc -l < "$STALE" | tr -d ' '); mib=$(awk -F'\t' '{s += $1} END {printf "%.0f", s / 1048576}' "$STALE")
  if [ "$DRYRUN" = 1 ]; then
    awk -F'\t' -v b="$B" '{print "(dryrun) delete: s3://" b "/" $2}' "$STALE"
    say "prune: $k object(s), $mib MiB; $held dataset(s) held — dry run, nothing deleted"
  elif [ "$k" -gt 0 ]; then
    cp "$L" out/v09-listing.pre-prune.json || die "could not keep the pre-prune listing"
    mkdir -p docs/pruned; rec="docs/pruned/$(date -u +%Y%m%dT%H%M%SZ).tsv"
    { printf '# s3://%s — objects no conversion used, deleted by sync-s3.sh --prune (bucket versioning is off)\n# bytes\tkey\n' "$B"
      cat "$STALE"; } > "$rec" || die "could not write the deletion record $rec"
    say "prune: deleting $k object(s), $mib MiB — recorded in $rec"
    i=0
    while IFS=$'\t' read -r size key; do
      if ! "${AWS[@]}" s3 rm "s3://$B/$key" --only-show-errors </dev/null; then
        printf '# stopped after %d of %d deletes: s3 rm failed for %s\n' "$i" "$k" "$key" >> "$rec"
        die "delete of $key failed after $i of $k deletes ($rec says so); the live site still shows the bucket before the prune"
      fi
      i=$((i + 1))
    done < "$STALE"
    printf '# all %d deleted\n' "$k" >> "$rec"
    "${AWS[@]}" s3api list-objects-v2 --bucket "$B" --output json > "$L" || die "bucket listing after the prune failed"
    python3 scripts/corpus_lib.py --verify-prune out/v09-listing.pre-prune.json "$L" "$STALE" \
      || die "post-prune check: the bucket is not the pre-prune listing minus exactly the deleted keys (see above)"
    python3 scripts/corpus_lib.py --stale "$L" > "$STALE.after" 2>/dev/null || die "post-prune check failed"
    [ ! -s "$STALE.after" ] || die "post-prune check: $(wc -l < "$STALE.after" | tr -d ' ') stale object(s) remain ($STALE.after)"
    say "prune: done — nothing stale remains; $held dataset(s) held, their objects untouched"
  else
    say "prune: nothing to delete; $held dataset(s) held"
  fi
fi

if [ "$DRYRUN" = 0 ]; then
  tiles=$(python3 scripts/corpus_lib.py --published-tiles) || die "tile list failed"
  for t in $tiles; do
    [ -f "data/$t/_catalog.md" ] || continue
    "${AWS[@]}" s3 cp "data/$t/_catalog.md" "s3://$B/$t/_catalog.md" --content-type 'text/markdown; charset=utf-8' \
      --only-show-errors </dev/null || die "upload of $t/_catalog.md failed"
  done
fi
if [ -n "${OUTDIR:-}" ]; then site="$OUTDIR"
else site=$(mktemp -d "${TMPDIR:-/tmp}/mzpeak-site.XXXXXX") || die "could not create a site staging directory"; fi
[ -n "$site" ] || die "no site staging directory"
say "rebuild + deploy index.html from the live bucket (staging $site)"
DRYRUN="$DRYRUN" OUTDIR="$site" bash scripts/push-index-stackit.sh || die "site rebuild/deploy failed"
