import os
import sys
import json
import csv
import re
import time
import hashlib
import threading
import queue
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# ==============================================================================
# SCRIPT METADATA & GBIF CONSTANTS
# ==============================================================================
GBIF_DOMAIN = 'api.gbif.org'
GBIF_BASE_URL = 'https://' + GBIF_DOMAIN + '/v1/'
OCCURRENCE_SEARCH_URL = GBIF_BASE_URL + 'occurrence/search'
SPECIES_INFO_URL = GBIF_BASE_URL + 'species/'
NODE_COUNTRY_URL = GBIF_BASE_URL + 'node/country/'
DATASET_INFO_URL = GBIF_BASE_URL + 'dataset/'

MAX_ROWS_PER_FILE = 50000

KNOWN_GBIF_FIELDS = {
    'gbifid': 'gbifID', 'datasetkey': 'datasetKey', 'occurrenceid': 'occurrenceID',
    'kingdom': 'kingdom', 'phylum': 'phylum', 'class': 'class', 'order': 'order',
    'family': 'family', 'genus': 'genus', 'species': 'species',
    'scientificname': 'scientificName', 'scientificnameauthorship': 'scientificNameAuthorship',
    'taxonrank': 'taxonRank', 'decimallatitude': 'decimalLatitude',
    'decimallongitude': 'decimalLongitude', 'coordinateuncertaintyinmeters': 'coordinateUncertaintyInMeters',
    'elevation': 'elevation', 'elevationaccuracy': 'elevationAccuracy', 'depth': 'depth',
    'depthaccuracy': 'depthAccuracy', 'eventdate': 'eventDate', 'year': 'year',
    'month': 'month', 'day': 'day', 'eventtime': 'eventTime', 'countrycode': 'countryCode',
    'country': 'country', 'stateprovince': 'stateProvince', 'locality': 'locality',
    'waterbody': 'waterBody', 'continent': 'continent', 'basisofrecord': 'basisOfRecord',
    'individualcount': 'individualCount', 'recordedby': 'recordedBy', 'identifiedby': 'identifiedBy',
    'license': 'license', 'rightsholder': 'rightsHolder', 'institutioncode': 'institutionCode',
    'collectioncode': 'collectionCode', 'catalognumber': 'catalogNumber', 'recordnumber': 'recordNumber',
    'habitat': 'habitat', 'lifestage': 'lifeStage', 'sex': 'sex',
    'establishmentmeans': 'establishmentMeans', 'degreeofestablishment': 'degreeOfEstablishment',
    'pathway': 'pathway', 'typestatus': 'typeStatus', 'preparations': 'preparations',
    'disposition': 'disposition', 'associatedsequences': 'associatedSequences', 'issue': 'issue'
}

TAXON_PRESETS = {
    'Animalia': (['1'], 'Animalia'),
    'Archaea': (['2'], 'Archaea'),
    'Bacteria': (['3'], 'Bacteria'),
    'Chromista': (['4'], 'Chromista'),
    'Fungi': (['5'], 'Fungi'),
    'Plantae': (['6'], 'Plantae'),
    'Viruses': (['7'], 'Viruses')
}

