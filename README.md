# GBIFlow v1.0: Interactive & Reproducible Biodiversity Data Extraction Workflow

**GBIFlow** is an interactive, high-throughput Python workflow designed for scientific biodiversity inventorying, territorial species occurrence metrics extraction, and spatial coordinate retrieval via the Global Biodiversity Information Facility (GBIF) REST API.

Developed for researchers, taxonomists, and biogeographers, GBIFlow bridges the gap between manual web queries and complex programming scripts. It offers a fully guided terminal interface with automatic multi-threaded batch processing, state checkpointing and resuming, secure credential handling, and automated academic citation generation.

---

## Key Features

- **Multi-Platform Support**: Run seamlessly in **Google Colab**, as a **standalone desktop executable** (Windows `.exe` and macOS native binary), or directly via local Python.
- **Secure Authentication & Header Compliance**: Masked password entry (`*` characters) and automatic GBIF User-Agent header formatting complying strictly with GBIF API usage policies.
- **Guided Interactive Menus**: Step-by-step selection of taxonomic kingdoms or custom `taxonKey` values, geographic regions (or custom ISO codes), Basis of Record filters, dataset keys, and coordinate presence filters.
- **Parallel Batch Processing**: Multi-threaded extraction (`ThreadPoolExecutor`) with exponential backoff retry strategies to maximize throughput while avoiding rate-limiting.
- **Incremental Checkpoint Management**: Automatic state persistence (`gbiflow_checkpoint.json`). Interrupted sessions can be resumed from the exact point of stoppage without repeating API queries.
- **Dual Output Datasets**: Generates a main species inventory dataset with full taxonomic hierarchies and temporal metrics, plus an optional spatial occurrence coordinates dataset (`.csv`) for GIS mapping.
- **Academic Citation Compliance**: Automatically generates a `gbiflow_citation_metadata.txt` file containing the execution timestamp, dynamic execution year for GBIF data attribution, and methodology references.

---

## Execution Modes

GBIFlow is available in three tailored formats depending on your technical setup:

### 1. Google Colab (Cloud Execution — Recommended for No-Install Setup)
No local installation required. Open your Colab notebook and execute the cloud script:

```python
%run GBIFlow_v1.0.py
```

### 2. Standalone Desktop Executables (No Python Required)
For users who do not have Python installed on their personal computers:
1. Go to the Releases section of this repository.
2. Download the version corresponding to your operating system:
   - **Windows**: Download `GBIFlow_v1.0_Windows.exe`
   - **macOS**: Download `GBIFlow_v1.0_macOS`
3. Double-click the downloaded file. Results will automatically save into your system's **Downloads** folder (`~/Downloads/GBIFlow_Output`).

### 3. Local Python Execution
Clone the repository and run the desktop script directly:

```bash
python GBIFlow_v1.0_desktop.py
```

---

## Step-by-Step Workflow Architecture

```text
+-----------------------------------------------------------------------+
|                         0. ENVIRONMENT SETUP                          |
|    Detects OS / Colab -> Configures default output folder (Downloads)   |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                    1. NETWORK & AUTHENTICATION                        |
|   Prompt Username & Masked Password (*) -> Authenticate with GBIF API |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                    2. INTERACTIVE SELECTION MENUS                     |
|   Taxonomy | Geographic Region | Basis of Record | Dataset | Coordinates|
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                   3. SPECIES INVENTORY EXTRACTION                     |
|      Fetch unique speciesKey inventory via GBIF Facet API (limit 50k) |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|             4. PARALLEL PROCESSING & CHECKPOINT MANAGEMENT            |
|   Multi-threaded batch evaluation -> Save state incrementally (.json) |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                         5. OUTPUT GENERATION                          |
|   Results CSV | Coordinates CSV | Error Log | Citation Metadata TXT  |
+-----------------------------------------------------------------------+
```

---

## Output Data Structure

All output files are saved into the configured destination folder (`./gbif_output` or `~/Downloads/GBIFlow_Output/`).

### 1. Main Inventory Dataset (`gbiflow_results.csv`)

| Field Header | Description | Example |
| :--- | :--- | :--- |
| `speciesKey` | GBIF unique taxonomic identifier | `2877951` |
| `kingdom` | Taxonomic Kingdom | `Plantae` |
| `phylum` | Taxonomic Phylum | `Tracheophyta` |
| `class` | Taxonomic Class | `Magnoliopsida` |
| `order` | Taxonomic Order | `Boletales` |
| `family` | Taxonomic Family | `Boletaceae` |
| `genus` | Taxonomic Genus | `Boletus` |
| `species` | Canonical species binomial name | `Boletus edulis` |
| `scientificNameAuthorship` | Taxonomic authorship attribution | `Bull.` |
| `surveyed_territory` | Selected geographic region or ISO codes | `Europe` |
| `basis_of_record` | Applied record type filter | `PRESERVED_SPECIMEN` |
| `coordinates_filter` | Coordinate presence setting | `WITH_COORDINATES_ONLY` |
| `total_territory_occurrences` | Total occurrences recorded in region | `14250` |
| `first_year_recorded` | Earliest recorded occurrence year | `1882` |
| `last_year_recorded` | Most recent recorded occurrence year | `2025` |

### 2. Spatial Mapping Coordinates (`gbiflow_results_coordinates.csv`)
*(Generated when option 2.5 is set to YES)*

| Field Header | Description | Example |
| :--- | :--- | :--- |
| `species` | Canonical species binomial name | `Boletus edulis` |
| `latitude` | Decimal latitude coordinate | `40.4168` |
| `longitude` | Decimal longitude coordinate | `-3.7038` |

### 3. Citation & Metadata Report (`gbiflow_citation_metadata.txt`)
Contains full execution parameters and the dynamic GBIF data citation string corresponding to the year of extraction.

```text
==============================================================================
GBIFlow v1.0 - CITATION & METADATA
==============================================================================
Execution Date: 2026-11-17 10:00:00 UTC
Contact Email: [user_contact_email]

WORKFLOW PARAMETERS:
  - Taxonomic Group: Fungi (taxonKey=5)
  - Surveyed Territory: Europe
  - Basis of Record Filter: PRESERVED_SPECIMEN
  - Coordinates Filter: WITH_COORDINATES_ONLY
  - Total Unique Species Inventory: 4820

HOW TO CITE THIS WORKFLOW & METHODOLOGY:
  Romano, G.M. & Perez Gorjon, S. 2026. GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:

RECOMMENDED GBIF DATA CITATION STANDARD:
  GBIF.org (2026), GBIF Occurrence API Download.
==============================================================================
```

---

## Automated CI/CD (GitHub Actions)

This repository includes a GitHub Actions workflow (`.github/workflows/build-desktop-executables.yml`) that automatically compiles standalone executables for **Windows** (`.exe`) and **macOS** (native binary) on every release or main branch commit.

If you fork or clone this repository, executables will build automatically in the **Actions** tab of your GitHub project.

---

## Citation & Academic Reference

When using data or methodology generated by **GBIFlow** in scientific publications, please cite both the workflow methodology and the GBIF data provider according to GBIF data policies:

### 1. Workflow Methodology Citation
> **Romano, G.M. & Perez Gorjon, S.** (2026). *GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction*. Journal X(X): xx-xx. DOI: [Pending]

### 2. GBIF Data Citation Policy
> **GBIF.org** (2026). *GBIF Occurrence API Download*. (Accessed using GBIFlow v1.0).

---

## License

This project is licensed under the **MIT License**.
