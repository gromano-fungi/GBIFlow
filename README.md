# GBIFlow v1.0: Interactive & Reproducible Biodiversity Data Extraction Workflow

**GBIFlow** is an interactive, high-throughput Python workflow designed for scientific biodiversity inventorying, territorial species occurrence metrics extraction, spatial coordinate retrieval, and custom data modeling via the Global Biodiversity Information Facility (GBIF) REST API.

Developed for researchers, taxonomists, biogeographers, and ecological niche modelers, GBIFlow bridges the gap between manual web queries and complex programming scripts. It offers a fully guided terminal interface with live API validation, automatic multi-threaded batch processing, state checkpointing and resuming, secure credential handling, modular CSV presets, automatic file chunking, and automated academic citation generation.

---

## Key Features

- **Multi-Platform Support**: Run seamlessly in **Google Colab**, as a **standalone desktop executable** (Windows `.exe` and macOS native binary), or directly via local Python.
- **Secure Authentication & Header Compliance**: Masked password entry (`*` characters) and automatic GBIF User-Agent header formatting complying strictly with GBIF API usage policies.
- **Live GBIF API Validation for Custom Fields**: All custom user inputs—including taxonomic names/keys, country ISO codes, dataset UUIDs (`datasetKey`), and occurrence field columns—are validated in real time against GBIF REST API endpoints (`api.gbif.org/v1/`) before acceptance.
- **Accumulative Multi-Selection (Up to 10 Custom Values)**: Users can accumulate up to 10 validated custom values per field (e.g. 10 datasets, 10 taxa, 10 countries, or 10 custom CSV columns) with automatic limit notifications (`[INFO] Maximum limit of 10 custom values reached.`).
- **Modular Supplementary CSV Presets**:
  - **Preset 1 (SDM / MaxEnt)**: Tailored for Species Distribution & Ecological Niche Modeling (`speciesKey`, `species`, `decimalLatitude`, `decimalLongitude`, `coordinateUncertaintyInMeters`, `year`).
  - **Preset 2 (Collections & Spatial Audit)**: Designed for museum/herbaria curators and spatial data auditing (`gbifID`, `species`, `basisOfRecord`, `eventDate`, `countryCode`, `stateProvince`, `locality`, `decimalLatitude`, `decimalLongitude`, `datasetKey`).
  - **Preset 3 (Custom Output Builder)**: Build a custom CSV layout with up to 10 user-defined, API-validated occurrence columns.
- **Automatic Matrix Chunking (50,000 Rows Limit)**: To prevent file corruption and guarantee instant compatibility with AI tools and LLMs (such as Gemini, Claude, ChatGPT, etc.), Google Sheets, and Excel, datasets exceeding 50,000 rows are automatically split into sequential files (`gbiflow_results_part1.csv`, `gbiflow_results_part2.csv`, etc.).
- **Parallel Batch Processing**: Multi-threaded extraction (`ThreadPoolExecutor`) with exponential backoff retry strategies to maximize throughput while avoiding rate-limiting.
- **Incremental Checkpoint Management**: Automatic state persistence (`gbiflow_checkpoint.json`). Interrupted sessions can be resumed from the exact point of stoppage without repeating API queries.
- **Academic Citation Compliance**: Automatically generates a `gbiflow_citation_metadata.txt` file containing execution parameters, dynamic execution year for GBIF data attribution, and methodology references.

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
1. Go to the **Releases** section of this repository.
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
|    Detects OS / Colab -> Configures default output folder (Downloads) |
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
|              2. INTERACTIVE MENUS & LIVE API VALIDATION               |
|  - Taxonomy (Pre-set or up to 10 API-validated custom taxa)           |
|  - Geographic Region (Pre-set or up to 10 API-validated ISO codes)    |
|  - Basis of Record (Single or Custom selection)                       |
|  - Dataset Key (ALL or up to 10 API-validated datasetKey UUIDs)       |
|  - Coordinates Filter (ALL / WITH_COORDINATES / WITHOUT_COORDINATES)  |
|  - Supplementary CSV (SDM Preset / Curator Preset / Custom Columns)   |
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
|   Main Inventory CSV(s) [Part 1, 2...] (50k rows chunking)            |
|   Supplementary CSV(s) [SDM / Curator / Custom] (50k rows chunking)   |
|   Error Log | Citation Metadata TXT                                   |
+-----------------------------------------------------------------------+
```

---

## Output Data Structure & Presets

All output files are saved into the configured destination folder (`./gbif_output` or `~/Downloads/GBIFlow_Output/`). Files exceeding 50,000 rows are automatically split into sequential parts (`_part1.csv`, `_part2.csv`, etc.).

### 1. Main Inventory Dataset (`gbiflow_results_part1.csv`)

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

### 2. Supplementary CSV Modules (`gbiflow_results_supplementary_part1.csv`)

#### Preset 1: Species Distribution Modeling (SDM / MaxEnt)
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
Select up to 10 API-validated Darwin Core / GBIF occurrence properties (e.g., `elevation`, `recordedBy`, `catalogNumber`, `lifeStage`, `sex`).

### 3. Citation & Metadata Report (`gbiflow_citation_metadata.txt`)
Contains full execution parameters, active filters, custom selection lists, and the dynamic GBIF data citation string corresponding to the year of extraction.

```text
==============================================================================
GBIFlow v1.0 - CITATION & METADATA
==============================================================================
Execution Date: 2026-11-17 13:25:00 UTC
Contact Email: [user_contact_email]

WORKFLOW PARAMETERS:
  - Taxonomic Group: Fungi
  - Surveyed Territory: Europe
  - Basis of Record Filter: PRESERVED_SPECIMEN
  - Coordinates Filter: WITH_COORDINATES_ONLY
  - Supplementary CSV Preset: SDM (Species Distribution Modeling)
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


---

## Disclaimer

**GBIFlow** is an independent, community-developed open-source workflow and is not officially affiliated with, maintained by, or endorsed by the Global Biodiversity Information Facility (GBIF) Secretariat.
