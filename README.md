# GBIFlow: An interactive tool for reproducible biodiversity data extraction from GBIF

**GBIFlow** is an interactive, high-throughput Python tool designed for scientific biodiversity inventorying, territorial species occurrence metrics extraction, spatial coordinate retrieval, and custom data modeling via the Global Biodiversity Information Facility (GBIF) REST API.

Developed for researchers, taxonomists, biogeographers, and ecological niche modelers, GBIFlow bridges the gap between manual web queries and complex programming scripts. It offers both a **multilingual graphical user interface (GUI)** and a **command-line terminal workflow**, featuring live API validation, automatic multi-threaded batch processing, state checkpointing and resuming, secure credential persistence, modular CSV presets, automatic file chunking, unique output folder versioning, and automated academic citation generation.

---

## Key Features

- **Dual Execution Interfaces**:
  - **Desktop GUI Application (`GBIFlow_v1_0_app.py`)**: Fully interactive graphical interface built with Tkinter, featuring dynamic 8-language localization, light/dark themes, photo previews, and one-click execution.
  - **Terminal / Console & Cloud Workflow (`GBIFlow_v1_0_console.py` / `GBIFlow_v1_0.py`)**: Interactive command-line script for local terminal execution or cloud setup in Google Colab.
- **Multilingual Support (8 Languages)**: Real-time dynamic language switching across 8 languages (English, Spanish, German, Portuguese, French, Chinese, Japanese, and Hindi).
- **Color Theme Schemes**: Light, Dark, and System Default themes with high-contrast text tuning for custom entries and dark-mode console logs.
- **Live Species Photo Preview & Copyright Attribution**: High-resolution specimen photo preview fetched from iNaturalist API / GBIF Media API with explicit rights holder/author attribution (e.g. `📷 Pinus sylvestris \n (iNat - @user)` / `(GBIF - © Author)`).
- **Secure AppData Credential Persistence**: Credentials (GBIF username, Base64-encoded password, registered email, and output directory) are securely saved in system application directories (`%APPDATA%\GBIFlow\gbiflow_config.json` on Windows, `~/Library/Application Support/GBIFlow/` on macOS, `~/.config/GBIFlow/` on Linux) with instant auto-loading upon launch.
- **Live GBIF API Validation & Flexible Preset Menus**: All custom user inputs—including taxonomic names/keys, country ISO codes, and occurrence field columns—are validated in real time against GBIF REST API endpoints (`api.gbif.org/v1/`) before acceptance.
- **Modular Supplementary CSV Presets**:
  - **Preset 1 (SDM / MaxEnt)** *(Default)*: Tailored for Species Distribution & Ecological Niche Modeling (`speciesKey`, `species`, `decimalLatitude`, `decimalLongitude`, `coordinateUncertaintyInMeters`, `year`).
  - **Preset 2 (Collections & Spatial Audit)**: Designed for museum/herbaria curators and spatial data auditing (`gbifID`, `species`, `basisOfRecord`, `eventDate`, `countryCode`, `stateProvince`, `locality`, `decimalLatitude`, `decimalLongitude`, `datasetKey`).
  - **Preset 3 (Custom Output Builder)**: Build a custom CSV layout with user-defined, API-validated occurrence columns.
- **Unique Output Folder Versioning & Overwrite Protection**: Automatic non-destructive directory versioning (`_v2`, `_v3`, etc.) if previous execution data exists for the same taxon and region.
- **Automatic Matrix Chunking (50,000 Rows Limit)**: To prevent file corruption and guarantee instant compatibility with AI tools and LLMs (such as Gemini, Claude, ChatGPT, etc.), Google Sheets, and Excel, datasets exceeding 50,000 rows are automatically split into sequential files (`gbiflow_results_part1.csv`, `gbiflow_results_part2.csv`, etc.).
- **Parallel Batch Processing**: Multi-threaded extraction (`ThreadPoolExecutor`) with exponential backoff retry strategies to maximize throughput while avoiding rate-limiting.
- **Incremental Checkpoint Management**: Automatic state persistence (`gbiflow_checkpoint.json`). Interrupted sessions can be resumed from the exact point of stoppage without repeating API queries.
- **Google-Style Search Metrics & Summary**: Reports total species evaluated, total occurrences retrieved, and execution time in seconds (`Process completed successfully in X.XX seconds — N species, M occurrences`).
- **Academic Citation Compliance**: Automatically generates a `gbiflow_citation_metadata.txt` file containing execution parameters, active filters, and dynamic execution year for GBIF data attribution.

---

## Execution Modes

GBIFlow is available in three tailored formats depending on your technical setup:

### 1. Desktop Graphical User Interface (GUI — Recommended for Desktop)
Runs as an interactive desktop window with full language, theme, and filter controls:

