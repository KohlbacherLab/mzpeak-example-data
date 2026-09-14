---
slug: tof-grid
title: TOF Grid-Profile
icon: 📏
accent: #137775
imaging: false
order: 5
---

SCIEX time-of-flight runs (TripleTOF / ZenoTOF, SWATH/DIA and MRM-HR) read with the native SCIEX reader, which recovers each run's flight-time grid from the vendor calibration — the corpus behind mzPeak's grid encoding.

<b>Provenance.</b> SCIEX QTOF runs in SWATH/DIA (grid/window) and MRM-HR mode, the 2-D <i>m/z</i> × scan structure the grid encoding targets, from PRIDE (PXD071869 · PXD011326) and MassIVE (MSV000090684 · MSV000093587 · MSV000095995). Each dataset holds one run's vendor <code>.wiff</code> (with its <code>.wiff.scan</code>/<code>.wiff2</code>) and its mzPeak, and names its accession; all are openly licensed public deposits.

## datasets

### MSV000090684
SCIEX <b>TripleTOF 6600</b> — SWATH/DIA <b>BioID</b> proximity-labelling map of nuclear bodies in human cells (Dyakov et al. 2023); one run of a 334-sample deposit. Filename records the instrument (<code>TOF6600</code>). MassIVE MSV000090684.

### MSV000093587
SCIEX QTOF (model not stated in the deposit) — SWATH/DIA lung proteome of CD-1 mouse offspring after developmental <b>PFAS</b> exposure (PFOS/PFOA/PFHxS mixture). MassIVE MSV000093587.

### MSV000095995
SCIEX <b>ZenoTOF 7600</b> — <b>top-down</b> proteomics platform with electron-activated dissociation (EAD), reduced RNase B measured in MRM-HR; the native SCIEX reader recovers the uniform-<i>m/z</i> flight-time grid. MassIVE MSV000095995.

### PXD011326
SCIEX <b>TripleTOF 6600</b> — SWATH/DIA proteomics of an <b>iPSC model of early-onset Parkinson's disease</b> (<i>Homo sapiens</i>). Filename records the instrument (<code>SWATH_6600</code>). PRIDE PXD011326.

### PXD071869
SCIEX <b>ZenoTOF 7600</b> — SWATH/DIA benchmarking of biomanufacturing pipelines in <i>Halomonas bluephagenesis</i> and <i>E. coli</i>; the study compares five DIA platforms and this is its SCIEX arm. PRIDE PXD071869.
