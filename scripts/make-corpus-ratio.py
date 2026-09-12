#!/usr/bin/env python3
"""Render the corpus compression figure `corpus-ratios.png` from `<outdir>/ratios.tsv`.

Reduced to the mzPeak bar only: one horizontal bar per dataset family, each showing how small the
mzPeak is relative to the ORIGINAL input file it was made from (vendor RAW if the family ships raw,
else the source mzML — so SDRF, which is mzML-sourced, is measured against its mzML). Bars are drawn
separately, stacked top-to-bottom, smallest (best) first, with one dot per dataset and the family
mean labelled; the dashed 100% line is the original file.  pwiz (no size baseline) is excluded.

Prints the caption stats so the marketing captions can be kept in sync.
Usage:  python3 scripts/make-corpus-ratio.py <outdir>          # writes <outdir>/corpus-ratios.png
No-op (rc 0) if matplotlib is missing or ratios.tsv is absent, so it never breaks a deploy.
"""
import sys, os, csv

CLAMP = 130.0
PLOT_MIN_B = 50 * 1024 * 1024
MODE_MISMATCH = {"bruker-timstof-pro", "sciex-zenotof-7600"}   # keep in sync with make-ratio-plots.py
TITLE = {"general-ms": "General MS", "imaging": "Imaging (MSI)", "ims": "Ion mobility",
         "tof-grid": "TOF grid", "sdrf": "Study-design (SDRF)"}
ACCENT = {"general-ms": "#1558d6", "imaging": "#1a7f37", "ims": "#0a7ea4",
          "tof-grid": "#bc4c00", "sdrf": "#8250df"}
ORDER = ["general-ms", "imaging", "ims", "tof-grid", "sdrf"]   # fallback order; actual order is by mean


def main(outdir):
    tsv = os.path.join(outdir, "ratios.tsv")
    if not os.path.exists(tsv):
        print(f"make-corpus-ratio: no {tsv} — nothing to do"); return 0
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except Exception as e:                                            # noqa: BLE001
        print(f"make-corpus-ratio: matplotlib/numpy unavailable ({e}) — skipping"); return 0

    cat = {}
    total = 0
    for r in csv.DictReader(open(tsv), delimiter="\t"):
        total += 1
        slug = r["category_slug"]
        if slug not in TITLE or r["dataset"] in MODE_MISMATCH:
            continue
        raw, mzml, mzp = int(r["raw_b"]), int(r["mzml_b"]), int(r["mzpeak_b"])
        inp = raw if raw > 0 else mzml                     # ORIGINAL input the mzPeak was made from
        if inp > PLOT_MIN_B and mzp > 0:
            cat.setdefault(slug, []).append(100.0 * mzp / inp)
    if not cat:
        print("make-corpus-ratio: no qualifying datasets — no figure"); return 0

    rows = sorted(cat.items(), key=lambda kv: np.mean(kv[1]))          # best (smallest) first
    means = {s: float(np.mean(v)) for s, v in rows}
    meds = {s: float(np.median(v)) for s, v in rows}
    allv = [x for _, v in rows for x in v]
    a_mean, a_med, a_n = float(np.mean(allv)), float(np.median(allv)), len(allv)

    plt.style.use("ggplot"); plt.rcParams["font.family"] = "DejaVu Sans"
    fig, ax = plt.subplots(figsize=(9.6, 5.4))
    ys = list(range(len(rows)))[::-1]                                  # top row = first (best)
    for y, (slug, vals) in zip(ys, rows):
        c = ACCENT.get(slug, "#666666")
        ax.barh([y], [means[slug]], height=0.62, color=c, alpha=0.32, edgecolor=c, linewidth=1.2, zorder=2)
        xs = [min(v, CLAMP) for v in vals]
        jit = np.random.RandomState(0).uniform(-0.16, 0.16, size=len(xs))
        ax.scatter(xs, np.full(len(xs), y) + jit, s=34, color=c, edgecolor="black",
                   linewidth=0.5, alpha=0.9, zorder=4)
        ax.annotate(f"{means[slug]:.0f}%", (means[slug], y), xytext=(5, 0),
                    textcoords="offset points", ha="left", va="center",
                    fontsize=11, fontweight="bold", color=c)
        ax.text(CLAMP + 4, y, f"median {meds[slug]:.0f}%  ·  n={len(vals)}",
                ha="left", va="center", fontsize=9.5, color="#555555")     # clear right-hand column

    ax.axvline(100.0, ls="--", lw=1.0, color="grey", zorder=1)
    ax.set_yticks(ys)
    ax.set_yticklabels([TITLE[s] for s, _ in rows], fontsize=12)
    ax.set_xlim(0, CLAMP + 40)
    ax.set_xlabel("mzPeak size as % of the original file  (lower = better; dashed = original)", fontsize=11)
    ax.set_title(f"mzPeak compression by dataset family  (n={a_n} datasets, mean {a_mean:.0f}%)",
                 fontsize=14, fontweight="bold")
    fig.text(0.5, 0.028,
             "one dot per dataset · bar = family mean · original = vendor RAW where available, else the source mzML (SDRF)",
             ha="center", fontsize=9.5, color="#555555")
    fig.subplots_adjust(left=0.19, right=0.975, top=0.9, bottom=0.135)
    out = os.path.join(outdir, "corpus-ratios.png")
    fig.savefig(out, dpi=150); plt.close(fig)
    print(f"make-corpus-ratio: wrote {out}")
    print("CAPTION overall n=%d mean=%.0f%% median=%.0f%% | %s" %
          (a_n, a_mean, a_med, ", ".join(f"{TITLE[s]} {means[s]:.0f}%" for s, _ in rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