```bash
python GBIFlow_v1_0_app.py
```

### 2. Standalone Desktop Executables (No Python Required)
For users who do not have Python installed on their personal computers:
1. Go to the **Releases** section of this repository.
2. Download the executable corresponding to your operating system:
   - **Windows**: Download `GBIFlow_v1.0_Windows.exe`
   - **macOS**: Download `GBIFlow_v1.0_macOS`
3. Double-click the downloaded file. Results will automatically save into your system's **Downloads** folder (`~/Downloads/GBIFlow_Output`).

### 3. Local Terminal / Console Script
Interactive terminal workflow for command-line users:

```bash
python GBIFlow_v1_0_console.py
```

### 4. Google Colab (Cloud Setup)
No local installation required. Open your Colab notebook and execute the cloud script:

```python
%run GBIFlow_v1_0.py
```

---

## Step-by-Step Workflow Architecture

```text
+-----------------------------------------------------------------------+
|                         0. ENVIRONMENT SETUP                          |
|    Detects OS / AppData -> Loads stored credentials & output directory|
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|                    1. NETWORK & AUTHENTICATION                        |
|   Prompt Username & Masked Password (*) -> Authenticate with GBIF API |
|   Save credentials securely to AppData (%APPDATA%\GBIFlow\)           |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|              2. INTERACTIVE MENUS & LIVE API VALIDATION               |
|  - Taxonomy (Pre-set or API-validated custom taxa e.g. Pinus)         |
|  - Geographic Region (Pre-set or API-validated ISO codes)             |
|  - Basis of Record (Single or Custom selection e.g. HUMAN_OBSERVATION)|
|  - Coordinates Filter (ALL / WITH_COORDINATES / WITHOUT_COORDINATES)  |
|  - Supplementary CSV (SDM Preset [Default] / Curator / Custom)        |
|  - Live Specimen Photo Preview & Copyright Attribution (iNat / GBIF)  |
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
|   Main Inventory CSV (`gbiflow_results.csv` or `_part1.csv`)           |
|   Supplementary CSV (`gbiflow_supplementary.csv` or `_part1.csv`)     |
|   Error Log | Citation Metadata TXT                                   |
|   Google-style summary: N species, M occurrences, X.XX seconds        |
+-----------------------------------------------------------------------+
```

---

## Output Data Structure & Presets

All output files are saved into the configured destination folder (`~/Downloads/GBIFlow_Output/Plantae_LatinAmerica`). If a folder with the same name already exists from a previous run, GBIFlow automatically creates a non-destructive versioned folder (`Plantae_LatinAmerica_v2`, `Plantae_LatinAmerica_v3`). Files exceeding 50,000 rows are automatically split into sequential parts (`_part1.csv`, `_part2.csv`, etc.).

### 1. Main Inventory Dataset (`gbiflow_results.csv`)

| Field Header | Description | Example |
| :--- | :--- | :--- |
| `speciesKey` | GBIF unique taxonomic identifier | `2877951` |
| `kingdom` | Taxonomic Kingdom | `Fungi` |
| `phylum` | Taxonomic Phylum | `Basidiomycota` |
| `class` | Taxonomic Class | `Agaricomycetes` |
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

### 2. Supplementary CSV Modules (`gbiflow_supplementary.csv`)

#### Preset 1: Species Distribution Modeling (SDM / MaxEnt) *(Default)*
| Field Header | Description |
| :--- | :--- |
| `speciesKey` | GBIF species key |
| `species` | Canonical species name |
| `decimalLatitude` | Latitude coordinate |
| `decimalLongitude` | Longitude coordinate |
| `coordinateUncertaintyInMeters` | Coordinate uncertainty radius |
| `year` | Event collection year |

#### Preset 2: Museum & Herbaria Curator Audit
| Field Header | Description |
| :--- | :--- |
| `gbifID` | GBIF occurrence record ID |
| `species` | Canonical species name |
| `basisOfRecord` | Specimen or record type |
| `eventDate` | Collection or observation date |
| `countryCode` | 2-letter ISO country code |
| `stateProvince` | Administrative state/province |
| `locality` | Textual locality description |
| `decimalLatitude` | Latitude coordinate |
| `decimalLongitude` | Longitude coordinate |
| `datasetKey` | Source dataset UUID |

#### Preset 3: Custom Column Builder
Select API-validated Darwin Core / GBIF occurrence properties (e.g., `elevation`, `recordedBy`, `catalogNumber`, `lifeStage`, `sex`).

### 3. Citation & Metadata Report (`gbiflow_citation_metadata.txt`)
Contains full execution parameters, active filters, custom selection lists, and the dynamic GBIF data citation string corresponding to the year of extraction.

