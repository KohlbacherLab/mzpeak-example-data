---
slug: sdrf
title: Study Design Embedding
icon: 🧬
accent: #8250df
imaging: false
order: 4
---

Proteomics &amp; metabolomics studies with an SDRF sample annotation — one run per study, converted from mzML with the study SDRF embedded in the mzPeak.

<b>Provenance.</b> HUPO-PSI / bigbio community-curated SDRF annotations over PRIDE (PXD009465 · PXD011799 · PXD014145 · PXD020187) and MetaboLights (MTBLS1129) studies — label-free plus TMT 6/10/11-plex isobaric designs. Each dataset holds one run's mzML, its mzPeak (carrying the study SDRF verbatim as <code>sample_metadata/sdrf.tsv</code>) and the SDRF table; the study's other runs and its vendor RAW stay at the named accession.

## datasets

### MTBLS1129
MetaboLights MTBLS1129 · <b>label-free</b> metabolomics (Waters Xevo G2-XS; Cai et al. 2020) — clean SDRF↔mzML pair.

### MTBLS5358
MetaboLights MTBLS5358 · <b>label-free</b> GC-MS oral-cancer metabolomics — native <b>ISA-Tab</b> (i_/s_/a_; Wang et al. 2024).

### PXD009465
PRIDE PXD009465 · <b>TMT 6-plex</b> <i>Plasmodium falciparum</i> PfPK7 phosphoproteome (LTQ Orbitrap Velos; Pease et al. 2018).

### PXD009909
PRIDE PXD009909 · <b>label-free</b> mouse retina proteome (Orbitrap Fusion; Harman et al. 2018).

### PXD011799
PRIDE PXD011799 · <b>TMT 10-plex</b> melanoma B cells (Orbitrap Fusion Lumos; Griss et al. 2019) — the TMT channel-model fixture.

### PXD014145
PRIDE PXD014145 · <b>TMT 11-plex</b> KMT9 lung cancer (Q Exactive; Baumert et al. 2020).

### PXD020187
PRIDE PXD020187 · <b>label-free</b> decellularized umbilical artery (LTQ Orbitrap Elite; Mallis et al. 2020).