REGION_PRESETS = {
    'África': ('Africa', ['AO', 'BF', 'BI', 'BJ', 'BW', 'CD', 'CF', 'CG', 'CI', 'CM', 'CV', 'DJ', 'DZ', 'EG', 'ER', 'ET', 'GA', 'GH', 'GM', 'GN', 'GQ', 'GW', 'KE', 'KM', 'LR', 'LS', 'LY', 'MA', 'MG', 'ML', 'MR', 'MU', 'MW', 'MZ', 'NA', 'NE', 'NG', 'RW', 'SC', 'SD', 'SL', 'SN', 'SO', 'SS', 'ST', 'SZ', 'TD', 'TG', 'TN', 'TZ', 'UG', 'ZA', 'ZM', 'ZW']),
    'Asia': ('Asia', ['AF', 'AM', 'AZ', 'BD', 'BH', 'BN', 'BT', 'CN', 'CY', 'GE', 'ID', 'IL', 'IN', 'IQ', 'IR', 'JO', 'JP', 'KG', 'KH', 'KP', 'KR', 'KW', 'KZ', 'LA', 'LB', 'LK', 'MM', 'MN', 'MY', 'NP', 'OM', 'PH', 'PK', 'PS', 'QA', 'SA', 'SG', 'SY', 'TH', 'TJ', 'TL', 'TM', 'TW', 'UZ', 'VN', 'YE']),
    'Europa': ('Europe', ['AD', 'AL', 'AT', 'BA', 'BE', 'BG', 'BY', 'CH', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GB', 'GR', 'HR', 'HU', 'IE', 'IS', 'IT', 'LI', 'LT', 'LU', 'LV', 'MC', 'MD', 'ME', 'MK', 'MT', 'NL', 'NO', 'PL', 'PT', 'RO', 'RS', 'SE', 'SI', 'SK', 'SM', 'UA', 'VA']),
    'Latinoamérica y Caribe': ('Latin America & Caribbean', ['AG', 'AR', 'BS', 'BB', 'BZ', 'BO', 'BR', 'CL', 'CO', 'CR', 'CU', 'DM', 'DO', 'EC', 'SV', 'GD', 'GT', 'GY', 'HT', 'HN', 'JM', 'MX', 'NI', 'PA', 'PY', 'PE', 'KN', 'LC', 'VC', 'SR', 'TT', 'UY', 'VE']),
    'Norteamérica': ('North America', ['CA', 'US', 'BM', 'GL', 'PM']),
    'Oceanía': ('Oceania', ['AU', 'FJ', 'FM', 'KI', 'MH', 'NR', 'NZ', 'PW', 'PG', 'SB', 'TO', 'TV', 'VU', 'WS'])
}

BASIS_OF_RECORD_OPTIONS = [
    'ALL',
    'HUMAN_OBSERVATION',
    'PRESERVED_SPECIMEN',
    'LIVING_SPECIMEN',
    'MACHINE_OBSERVATION',
    'MATERIAL_SAMPLE',
    'FOSSIL_SPECIMEN'
]

COORD_FILTER_OPTIONS = [
    'ALL',
    'WITH_COORDINATES_ONLY',
    'WITHOUT_COORDINATES_ONLY'
]

SUPP_PRESETS = {
    'Ninguno (Solo inventario principal)': (False, [], 'NONE'),
    'Preset SDM / MaxEnt (6 columnas)': (True, ['speciesKey', 'species', 'decimalLatitude', 'decimalLongitude', 'coordinateUncertaintyInMeters', 'year'], 'SDM_Preset'),
    'Preset Auditoría Museo / Ecológica (10 columnas)': (True, ['gbifID', 'species', 'basisOfRecord', 'eventDate', 'countryCode', 'stateProvince', 'locality', 'decimalLatitude', 'decimalLongitude', 'datasetKey'], 'Audit_Preset'),
    'Personalizado (Ingresar nombres de campos Darwin Core)': (True, [], 'Custom')
}

# ==============================================================================
# BACKEND API VALIDATION & FETCHING LOGIC
# ==============================================================================

def validate_gbif_taxon(session, input_str):
    input_clean = input_str.strip()
    if not input_clean:
        return False, None, "El taxón no puede estar vacío."
    
    if input_clean.isdigit():
        url = SPECIES_INFO_URL + input_clean
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                name = data.get('scientificName', data.get('canonicalName', f'Taxon_{input_clean}'))
                rank = data.get('rank', 'Taxon')
                return True, input_clean, f"{name} ({rank}, key={input_clean})"
            else:
                return False, None, f"taxonKey '{input_clean}' no encontrado en GBIF."
        except Exception as e:
            return False, None, f"Error de red validando taxonKey: {e}"
    
    match_url = SPECIES_INFO_URL + 'match'
    try:
        resp = session.get(match_url, params={'name': input_clean}, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            match_type = data.get('matchType', 'NONE')
            if match_type != 'NONE' and 'usageKey' in data:
                key = str(data['usageKey'])
                sc_name = data.get('scientificName', input_clean)
                rank = data.get('rank', 'Taxon')
                return True, key, f"{sc_name} ({rank}, key={key}, match={match_type})"
            else:
                return False, None, f"No se encontró coincidencia taxonómica para '{input_clean}'."
        else:
            return False, None, f"Error buscando el nombre del taxón '{input_clean}'."
    except Exception as e:
        return False, None, f"Error de red buscando el taxón: {e}"


def validate_gbif_country(session, iso_code):
    code = iso_code.strip().upper()
    if len(code) != 2 or not code.isalpha():
        return False, None, "El código ISO debe ser de 2 letras (ej. MX, ES, US)."
    
    url = NODE_COUNTRY_URL + code
    try:
        resp = session.get(url, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            title = data.get('title', code)
            return True, code, f"{title} (ISO: {code})"
        else:
            return False, None, f"El código ISO '{code}' no es reconocido por GBIF."
    except Exception as e:
        return False, None, f"Error de red validando el código ISO '{code}': {e}"


def validate_gbif_occurrence_field(session, field_name):
    clean = field_name.strip()
    clean_lower = clean.lower()
    
    if clean_lower in KNOWN_GBIF_FIELDS:
        official_name = KNOWN_GBIF_FIELDS[clean_lower]
        return True, official_name, f"Campo estándar: '{official_name}'"
    
    try:
        resp = session.get(OCCURRENCE_SEARCH_URL, params={'limit': 1}, timeout=15)
        if resp.status_code == 200:
            results = resp.json().get('results', [])
            if results and clean in results[0]:
                return True, clean, f"Campo verificado en vivo: '{clean}'"
    except Exception:
        pass

    return False, None, f"El campo '{clean}' no es reconocido en Darwin Core."


def fetch_species_inventory(session, taxon_keys, countries, basis_of_record, coord_filter, log_callback=print):
    log_callback('[INFO] Consultando la API de GBIF para obtener la lista única de especies...')
    all_species_keys = set()

    for t_key in taxon_keys:
        params = {
            'taxonKey': t_key,
            'country': countries,
            'facet': 'speciesKey',
            'facetLimit': 50000,
            'limit': 0
        }
        
        if basis_of_record and basis_of_record != 'ALL':
            params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record
            
        if coord_filter == 'WITH_COORDINATES_ONLY':
            params['hasCoordinate'] = 'true'
        elif coord_filter == 'WITHOUT_COORDINATES_ONLY':
            params['hasCoordinate'] = 'false'

        try:
            response = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
            
            for facet_block in data.get('facets', []):
                if facet_block.get('field') == 'SPECIES_KEY':
                    for item in facet_block.get('counts', []):
                        if 'name' in item:
                            all_species_keys.add(str(item['name']))
                    break
        except Exception as e:
            log_callback(f'[ERROR] Falló la extracción de inventario para taxonKey {t_key}: {e}')

    species_keys = list(all_species_keys)
    log_callback(f'[INFO] Búsqueda de inventario completada. Total especies únicas encontradas: {len(species_keys)}')
    return species_keys


def fetch_taxonomic_hierarchy(session, sp_key):
    target_url = SPECIES_INFO_URL + str(sp_key)
    try:
        resp = session.get(target_url, timeout=20)
        if resp.status_code == 200:
            data = resp.json()
            return {
                'kingdom': data.get('kingdom', 'Unassigned'),
                'phylum': data.get('phylum', 'Unassigned'),
                'class': data.get('class', 'Unassigned'),
                'order': data.get('order', 'Unassigned'),
                'family': data.get('family', 'Unassigned'),
                'genus': data.get('genus', 'Unassigned'),
                'species': data.get('species', data.get('canonicalName', 'Unassigned')),
                'scientificNameAuthorship': data.get('authorship', '')
            }
    except Exception:
        pass

    return {
        'kingdom': 'Unassigned', 'phylum': 'Unassigned', 'class': 'Unassigned',
        'order': 'Unassigned', 'family': 'Unassigned', 'genus': 'Unassigned',
        'species': 'Unassigned', 'scientificNameAuthorship': ''
    }


def fetch_territorial_metrics(session, sp_key, countries, basis_of_record, coord_filter):
    base_params = {'speciesKey': sp_key, 'country': countries}
    if basis_of_record and basis_of_record != 'ALL':
        base_params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    if coord_filter == 'WITH_COORDINATES_ONLY':
        base_params['hasCoordinate'] = 'true'
    elif coord_filter == 'WITHOUT_COORDINATES_ONLY':
        base_params['hasCoordinate'] = 'false'

    params_count = {**base_params, 'limit': 0}
    try:
        res_count = session.get(OCCURRENCE_SEARCH_URL, params=params_count, timeout=20)
        total_occurrences = res_count.json().get('count', 0) if res_count.status_code == 200 else 0
    except Exception:
        total_occurrences = 0

    params_first = {**base_params, 'limit': 1, 'sort': 'year,asc', 'hasYear': 'true'}
    first_year = None
    try:
        res_first = session.get(OCCURRENCE_SEARCH_URL, params=params_first, timeout=20)
        if res_first.status_code == 200:
            res = res_first.json().get('results', [])
            if res:
                first_year = res[0].get('year')
    except Exception:
        first_year = None

    params_last = {**base_params, 'limit': 1, 'sort': 'year,desc', 'hasYear': 'true'}
    last_year = None
    try:
        res_last = session.get(OCCURRENCE_SEARCH_URL, params=params_last, timeout=20)
        if res_last.status_code == 200:
            res = res_last.json().get('results', [])
            if res:
                last_year = res[0].get('year')
    except Exception:
        last_year = None

    return {
        'total_territory_occurrences': total_occurrences,
        'first_year_recorded': first_year,
        'last_year_recorded': last_year
    }


def fetch_supplementary_occurrences(session, sp_key, countries, basis_of_record, fields_list):
    params = {
        'speciesKey': sp_key,
        'country': countries,
        'hasCoordinate': 'true',
        'limit': 300
    }
    if basis_of_record and basis_of_record != 'ALL':
        params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    records_list = []
    offset = 0
    max_records = 3000

    while offset < max_records:
        params['offset'] = offset
        try:
            resp = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=20)
            if resp.status_code != 200:
                break
            results = resp.json().get('results', [])
            if not results:
                break
                
            for rec in results:
                row = {}
                for fld in fields_list:
                    row[fld] = rec.get(fld, '')
                records_list.append(row)
                    
            if len(results) < params['limit']:
                break
            offset += params['limit']
        except Exception:
            break

    return records_list


def evaluate_single_species(session, sp_key, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields):
    try:
        taxonomy = fetch_taxonomic_hierarchy(session, sp_key)
        metrics = fetch_territorial_metrics(session, sp_key, countries, bor_selected, coord_filter)
        
        record = {
            'speciesKey': sp_key,
            'kingdom': taxonomy['kingdom'], 'phylum': taxonomy['phylum'],
            'class': taxonomy['class'], 'order': taxonomy['order'],
            'family': taxonomy['family'], 'genus': taxonomy['genus'],
            'species': taxonomy['species'],
            'scientificNameAuthorship': taxonomy['scientificNameAuthorship'],
            'surveyed_territory': region_name, 'basis_of_record': bor_selected,
            'coordinates_filter': coord_filter,
            'total_territory_occurrences': metrics['total_territory_occurrences'],
            'first_year_recorded': metrics['first_year_recorded'],
            'last_year_recorded': metrics['last_year_recorded']
        }

        supp_records = []
        if generate_supp and supp_fields:
            supp_records = fetch_supplementary_occurrences(session, sp_key, countries, bor_selected, supp_fields)

        return record, supp_records, None
    except Exception as e:
        return None, [], e


def generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, coord_filter, total_species, user_email, log_callback=print):
    exec_year = datetime.now().year
    citation_path = os.path.join(output_dir, 'gbiflow_citation_metadata.txt')
    clean_taxon_name = re.sub(r'\s*\([^)]*taxonKey[^)]*\)', '', str(taxon_name)).strip()
    clean_taxon_name = clean_taxon_name.split(' (')[0].strip()
    content = f"""==============================================================================
GBIFlow v1.0 GUI - CITATION & METADATA
==============================================================================
Execution Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}
Contact Email: {user_email}

WORKFLOW PARAMETERS:
  - Taxonomic Group: {clean_taxon_name}
  - Surveyed Territory: {region_name}
  - Basis of Record Filter: {bor_selected}
  - Coordinates Filter: {coord_filter}
  - Total Unique Species Inventory: {total_species}
  - Maximum Rows Per CSV File: {MAX_ROWS_PER_FILE} (Auto-partitioning active)

HOW TO CITE THIS WORKFLOW & METHODOLOGY:
  Romano, G.M. & Pérez Gorjón, S. {exec_year}. GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:

DISCLAIMER:
  GBIFlow is an independent, community-developed open-source workflow and is not
  officially affiliated with, maintained by, or endorsed by the GBIF Secretariat.

RECOMMENDED GBIF DATA CITATION STANDARD:
  GBIF.org ({exec_year}), GBIF Occurrence API Download.
==============================================================================
"""
    try:
        with open(citation_path, 'w', encoding='utf-8') as f:
            f.write(content)
        log_callback(f'[INFO] Archivo de Citas y Metadatos generado: {citation_path}')
    except Exception as e:
        log_callback(f'[WARNING] Error generando metadatos: {e}')

# ==============================================================================
# TKINTER GUI APPLICATION
# ==============================================================================

class GBIFlowGUIApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("GBIFlow v1.0 — Extracción y Gestión de Biodiversidad (GUI)")
        self.geometry("960x780")
        self.minsize(850, 650)
        
        # Color Palette / Style
        self.style = ttk.Style(self)
        self.style.theme_use('clam')
        
        # Configure Colors
        PRIMARY_COLOR = "#2D6A4F"    # Forest Green
        BG_COLOR = "#F8F9FA"         # Clean Light Gray
        ACCENT_COLOR = "#52B788"      # Emerald Green
        
        self.configure(bg=BG_COLOR)
        self.style.configure('.', background=BG_COLOR, font=('Segoe UI', 10))
        self.style.configure('TFrame', background=BG_COLOR)
        self.style.configure('TLabelframe', background=BG_COLOR, font=('Segoe UI', 10, 'bold'))
        self.style.configure('TLabelframe.Label', background=BG_COLOR, foreground=PRIMARY_COLOR, font=('Segoe UI', 10, 'bold'))
        self.style.configure('Header.TLabel', font=('Segoe UI', 15, 'bold'), foreground=PRIMARY_COLOR, background=BG_COLOR)
        self.style.configure('SubHeader.TLabel', font=('Segoe UI', 9, 'italic'), foreground="#555555", background=BG_COLOR)
        
        self.style.configure('Accent.TButton', font=('Segoe UI', 11, 'bold'), background=PRIMARY_COLOR, foreground="white", padding=8)
        self.style.map('Accent.TButton', background=[('active', ACCENT_COLOR), ('disabled', '#CCCCCC')])

        self.log_queue = queue.Queue()
        self.is_running = False
        self.stop_requested = False

        self._create_widgets()
        self.after(100, self._process_log_queue)

    def _create_widgets(self):
        # Header Banner
        header_frame = ttk.Frame(self, padding=(15, 12, 15, 5))
        header_frame.pack(fill=tk.X)
        
        ttk.Label(header_frame, text="🌿 GBIFlow v1.0 — Desktop Workflow", style='Header.TLabel').pack(anchor=tk.W)
        ttk.Label(header_frame, text="Inventariado reproducible de biodiversidad y extracción de datos espaciales GBIF API", style='SubHeader.TLabel').pack(anchor=tk.W)

        # Main Container (Scrollable or Tabbed)
        main_notebook = ttk.Notebook(self)
        main_notebook.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        # TAB 1: Configuración
        tab_config = ttk.Frame(main_notebook, padding=15)
        main_notebook.add(tab_config, text="⚙️ Configuración y Parámetros")

        # TAB 2: Ejecución y Consola
        tab_exec = ttk.Frame(main_notebook, padding=15)
        main_notebook.add(tab_exec, text="🚀 Ejecución y Consola de Estado")

        # ----------------------------------------------------------------------
        # BUILD TAB 1 (CONFIGURACIÓN)
        # ----------------------------------------------------------------------
        
        # 1. Credenciales y Carpeta
        sec1 = ttk.LabelFrame(tab_config, text=" 1. Credenciales GBIF y Directorio de Salida ", padding=12)
        sec1.pack(fill=tk.X, pady=(0, 10))

        sec1.columnconfigure(1, weight=1)
        sec1.columnconfigure(3, weight=1)

        ttk.Label(sec1, text="Usuario GBIF:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.ent_user = ttk.Entry(sec1)
        self.ent_user.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=5)

        ttk.Label(sec1, text="Contraseña GBIF:").grid(row=0, column=2, sticky=tk.W, padx=5, pady=5)
        self.ent_pass = ttk.Entry(sec1, show="*")
        self.ent_pass.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=5)

        ttk.Label(sec1, text="Email Registrado:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.ent_email = ttk.Entry(sec1)
        self.ent_email.grid(row=1, column=1, columnspan=3, sticky=tk.EW, padx=5, pady=5)

        ttk.Label(sec1, text="Carpeta Salida:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=5)
        
        default_dir = os.path.join(os.path.expanduser('~'), 'Downloads', 'GBIFlow_Output')
        self.ent_output_dir = ttk.Entry(sec1)
        self.ent_output_dir.insert(0, default_dir)
        self.ent_output_dir.grid(row=2, column=1, columnspan=2, sticky=tk.EW, padx=5, pady=5)

        btn_browse = ttk.Button(sec1, text="📁 Examinar...", command=self._browse_folder)
        btn_browse.grid(row=2, column=3, sticky=tk.E, padx=5, pady=5)

        # 2. Filtros Biológicos y Geográficos
        sec2 = ttk.LabelFrame(tab_config, text=" 2. Filtros Biológicos y Espaciales ", padding=12)
        sec2.pack(fill=tk.X, pady=(0, 10))
        sec2.columnconfigure(1, weight=1)

        # Grupo Taxonómico
        ttk.Label(sec2, text="Grupo Taxonómico:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.combo_taxon = ttk.Combobox(sec2, state="readonly", values=list(TAXON_PRESETS.keys()) + ["Personalizado (Ingresar taxonKey o Nombre)"])
        self.combo_taxon.current(5) # Plantae default
        self.combo_taxon.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=5)
        self.combo_taxon.bind("<<ComboboxSelected>>", self._on_taxon_change)

        self.ent_custom_taxon = ttk.Entry(sec2)
        self.ent_custom_taxon.grid(row=0, column=2, sticky=tk.EW, padx=5, pady=5)
        self.ent_custom_taxon.insert(0, "Ej. Pinus o 212")
        self.ent_custom_taxon.configure(state="disabled")

        # Región Geográfica
        ttk.Label(sec2, text="Región Geográfica:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.combo_region = ttk.Combobox(sec2, state="readonly", values=list(REGION_PRESETS.keys()) + ["Personalizado (Ingresar códigos ISO ej. MX, ES)"])
        self.combo_region.current(3) # Latam default
        self.combo_region.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=5)
        self.combo_region.bind("<<ComboboxSelected>>", self._on_region_change)

        self.ent_custom_iso = ttk.Entry(sec2)
        self.ent_custom_iso.grid(row=1, column=2, sticky=tk.EW, padx=5, pady=5)
        self.ent_custom_iso.insert(0, "Ej. MX, ES, US")
        self.ent_custom_iso.configure(state="disabled")

        # Basis of Record
        ttk.Label(sec2, text="Base de Registro:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=5)
        self.combo_bor = ttk.Combobox(sec2, state="readonly", values=BASIS_OF_RECORD_OPTIONS)
        self.combo_bor.current(0) # ALL
        self.combo_bor.grid(row=2, column=1, sticky=tk.EW, padx=5, pady=5)

        # Filtro de Coordenadas
        ttk.Label(sec2, text="Filtro Coordenadas:").grid(row=3, column=0, sticky=tk.W, padx=5, pady=5)
        self.combo_coord = ttk.Combobox(sec2, state="readonly", values=COORD_FILTER_OPTIONS)
        self.combo_coord.current(0) # ALL
        self.combo_coord.grid(row=3, column=1, sticky=tk.EW, padx=5, pady=5)

        # 3. CSV Suplementario
        sec3 = ttk.LabelFrame(tab_config, text=" 3. Dataset CSV Suplementario ", padding=12)
        sec3.pack(fill=tk.X, pady=(0, 10))
        sec3.columnconfigure(1, weight=1)

        ttk.Label(sec3, text="Formato Suplementario:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.combo_supp = ttk.Combobox(sec3, state="readonly", values=list(SUPP_PRESETS.keys()))
        self.combo_supp.current(0) # Ninguno default
        self.combo_supp.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=5)
        self.combo_supp.bind("<<ComboboxSelected>>", self._on_supp_change)

        self.ent_custom_fields = ttk.Entry(sec3)
        self.ent_custom_fields.grid(row=1, column=0, columnspan=2, sticky=tk.EW, padx=5, pady=5)
        self.ent_custom_fields.insert(0, "Campos separados por coma (ej: elevation, recordedBy, sex)")
        self.ent_custom_fields.configure(state="disabled")

        # Botón Ir a Ejecución
        btn_next = ttk.Button(tab_config, text="Continuar a la Pantalla de Ejecución ➔", style='Accent.TButton', command=lambda: main_notebook.select(tab_exec))
        btn_next.pack(anchor=tk.E, pady=10)

        # ----------------------------------------------------------------------
        # BUILD TAB 2 (EJECUCIÓN Y CONSOLA)
        # ----------------------------------------------------------------------

        ctrl_frame = ttk.Frame(tab_exec, padding=5)
        ctrl_frame.pack(fill=tk.X, pady=(0, 10))

        self.btn_start = ttk.Button(ctrl_frame, text="▶ Iniciar Ejecución GBIFlow", style='Accent.TButton', command=self._start_execution)
        self.btn_start.pack(side=tk.LEFT, padx=5)

        self.btn_open_folder = ttk.Button(ctrl_frame, text="📁 Abrir Carpeta de Salida", command=self._open_output_folder)
        self.btn_open_folder.pack(side=tk.LEFT, padx=5)

        # Status & Progress Bar
        status_frame = ttk.LabelFrame(tab_exec, text=" Estado del Proceso ", padding=10)
        status_frame.pack(fill=tk.X, pady=(0, 10))

        self.lbl_status = ttk.Label(status_frame, text="Estado: En espera de iniciar parámetros.", font=('Segoe UI', 10, 'bold'))
        self.lbl_status.pack(anchor=tk.W, pady=(0, 5))

        self.progressbar = ttk.Progressbar(status_frame, mode='determinate')
        self.progressbar.pack(fill=tk.X, pady=5)

        # Log Console
        console_frame = ttk.LabelFrame(tab_exec, text=" Registro de Salida (Console Logs) ", padding=10)
        console_frame.pack(fill=tk.BOTH, expand=True)

        self.txt_console = scrolledtext.ScrolledText(console_frame, wrap=tk.WORD, font=('Consolas', 9), bg="#1E1E1E", fg="#D4D4D4")
        self.txt_console.pack(fill=tk.BOTH, expand=True)

    # ----------------------------------------------------------------------
    # EVENT HANDLERS & HELPERS
    # ----------------------------------------------------------------------
    
    def _browse_folder(self):
        folder = filedialog.askdirectory(initialdir=self.ent_output_dir.get())
        if folder:
            self.ent_output_dir.delete(0, tk.END)
            self.ent_output_dir.insert(0, folder)

    def _on_taxon_change(self, event):
        val = self.combo_taxon.get()
        if "Personalizado" in val:
            self.ent_custom_taxon.configure(state="normal")
        else:
            self.ent_custom_taxon.configure(state="disabled")

    def _on_region_change(self, event):
        val = self.combo_region.get()
        if "Personalizado" in val:
            self.ent_custom_iso.configure(state="normal")
        else:
            self.ent_custom_iso.configure(state="disabled")

    def _on_supp_change(self, event):
        val = self.combo_supp.get()
        if "Personalizado" in val:
            self.ent_custom_fields.configure(state="normal")
        else:
            self.ent_custom_fields.configure(state="disabled")

    def log(self, message):
        self.log_queue.put(message)

    def _process_log_queue(self):
        while not self.log_queue.empty():
            msg = self.log_queue.get()
            self.txt_console.insert(tk.END, msg + "\n")
            self.txt_console.see(tk.END)
        self.after(100, self._process_log_queue)

    def _open_output_folder(self):
        out_dir = self.ent_output_dir.get().strip()
        if os.path.exists(out_dir):
            if sys.platform == 'win32':
                os.startfile(out_dir)
            elif sys.platform == 'darwin':
                import subprocess
                subprocess.Popen(['open', out_dir])
            else:
                import subprocess
                subprocess.Popen(['xdg-open', out_dir])
        else:
            messagebox.showwarning("Carpeta no encontrada", f"La carpeta '{out_dir}' no existe aún.")

    # ----------------------------------------------------------------------
    # EXECUTION THREAD MANAGEMENT
    # ----------------------------------------------------------------------

    def _start_execution(self):
        if self.is_running:
            messagebox.showinfo("En ejecución", "El proceso de GBIFlow ya se encuentra corriendo.")
            return

        # Validate entries
        gbif_user = self.ent_user.get().strip()
        gbif_pass = self.ent_pass.get().strip()
        user_email = self.ent_email.get().strip()
        output_dir = self.ent_output_dir.get().strip()

        if not gbif_user or not gbif_pass or not user_email or '@' not in user_email:
            messagebox.showerror("Error de Credenciales", "Por favor ingresa un usuario, contraseña y correo registrado válido de GBIF.")
            return

        if not output_dir:
            messagebox.showerror("Error de Carpeta", "Por favor especifica una carpeta de salida válida.")
            return

        os.makedirs(output_dir, exist_ok=True)

        self.btn_start.configure(state="disabled")
        self.lbl_status.configure(text="Estado: Autenticando con GBIF API...")
        self.progressbar['value'] = 0
        self.is_running = True

        threading.Thread(target=self._run_workflow_worker, daemon=True).start()

    def _run_workflow_worker(self):
        try:
            gbif_user = self.ent_user.get().strip()
            gbif_pass = self.ent_pass.get().strip()
            user_email = self.ent_email.get().strip()
            output_dir = self.ent_output_dir.get().strip()

            self.log("==================================================")
            self.log(" INICIANDO GBIFlow v1.0 (GUI Desktop Edition)")
            self.log("==================================================")
            self.log(f"[INFO] Carpeta de salida: {output_dir}")

            # 1. Session Setup
            session = requests.Session()
            retry_strategy = Retry(total=5, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], raise_on_status=False)
            adapter = HTTPAdapter(max_retries=retry_strategy)
            session.mount('https://', adapter)
            session.mount('http://', adapter)

            user_agent = f'GBIFlow/1.0 (contact: {user_email})'
            session.headers.update({'User-Agent': user_agent})

            login_url = GBIF_BASE_URL + 'user/login'
            resp = session.get(login_url, auth=(gbif_user, gbif_pass), timeout=15)
            if resp.status_code != 200:
                self.log("[ERROR] Error de autenticación en GBIF: Usuario o contraseña incorrectos.")
                self.lbl_status.configure(text="Estado: Error de autenticación.")
                self.btn_start.configure(state="normal")
                self.is_running = False
                return

            session.auth = (gbif_user, gbif_pass)
            self.log("[SUCCESS] Autenticación exitosa con la API de GBIF.")

            # 2. Parse Parameters
            taxon_sel = self.combo_taxon.get()
            if "Personalizado" in taxon_sel:
                raw_t = self.ent_custom_taxon.get().strip()
                is_valid, key_val, desc_msg = validate_gbif_taxon(session, raw_t)
                if not is_valid:
                    self.log(f"[ERROR] Taxón inválido: {desc_msg}")
                    self.lbl_status.configure(text="Estado: Error en taxón personalizado.")
                    self.btn_start.configure(state="normal")
                    self.is_running = False
                    return
                taxon_keys = [key_val]
                taxon_name = desc_msg
            else:
                taxon_keys, taxon_name = TAXON_PRESETS[taxon_sel]

            region_sel = self.combo_region.get()
            if "Personalizado" in region_sel:
                raw_iso = [x.strip().upper() for x in self.ent_custom_iso.get().split(',') if x.strip()]
                valid_isos = []
                for iso in raw_iso:
                    is_val, code_val, desc_msg = validate_gbif_country(session, iso)
                    if is_val:
                        valid_isos.append(code_val)
                    else:
                        self.log(f"[WARNING] Código ISO ignorado: {desc_msg}")
                if not valid_isos:
                    self.log("[ERROR] No se ingresaron códigos ISO de país válidos.")
                    self.lbl_status.configure(text="Estado: Error en códigos ISO.")
                    self.btn_start.configure(state="normal")
                    self.is_running = False
                    return
                region_name = f"Custom_{'_'.join(valid_isos)}"
                countries_list = valid_isos
            else:
                region_name, countries_list = REGION_PRESETS[region_sel]

            bor_selected = self.combo_bor.get()
            coord_filter = self.combo_coord.get()

            supp_sel = self.combo_supp.get()
            generate_supp, supp_fields, supp_preset_name = SUPP_PRESETS[supp_sel]
            if supp_preset_name == 'Custom':
                raw_fields = [f.strip() for f in self.ent_custom_fields.get().split(',') if f.strip()]
                validated_fields = []
                for fld in raw_fields:
                    is_val, official_name, desc_msg = validate_gbif_occurrence_field(session, fld)
                    if is_val:
                        validated_fields.append(official_name)
                    else:
                        self.log(f"[WARNING] Campo ignorado: {desc_msg}")
                if 'species' not in validated_fields:
                    validated_fields.insert(0, 'species')
                supp_fields = validated_fields

            # 3. Fetch Inventory
            self.lbl_status.configure(text="Estado: Obteniendo inventario de especies...")
            species_keys = fetch_species_inventory(session, taxon_keys, countries_list, bor_selected, coord_filter, log_callback=self.log)

            if not species_keys:
                self.log("[WARNING] No se encontraron especies para los criterios seleccionados.")
                self.lbl_status.configure(text="Estado: Sin resultados.")
                self.btn_start.configure(state="normal")
                self.is_running = False
                return

            # 4. Process Batch with Progress Updates
            self.log(f"[INFO] Procesando {len(species_keys)} especies en paralelo...")
            self.lbl_status.configure(text=f"Estado: Procesando 0/{len(species_keys)} especies...")

            # Execute batch processing internally
            self._process_batch_gui(session, species_keys, region_name, countries_list, bor_selected, coord_filter, generate_supp, supp_fields, output_dir, user_email, taxon_name)

            self.lbl_status.configure(text="Estado: ¡Proceso completado exitosamente! 🎉")
            self.log("\n==================================================")
            self.log(" 🎉 PROCESO COMPLETADO EXITOSAMENTE")
            self.log(f" Total especies procesadas: {len(species_keys)}")
            self.log(f" Carpeta de resultados: {os.path.abspath(output_dir)}")
            self.log("==================================================")

        except Exception as e:
            self.log(f"[CRITICAL ERROR] Ocurrió un error inesperado: {e}")
            self.lbl_status.configure(text="Estado: Error crítico.")
        finally:
            self.btn_start.configure(state="normal")
            self.is_running = False

    def _process_batch_gui(self, session, species_keys, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, output_dir, user_email, taxon_name):
        generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, coord_filter, len(species_keys), user_email, log_callback=self.log)

        checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
        processed_keys = set()
        if os.path.exists(checkpoint_json):
            try:
                with open(checkpoint_json, 'r', encoding='utf-8') as f:
                    ckpt = json.load(f)
                    processed_keys = set(ckpt.get('processed_keys', []))
            except Exception:
                pass

        pending_keys = [k for k in species_keys if k not in processed_keys]
        total_total = len(species_keys)

        if not pending_keys:
            self.log('[INFO] Todas las especies ya habían sido procesadas previamente según el punto de control.')
            self.progressbar['value'] = 100
            return

        main_part = 1
        main_rows = 0
        main_fieldnames = [
            'speciesKey', 'kingdom', 'phylum', 'class', 'order', 'family',
            'genus', 'species', 'scientificNameAuthorship', 'surveyed_territory',
            'basis_of_record', 'coordinates_filter', 'total_territory_occurrences',
            'first_year_recorded', 'last_year_recorded'
        ]

        supp_part = 1
        supp_rows = 0

        def get_main_csv_path(part_idx):
            return os.path.join(output_dir, f'gbiflow_results_part{part_idx}.csv')

        def get_supp_csv_path(part_idx):
            return os.path.join(output_dir, f'gbiflow_supplementary_part{part_idx}.csv')

        if not os.path.exists(get_main_csv_path(main_part)):
            with open(get_main_csv_path(main_part), 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=main_fieldnames)
                writer.writeheader()

        if generate_supp and supp_fields and not os.path.exists(get_supp_csv_path(supp_part)):
            with open(get_supp_csv_path(supp_part), 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=supp_fields)
                writer.writeheader()

        processed_count = len(processed_keys)
        batch_size = 20

        with ThreadPoolExecutor(max_workers=4) as executor:
            for i in range(0, len(pending_keys), batch_size):
                chunk_keys = pending_keys[i:i + batch_size]
                future_to_key = {
                    executor.submit(
                        evaluate_single_species, session, sp_k, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields
                    ): sp_k for sp_k in chunk_keys
                }

                for future in as_completed(future_to_key):
                    sp_k = future_to_key[future]
                    try:
                        record, supp_recs, err = future.result()
                        if record:
                            if main_rows >= MAX_ROWS_PER_FILE:
                                main_part += 1
                                main_rows = 0
                                with open(get_main_csv_path(main_part), 'w', newline='', encoding='utf-8') as f:
                                    writer = csv.DictWriter(f, fieldnames=main_fieldnames)
                                    writer.writeheader()

                            with open(get_main_csv_path(main_part), 'a', newline='', encoding='utf-8') as f:
                                writer = csv.DictWriter(f, fieldnames=main_fieldnames)
                                writer.writerow(record)
                            main_rows += 1

                            if generate_supp and supp_recs:
                                for s_rec in supp_recs:
                                    if supp_rows >= MAX_ROWS_PER_FILE:
                                        supp_part += 1
                                        supp_rows = 0
                                        with open(get_supp_csv_path(supp_part), 'w', newline='', encoding='utf-8') as f:
                                            writer = csv.DictWriter(f, fieldnames=supp_fields)
                                            writer.writeheader()

                                    with open(get_supp_csv_path(supp_part), 'a', newline='', encoding='utf-8') as f:
                                        writer = csv.DictWriter(f, fieldnames=supp_fields)
                                        writer.writerow(s_rec)
                                    supp_rows += 1

                            processed_keys.add(sp_k)
                    except Exception:
                        pass

                    time.sleep(0.1)

                processed_count += len(chunk_keys)
                pct = (processed_count / total_total) * 100
                self.progressbar['value'] = pct
                self.lbl_status.configure(text=f"Estado: Procesando {processed_count}/{total_total} especies ({pct:.1f}%)...")
                self.log(f"[PROGRESO] Especies procesadas: {processed_count}/{total_total} ({pct:.1f}%)")

                try:
                    with open(checkpoint_json, 'w', encoding='utf-8') as f:
                        json.dump({'processed_keys': list(processed_keys), 'timestamp': datetime.now().isoformat()}, f)
                except Exception:
                    pass

        # Consolidation renaming if only 1 part
        final_main_path = os.path.join(output_dir, 'gbiflow_results.csv')
        p1 = get_main_csv_path(1)
        if main_part == 1 and os.path.exists(p1):
            if os.path.exists(final_main_path):
                os.remove(final_main_path)
            os.rename(p1, final_main_path)

        if generate_supp:
            final_supp_path = os.path.join(output_dir, 'gbiflow_supplementary.csv')
            sp1 = get_supp_csv_path(1)
            if supp_part == 1 and os.path.exists(sp1):
                if os.path.exists(final_supp_path):
                    os.remove(final_supp_path)
                os.rename(sp1, final_supp_path)


if __name__ == '__main__':
    app = GBIFlowGUIApp()
    app.mainloop()