```text
==============================================================================
GBIFlow v1.0 GUI - CITATION & METADATA
==============================================================================
Execution Date: 2026-11-29 10:15:00 UTC
Contact Email: [user_contact_email]

WORKFLOW PARAMETERS:
  - Taxonomic Group: Plantae
  - Surveyed Territory: Latin America & Caribbean
  - Basis of Record Filter: ALL
  - Coordinates Filter: ALL
  - Total Unique Species Inventory: 14250
  - Maximum Rows Per CSV File: 50000 (Auto-partitioning active)

LICENSE & USE TERMS:
  - License: MIT License

HOW TO CITE THIS WORKFLOW & METHODOLOGY:
  Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]

RECOMMENDED GBIF DATA CITATION STANDARD:
  GBIF.org (2026), GBIF Occurrence API Download.
==============================================================================
```

---

## Scientific Reproducibility

GBIFlow can save a lightweight JSON certificate that records the extraction method and the SHA-256 hash of every scientific CSV, including supplementary and split files. It records the GBIFlow edition, version and source or executable fingerprint, the Git commit when available, the effective GBIF parameters, the citation information, and any extraction errors. A certificate contains no credentials or GBIF response bodies.

1. **Generate a certificate.** In the desktop app, leave **Generate reproducibility certificate** checked in **Execution & Console** and run an extraction. In the console, select **New extraction** and accept the certificate prompt. The file is saved as `gbiflow_reproducibility_certificate.json` in the results folder.
2. **Repeat the extraction.** In the desktop app, click **Load certificate**. In the console, select **Load certificate and repeat extraction** and enter its path. Review the original extraction summary and confirm. GBIFlow uses the original taxon keys and effective filters with your own GBIF credentials. The new results go into a separate verification folder.
3. **Review verification.** The new folder contains `gbiflow_reproducibility_verification.json`. It lists original and new hashes and identifies changed, missing, and unexpected files. The certificate option controls whether the desktop app also saves a new certificate during verification.

| Verification status | Meaning |
|---|---|
| `EXACT_MATCH` | Every expected scientific CSV matches byte for byte and there are no additional scientific CSVs. |
| `MISMATCH` | Both extractions completed, and at least one scientific CSV changed, is missing, or is unexpected. |
| `INCOMPLETE` | The original or repeated extraction is incomplete. An unverified resume, failed query, or incomplete output prevents an exact-match verdict. |
| `INCOMPATIBLE_VERSION` | The schema, GBIFlow version, edition, or extraction method is unsupported by the running edition. |
| `INVALID_CERTIFICATE` | The JSON or its required metadata is invalid or inconsistent. |

Use the same edition to verify a certificate. The GUI derives first and last years from GBIF year facets using the original reference year. The console uses separate count and sorted occurrence queries. The supplementary export in both editions requests georeferenced occurrences in pages of 300, up to 3,000 records per species. The occurrence total sums the per-species occurrence counts from the main table, and the supplementary row total counts the records actually exported.

GBIF is a dynamic data source. The certificate lets you repeat the methodology and check the new outputs. It cannot retrieve historical records that GBIF has since changed or removed. SHA-256 verifies that files are identical to the ones described by the certificate. It establishes neither authenticity nor scientific validity. For publications, **keep the original CSVs alongside the certificate** and follow GBIF's data citation guidance. [GBIF citation guidelines](https://www.gbif.org/citation-guidelines)

See the [synthetic example certificate](examples/gbiflow_reproducibility_certificate_sample.json). Its hashes describe simulated data, so a live GBIF verification can differ. The automated tests use simulated responses and run with `python3 -m unittest discover -s tests -v`.

---

## Automated CI/CD (GitHub Actions)

This repository includes a GitHub Actions workflow (`.github/workflows/build-executables.yml`) that automatically compiles standalone executables for **Windows** (`.exe`) and **macOS** (native binary) on every release or main branch commit.

If you fork or clone this repository, executables will build automatically in the **Actions** tab of your GitHub project.

---

## Citation & Academic Reference

When using data or methodology generated by **GBIFlow** in scientific publications, please cite both the workflow methodology and the GBIF data provider according to GBIF data policies:

### 1. Workflow Methodology Citation
> **Romano, G.M. & Suárez-Fontanella, D.** (2026). *GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction*. Journal X(X): xx-xx. DOI: [Pending]

### 2. GBIF Data Citation Policy
> **GBIF.org** (2026). *GBIF Occurrence API Download*. (Accessed using GBIFlow v1.0).

---

## License

This project is licensed under the **MIT License**.

---

## Disclaimer

**GBIFlow** is an independent, community-developed open-source workflow and is not officially affiliated with, maintained by, or endorsed by the Global Biodiversity Information Facility (GBIF) Secretariat.
