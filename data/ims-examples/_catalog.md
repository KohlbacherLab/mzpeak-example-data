---
slug: tof-ims
title: TOF/IMS
icon: 🌀
accent: #0e7490
imaging: false
order: 2
---

Data with gridded representation of TOF and/or IMS data.

<b>Provenance.</b> Two families share this grid structure. <b>Ion mobility</b> — openly published runs across the major IMS technologies: Agilent 6560 drift-tube (DTIMS), Bruker timsTOF trapped-ion mobility (PASEF), and further PRIDE deposits, converted to mzPeak with the mobility axis preserved per spectrum/peak. <b>SCIEX TOF grid-profile</b> — TripleTOF / ZenoTOF runs (SWATH/DIA and MRM-HR) read with the native SCIEX reader, which recovers each run's flight-time grid from the vendor calibration, from PRIDE (PXD071869 · PXD011326) and MassIVE (MSV000090684 · MSV000093587 · MSV000095995). Each dataset names its accession and source.

## datasets

### agilent-6560-dtims-imqtof
Agilent 6560 IM-QTOF — <b>drift-tube</b> ion mobility (DTIMS) of a CE-MS standard mix; the tile's DTIMS reference, 0.3 MB mzPeak. Zenodo 18481720.

### PXD052561
Waters SELECT SERIES <b>Cyclic IMS</b> (+ Xevo G2-XS ToF) — <b>top-down</b> proteoform analysis of forest cobra (<i>Naja melanoleuca</i>) venom with ECD/CID fragmentation. Read natively through MassLynx; the tile's cyclic-ion-mobility reference. PRIDE PXD052561.

### PXD059079
Bruker <b>timsTOF HT</b> (TIMS/PASEF) with a companion Orbitrap Ascend <b>FAIMS</b> run — <b>single-cell</b> DIA proteomics of drug-resistant prostate-cancer cells (<i>Homo sapiens</i>). One representative timsTOF run of the 27 in the 19.7 GB deposit is published, with its vendor <code>.d</code>. PRIDE PXD059079.

### PXD076703
Bruker <b>timsTOF HT</b> (TIMS/PASEF) — DIA <b>affinity purification</b> (anti-FLAG co-IP) of FLAG-HA-tagged FAM98A/B/C from human HEK Flp-In T-REx 293 cells. The largest archive in this tile. PRIDE PXD076703.

### PXD077098
Waters <b>Synapt</b> — travelling-wave ion mobility (TWIMS), DIA proteomics of the maize (<i>Zea mays</i>) seed-borne microbiome under DNA hypomethylation. Since 0.11.3 the mzPeak stores every drift bin of every scan as an ion-mobility frame with its zero flanks (the 2.0 GB archive of earlier releases held drift-summed scans). PRIDE PXD077098.

### PXD078573
Bruker <b>timsTOF SCP</b> (TIMS/PASEF) — <b>chemical cross-linking MS</b> (XL-MS) resolving the U1 snRNP–RNA-polymerase-II interaction via Prp40 in <i>Saccharomyces cerevisiae</i>. PRIDE PXD078573.

### PXD079072
Thermo Orbitrap Fusion Lumos with a <b>FAIMS</b> interface — field-asymmetric ion mobility, bottom-up LC-MS/MS of hemimethylated-CG-guided histone ubiquitylation in <i>Xenopus laevis</i>. PRIDE PXD079072.

### PXD079300
Bruker <b>timsTOF Pro</b> (TIMS/PASEF) — DIA and DDA proteomics of boar (<i>Sus scrofa domesticus</i>) seminal-plasma <b>extracellular vesicles</b>. PRIDE PXD079300.

### PXD079445
Thermo Orbitrap Exploris 480 with a <b>FAIMS</b> interface (compensation-voltage stepping) — DIA proteomics of <b>extracellular vesicles</b> from primary-tumour, recurrence and metastasis sarcoma patient-derived cultures (<i>Homo sapiens</i>). PRIDE PXD079445.
