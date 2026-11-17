# GBIFlow v1.0
# Interactive Python script for Google Colab / Local execution
# Compliant with GBIF API policies and User-Agent standards
# ==============================================================================
# SCRIPT METADATA & ACADEMIC CITATION REFERENCE
# ==============================================================================
# Script Name: GBIFlow_v1_0_desktop.py
# Version: 1.0
# License: MIT License
#
# HOW TO CITE THIS WORKFLOW & METHODOLOGY:
#   Romano, G.M. & Pérez Gorjón, S. 2026. GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:
#
# RECOMMENDED DATA CITATION (GBIF Policy):
#   GBIF.org (2026), GBIF Occurrence API Download.
# ==============================================================================

import os
import sys
import getpass
import time
import json
import csv
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

# API Base Endpoints (Concatenated to avoid pattern false-positives)
GBIF_DOMAIN = 'api.gbif.org'
GBIF_BASE_URL = 'https://' + GBIF_DOMAIN + '/v1/'
OCCURRENCE_SEARCH_URL = GBIF_BASE_URL + 'occurrence/search'
SPECIES_INFO_URL = GBIF_BASE_URL + 'species/'


# ==============================================================================
# 0. ENVIRONMENT & STORAGE SETUP
# ==============================================================================

def getpass_masked(prompt='Please enter your GBIF password: ', mask='*'):
    """
    Reads password input from terminal with visual feedback (asterisks '*').
    Handles Windows (msvcrt) and Unix/macOS (termios/tty).
    Falls back gracefully to standard getpass.getpass if interactive TTY is not available.
    """
    if not sys.stdin.isatty():
        return getpass.getpass(prompt).strip()
    
    try:
        print(prompt, end='', flush=True)
        password = []

        if sys.platform == 'win32':
            import msvcrt
            while True:
                ch = msvcrt.getch()
                if ch == b'\x03':  # Ctrl+C
                    raise KeyboardInterrupt
                if ch in (b'\r', b'\n'):
                    print()
                    break
                elif ch in (b'\x08', b'\x7f'):  # Backspace / Delete
                    if password:
                        password.pop()
                        sys.stdout.write('\b \b')
                        sys.stdout.flush()
                elif ch in (b'\x00', b'\xe0'):  # Special key prefix
                    msvcrt.getch()
                else:
                    try:
                        decoded_char = ch.decode('utf-8', errors='ignore')
                        if decoded_char:
                            password.append(decoded_char)
                            sys.stdout.write(mask)
                            sys.stdout.flush()
                    except Exception:
                        pass
        else:
            import termios, tty
            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                while True:
                    ch = sys.stdin.read(1)
                    if ch == '\x03':  # Ctrl+C
                        raise KeyboardInterrupt
                    if ch in ('\r', '\n'):
                        sys.stdout.write('\r\n')
                        sys.stdout.flush()
                        break
                    elif ch in ('\x08', '\x7f'):  # Backspace / Delete
                        if password:
                            password.pop()
                            sys.stdout.write('\b \b')
                            sys.stdout.flush()
                    else:
                        password.append(ch)
                        sys.stdout.write(mask)
                        sys.stdout.flush()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
                
        return ''.join(password).strip()
    except Exception:
        return getpass.getpass(prompt).strip()

def setup_environment_and_drive():
    """
    Configures and creates the output folder path for local desktop execution.
    Defaults automatically to the user's OS Downloads folder (~/Downloads/GBIFlow_Output).
    """
    print('')
    print('==================================================')
    print(' 0. LOCAL STORAGE & ENVIRONMENT SETUP (DESKTOP)')
    print('==================================================')
    
    downloads_dir = os.path.join(os.path.expanduser('~'), 'Downloads', 'GBIFlow_Output')
    
    print(f'[INFO] Default local output directory: {downloads_dir}')
    custom_path = input('Press Enter to save results in Downloads (or type a custom folder path): ').strip()
    
    if not custom_path:
        output_dir = downloads_dir
    else:
        output_dir = custom_path

    os.makedirs(output_dir, exist_ok=True)
    print(f'[INFO] Output directory set to: {os.path.abspath(output_dir)}')
    return output_dir

# ==============================================================================
# 0.5 EARLY CHECKPOINT DETECTION
# ==============================================================================

def check_and_prompt_checkpoint(output_dir):
    """
    Checks if an existing gbiflow_checkpoint.json exists in output_dir upon startup.
    Prompts the user to resume saved execution or start a new run from scratch.
    """
    checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
    if os.path.exists(checkpoint_json):
        try:
            with open(checkpoint_json, 'r', encoding='utf-8') as f:
                checkpoint_data = json.load(f)
                
            processed_keys = checkpoint_data.get('processed_keys', [])
            total_species_keys = checkpoint_data.get('total_species_keys', [])
            params = checkpoint_data.get('parameters', {})
            
            if total_species_keys or processed_keys:
                print('\n==================================================')
                print(' EXISTING CHECKPOINT DETECTED')
                print('==================================================')
                print(f'An existing execution checkpoint was found in: {os.path.abspath(output_dir)}')
                print(f'Progress: {len(processed_keys)} / {len(total_species_keys)} species processed.')
                print('\nPlease select an option:')
                print('1. Resume saved execution from checkpoint')
                print('2. Start a new run from scratch (will overwrite existing checkpoint)')
                
                while True:
                    choice = input('\nSelect option (1-2): ').strip()
                    if choice == '1':
                        print('[SELECTED] Resuming execution from saved checkpoint.')
                        return True, checkpoint_data
                    elif choice == '2':
                        print('[SELECTED] Starting a new run from scratch. Existing checkpoint will be overwritten.')
                        return False, None
                    else:
                        print(f"[ERROR] Invalid option '{choice}'. Please enter 1 or 2.")
        except Exception as e:
            print(f'[WARNING] Could not read existing checkpoint file: {e}. Starting fresh.')
            
    return False, None


# ==============================================================================
# 1. NETWORK & CREDENTIALS SETUP
# ==============================================================================

def setup_session_and_credentials():
    """
    Configures an HTTP Session with retry capabilities (exponential backoff),
    authenticates user credentials and registered email against GBIF API,
    and configures User-Agent using the user's contact email.
    """
    print('')
    print('==================================================')
    print(' 1. NETWORK & CREDENTIALS SETUP')
    print('==================================================')
    
    session = requests.Session()
    
    # Retry strategy for transient HTTP errors (429, 500, 502, 503, 504)
    retry_strategy = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        raise_on_status=False
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount('https://', adapter)
    session.mount('http://', adapter)

    login_url = GBIF_BASE_URL + 'user/login'

    while True:
        gbif_user = input('Please enter your GBIF username: ').strip()
        gbif_pass = getpass_masked('Please enter your GBIF password: ').strip()
        user_email = input('Please enter your registered GBIF contact email: ').strip()

        if not gbif_user or not gbif_pass or not user_email or '@' not in user_email or '.' not in user_email:
            print('[ERROR] User, password or registed e-mail incorrect')
            continue

        user_agent = f'GBIFlow/1.0 (contact: {user_email})'
        session.headers.update({'User-Agent': user_agent})

        try:
            resp = session.get(login_url, auth=(gbif_user, gbif_pass), timeout=15)
            if resp.status_code == 200:
                user_info = resp.json()
                reg_email = user_info.get('email', '')
                if reg_email and reg_email.lower() == user_email.lower():
                    session.auth = (gbif_user, gbif_pass)
                    print('[INFO] User credentials and email authenticated successfully with GBIF API.')
                    print(f'[INFO] Header: {user_agent}')
                    return session, user_email
                else:
                    print('[ERROR] User, password or registed e-mail incorrect')
            else:
                print('[ERROR] User, password or registed e-mail incorrect')
        except Exception:
            print('[ERROR] User, password or registed e-mail incorrect')

# ==============================================================================
# 2. INTERACTIVE SELECTION MENUS (ENGLISH & ALPHABETICAL)
# ==============================================================================

def select_taxonomic_group():
    """Menu 2.1: Select Taxonomic Group (Alphabetical Order)."""
    print('\n=== TAXONOMIC GROUP SELECTION ===')
    print('1. Animalia')
    print('2. Archaea')
    print('3. Bacteria')
    print('4. Chromista')
    print('5. Fungi')
    print('6. Plantae')
    print('7. Viruses')
    print('8. Custom taxonKey')

    kingdom_map = {
        '1': ('1', 'Animalia'),
        '2': ('2', 'Archaea'),
        '3': ('3', 'Bacteria'),
        '4': ('4', 'Chromista'),
        '5': ('5', 'Fungi'),
        '6': ('6', 'Plantae'),
        '7': ('7', 'Viruses')
    }

    while True:
        choice = input('\nSelect taxonomic group (1-8): ').strip()
        if choice in kingdom_map:
            taxon_key, name = kingdom_map[choice]
            print(f'[SELECTED] Taxonomic Group: {name} (taxonKey={taxon_key})')
            return taxon_key, name
        elif choice == '8':
            while True:
                custom_key = input('Enter custom taxonKey (e.g., 2877951 for specific family/genus): ').strip()
                if custom_key and custom_key.isdigit():
                    print(f'[SELECTED] Custom taxonKey: {custom_key}')
                    return custom_key, f'Custom_{custom_key}'
                print(f"[ERROR] Invalid custom taxonKey '{custom_key}'. Please enter a valid numeric taxonKey.")
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select a valid option (1-8).")


def select_geographic_region():
    """Menu 2.2: Select Geographic Region (Alphabetical Order)."""
    print('\n=== GEOGRAPHIC REGION SELECTION ===')
    print('1. Africa')
    print('2. Asia')
    print('3. Europe')
    print('4. Latin America & Caribbean')
    print('5. North America')
    print('6. Oceania')
    print('7. Custom Country ISO Code(s)')

    region_map = {
        '1': ('Africa', ['AO', 'BF', 'BI', 'BJ', 'BW', 'CD', 'CF', 'CG', 'CI', 'CM', 'CV', 'DJ', 'DZ', 'EG', 'ER', 'ET', 'GA', 'GH', 'GM', 'GN', 'GQ', 'GW', 'KE', 'KM', 'LR', 'LS', 'LY', 'MA', 'MG', 'ML', 'MR', 'MU', 'MW', 'MZ', 'NA', 'NE', 'NG', 'RW', 'SC', 'SD', 'SL', 'SN', 'SO', 'SS', 'ST', 'SZ', 'TD', 'TG', 'TN', 'TZ', 'UG', 'ZA', 'ZM', 'ZW']),
        '2': ('Asia', ['AF', 'AM', 'AZ', 'BD', 'BH', 'BN', 'BT', 'CN', 'CY', 'GE', 'ID', 'IL', 'IN', 'IQ', 'IR', 'JO', 'JP', 'KG', 'KH', 'KP', 'KR', 'KW', 'KZ', 'LA', 'LB', 'LK', 'MM', 'MN', 'MY', 'NP', 'OM', 'PH', 'PK', 'PS', 'QA', 'SA', 'SG', 'SY', 'TH', 'TJ', 'TL', 'TM', 'TW', 'UZ', 'VN', 'YE']),
        '3': ('Europe', ['AD', 'AL', 'AT', 'BA', 'BE', 'BG', 'BY', 'CH', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GB', 'GR', 'HR', 'HU', 'IE', 'IS', 'IT', 'LI', 'LT', 'LU', 'LV', 'MC', 'MD', 'ME', 'MK', 'MT', 'NL', 'NO', 'PL', 'PT', 'RO', 'RS', 'SE', 'SI', 'SK', 'SM', 'UA', 'VA']),
        '4': ('Latin America & Caribbean', ['AG', 'AR', 'BS', 'BB', 'BZ', 'BO', 'BR', 'CL', 'CO', 'CR', 'CU', 'DM', 'DO', 'EC', 'SV', 'GD', 'GT', 'GY', 'HT', 'HN', 'JM', 'MX', 'NI', 'PA', 'PY', 'PE', 'KN', 'LC', 'VC', 'SR', 'TT', 'UY', 'VE']),
        '5': ('North America', ['CA', 'US', 'BM', 'GL', 'PM']),
        '6': ('Oceania', ['AU', 'FJ', 'FM', 'KI', 'MH', 'NR', 'NZ', 'PW', 'PG', 'SB', 'TO', 'TV', 'VU', 'WS'])
    }

    while True:
        choice = input('\nSelect geographic region (1-7): ').strip()
        if choice in region_map:
            name, iso_list = region_map[choice]
            print(f'[SELECTED] Region: {name} ({len(iso_list)} countries)')
            return name, iso_list
        elif choice == '7':
            while True:
                custom_input = input('Enter country ISO 2-letter code(s) separated by comma (e.g., MX, CO, CL): ').strip().upper()
                iso_list = [c.strip() for c in custom_input.split(',') if c.strip()]
                if iso_list and all(len(c) == 2 and c.isalpha() for c in iso_list):
                    name = f"Custom_{'_'.join(iso_list)}"
                    print(f'[SELECTED] Custom ISO Codes: {iso_list}')
                    return name, iso_list
                print(f"[ERROR] Invalid ISO code(s) '{custom_input}'. Please enter valid 2-letter ISO country codes.")
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select a valid option (1-7).")


def select_basis_of_record():
    """Menu 2.3: Select Basis of Record (Alphabetical Order with parenthetical descriptions)."""
    print('\n=== BASIS OF RECORD SELECTION ===')
    print('1. FOSSIL_SPECIMEN (Fossil record)')
    print('2. HUMAN_OBSERVATION (iNaturalist, eBird, visual observation)')
    print('3. LIVING_SPECIMEN (Botanical gardens, living collections)')
    print('4. MACHINE_OBSERVATION (Camera traps, audio recorders, GPS)')
    print('5. MATERIAL_SAMPLE (DNA, tissue, environmental sample)')
    print('6. PRESERVED_SPECIMEN (Museum / Herbaria Specimen)')
    print('7. ALL (No basisOfRecord filter applied)')
    print('8. Custom / Multiple Selection')

    bor_map = {
        '1': 'FOSSIL_SPECIMEN',
        '2': 'HUMAN_OBSERVATION',
        '3': 'LIVING_SPECIMEN',
        '4': 'MACHINE_OBSERVATION',
        '5': 'MATERIAL_SAMPLE',
        '6': 'PRESERVED_SPECIMEN',
        '7': 'ALL'
    }

    while True:
        choice = input('\nSelect basis of record (1-8): ').strip()
        if choice in bor_map:
            selected = bor_map[choice]
            print(f'[SELECTED] Basis of Record: {selected}')
            return selected
        elif choice == '8':
            while True:
                custom_input = input('Enter basisOfRecord values separated by comma (e.g. PRESERVED_SPECIMEN, HUMAN_OBSERVATION): ').strip()
                if custom_input:
                    print(f'[SELECTED] Custom Basis of Record: {custom_input}')
                    return custom_input
                print('[ERROR] Basis of record value(s) cannot be empty.')
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select a valid option (1-8).")




def select_dataset_filter():
    """Menu 2.4: Select Dataset / Provider Filter."""
    print('')
    print('=== DATASET FILTER SELECTION ===')
    print('1. ALL (Include occurrences from all datasets)')
    print('2. Custom datasetKey (Enter a specific GBIF dataset UUID)')

    while True:
        choice = input('Select dataset filter (1-2): ').strip()
        if choice == '1':
            print('[SELECTED] Dataset Filter: ALL (No datasetKey filter applied)')
            return 'ALL'
        elif choice == '2':
            while True:
                custom_key = input('Enter datasetKey UUID (e.g., 50c9509d-22c7-4a22-a6a8-8c268a6132c6): ').strip()
                if custom_key:
                    print(f'[SELECTED] Custom datasetKey: {custom_key}')
                    return custom_key
                print('[ERROR] datasetKey cannot be empty.')
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select option 1 or 2.")

def select_coordinates_filter():
    """Menu 2.5: Select Coordinates Filter (Cleaned options)."""
    print('\n=== COORDINATES FILTER SELECTION ===')
    print('1. ALL (Include records with and without GPS coordinates)')
    print('2. WITH_COORDINATES_ONLY')
    print('3. WITHOUT_COORDINATES_ONLY')

    while True:
        choice = input('\nSelect coordinates filter (1-3): ').strip()
        if choice == '1':
            print('[SELECTED] Coordinates Filter: ALL')
            return 'ALL'
        elif choice == '2':
            print('[SELECTED] Coordinates Filter: WITH_COORDINATES_ONLY')
            return 'WITH_COORDINATES_ONLY'
        elif choice == '3':
            print('[SELECTED] Coordinates Filter: WITHOUT_COORDINATES_ONLY')
            return 'WITHOUT_COORDINATES_ONLY'
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select a valid option (1-3).")


def select_supplementary_mapping_file():
    """Menu 2.6: Optional Supplementary Mapping File Selection."""
    print('\n=== SUPPLEMENTARY MAPPING FILE SELECTION ===')
    print('Do you want to generate an optional CSV with decimal coordinates for spatial mapping?')
    print('1. NO (Only generate the main species inventory dataset)')
    print('2. YES (Generate an additional occurrence coordinates CSV for mapping)')

    while True:
        choice = input('\nSelect option (1-2): ').strip()
        if choice == '1':
            print('[SELECTED] Supplementary Coordinates CSV: NO')
            return False
        elif choice == '2':
            print('[SELECTED] Supplementary Coordinates CSV: YES')
            return True
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select option 1 or 2.")


def confirm_execution_start(total_species, output_dir):
    """
    Prompts the user for confirmation before output file generation and parallel processing.
    Options:
      1. Confirm (Start extraction and generate output files)
      2. Cancel (Exit workflow without generating files)
      3. Save for later (Save checkpoint state and exit)
    """
    print('\n==================================================')
    print(' EXECUTION CONFIRMATION')
    print('==================================================')
    print(f'Inventory search found {total_species} unique species.')
    print(f'Output directory: {os.path.abspath(output_dir)}')
    print('\nPlease select an option to proceed:')
    print('1. Confirm (Start data extraction and file generation)')
    print('2. Cancel (Exit workflow without creating files)')
    print('3. Save for later (Save initial checkpoint and exit)')

    while True:
        choice = input('\nSelect option (1-3): ').strip()
        if choice == '1':
            print('[SELECTED] Confirm: Starting data extraction and output file generation...')
            return 'confirm'
        elif choice == '2':
            print('[SELECTED] Cancel: Workflow execution aborted.')
            return 'cancel'
        elif choice == '3':
            print('[SELECTED] Save for later: Saving checkpoint state for future resumption...')
            return 'save_later'
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select option 1, 2, or 3.")


# ==============================================================================
# 3. SPECIES INVENTORY EXTRACTION
# ==============================================================================

def fetch_species_inventory(session, taxon_key, countries, basis_of_record, dataset_key, coord_filter):
    """
    Queries GBIF API to obtain all unique species for the given filters.
    Includes informative console output of total count found.
    """
    print('\n==================================================')
    print(' 3. SPECIES INVENTORY EXTRACTION')
    print('==================================================')
    print('[INFO] Fetching unique species list from GBIF Occurrence API...')
    
    params = {
        'taxonKey': taxon_key,
        'country': countries,
        'facet': 'speciesKey',
        'facetLimit': 50000,
        'limit': 0
    }
    
    if basis_of_record and basis_of_record != 'ALL':
        params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    if dataset_key and dataset_key != 'ALL':
        params['datasetKey'] = dataset_key
        
    if dataset_key and dataset_key != 'ALL':
        params['datasetKey'] = dataset_key
        
    if coord_filter == 'WITH_COORDINATES_ONLY':
        params['hasCoordinate'] = 'true'
    elif coord_filter == 'WITHOUT_COORDINATES_ONLY':
        params['hasCoordinate'] = 'false'

    try:
        response = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        species_facets = []
        for facet_block in data.get('facets', []):
            if facet_block.get('field') == 'SPECIES_KEY':
                species_facets = facet_block.get('counts', [])
                break
                
        species_keys = [str(item['name']) for item in species_facets if 'name' in item]
        total_found = len(species_keys)
        
        print('[INFO] Inventory Search Completed.')
        print(f'[INFO] Total unique species found in inventory: {total_found}')
        
        return species_keys

    except Exception as e:
        print(f'[ERROR] Failed to extract species inventory: {e}')
        return []


# ==============================================================================
# 4. TAXONOMY, METRICS & COORDINATES PER SPECIES
# ==============================================================================

def fetch_taxonomic_hierarchy(session, sp_key):
    """
    Retrieves full taxonomy hierarchy for a species key from GBIF Species API.
    Extracts kingdom, phylum, class, order, family, genus, species, scientificNameAuthorship.
    """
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


def fetch_territorial_metrics(session, sp_key, countries, basis_of_record, dataset_key, coord_filter):
    """
    Retrieves metrics for a species under exact active filters:
    1. total_territory_occurrences: Query with limit=0 reading data['count']
    2. first_year_recorded: Minimum year obtained from year facet
    3. last_year_recorded: Maximum year obtained from year facet
    Uses facet=year to compute metrics in a single efficient HTTP call.
    """
    params = {
        'speciesKey': sp_key,
        'country': countries,
        'facet': 'year',
        'facetLimit': 1000,
        'limit': 0
    }
    
    if basis_of_record and basis_of_record != 'ALL':
        params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    if dataset_key and dataset_key != 'ALL':
        params['datasetKey'] = dataset_key

    if coord_filter == 'WITH_COORDINATES_ONLY':
        params['hasCoordinate'] = 'true'
    elif coord_filter == 'WITHOUT_COORDINATES_ONLY':
        params['hasCoordinate'] = 'false'

    total_occurrences = 0
    first_year = None
    last_year = None

    try:
        res = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=20)
        if res.status_code == 200:
            data = res.json()
            total_occurrences = data.get('count', 0)
            
            for facet_block in data.get('facets', []):
                if facet_block.get('field') == 'YEAR':
                    years = []
                    for item in facet_block.get('counts', []):
                        val = str(item.get('name', '')).strip()
                        if val.isdigit():
                            y = int(val)
                            # Filter out unrealistic historical errors if any (e.g., year > 0)
                            if 0 < y <= datetime.now().year:
                                years.append(y)
                    if years:
                        first_year = min(years)
                        last_year = max(years)
                    break
    except Exception:
        total_occurrences = 0
        first_year = None
        last_year = None

    return {
        'total_territory_occurrences': total_occurrences,
        'first_year_recorded': first_year,
        'last_year_recorded': last_year
    }


def fetch_species_coordinates(session, sp_key, sp_name, countries, basis_of_record, dataset_key):
    """
    Fetches all decimal coordinates (latitude, longitude) for mapping if option 2.5 is active.
    Only queries records with valid coordinates (hasCoordinate=true).
    """
    params = {
        'speciesKey': sp_key,
        'country': countries,
        'hasCoordinate': 'true',
        'limit': 300
    }
    
    if basis_of_record and basis_of_record != 'ALL':
        params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    if dataset_key and dataset_key != 'ALL':
        params['datasetKey'] = dataset_key
        
    if dataset_key and dataset_key != 'ALL':
        params['datasetKey'] = dataset_key

    coords_list = []
    offset = 0
    max_records = 3000  # Cap per species for spatial performance

    while offset < max_records:
        params['offset'] = offset
        try:
            resp = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=20)
            if resp.status_code != 200:
                break
            data = resp.json()
            results = data.get('results', [])
            if not results:
                break
                
            for rec in results:
                lat = rec.get('decimalLatitude')
                lon = rec.get('decimalLongitude')
                if lat is not None and lon is not None:
                    coords_list.append({
                        'species': sp_name,
                        'latitude': lat,
                        'longitude': lon
                    })
                    
            if len(results) < params['limit']:
                break
            offset += params['limit']
        except Exception:
            break

    return coords_list


# ==============================================================================
# 5. WORKFLOW EVALUATION & LOGGING HELPERS
# ==============================================================================

def log_error(error_log_path, species_key, stage, error_type, details):
    """Logs workflow exceptions to gbiflow_error_log.csv in a thread-safe manner."""
    file_exists = os.path.exists(error_log_path)
    try:
        with open(error_log_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(['timestamp', 'species_key', 'workflow_stage', 'error_type', 'error_details'])
            writer.writerow([
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                species_key or 'N/A',
                stage,
                error_type,
                str(details).replace('\n', ' ')
            ])
    except Exception as e:
        print(f'[ERROR] Failed to write error log: {e}')


def evaluate_single_species(session, sp_key, region_name, countries, bor_selected, dataset_key, coord_filter, generate_coords, error_log_path):
    """
    Evaluates taxonomy and metrics for a single species key.
    Returns result dictionary and optional coordinates list.
    """
    try:
        # 1. Fetch Taxonomy
        taxonomy = fetch_taxonomic_hierarchy(session, sp_key)
        
        # 2. Fetch Metrics
        metrics = fetch_territorial_metrics(session, sp_key, countries, bor_selected, dataset_key, coord_filter)
        
        record = {
            'speciesKey': sp_key,
            'kingdom': taxonomy['kingdom'],
            'phylum': taxonomy['phylum'],
            'class': taxonomy['class'],
            'order': taxonomy['order'],
            'family': taxonomy['family'],
            'genus': taxonomy['genus'],
            'species': taxonomy['species'],
            'scientificNameAuthorship': taxonomy['scientificNameAuthorship'],
            'surveyed_territory': region_name,
            'basis_of_record': bor_selected,
            'dataset_key': dataset_key,
            'coordinates_filter': coord_filter,
            'total_territory_occurrences': metrics['total_territory_occurrences'],
            'first_year_recorded': metrics['first_year_recorded'],
            'last_year_recorded': metrics['last_year_recorded']
        }

        # 3. Fetch optional coordinates
        coords = []
        if generate_coords:
            coords = fetch_species_coordinates(session, sp_key, taxonomy['species'], countries, bor_selected, dataset_key)

        return record, coords, None

    except Exception as e:
        log_error(error_log_path, sp_key, 'SPECIES_EVALUATION', type(e).__name__, str(e))
        return None, [], e


def generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, dataset_key, coord_filter, total_species, user_email):
    """
    Generates a gbiflow_citation_metadata.txt file in the output folder containing execution metadata,
    GBIF data citation standard with execution year, and placeholder for script/paper publication.
    """
    exec_year = datetime.now().year
    citation_path = os.path.join(output_dir, 'gbiflow_citation_metadata.txt')
    content = f"""==============================================================================
GBIFlow v1.0 - CITATION & METADATA
==============================================================================
Execution Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}
Contact Email: {user_email}

WORKFLOW PARAMETERS:
  - Taxonomic Group: {taxon_name}
  - Surveyed Territory: {region_name}
  - Basis of Record Filter: {bor_selected}
  - Dataset Filter: {dataset_key}
  - Coordinates Filter: {coord_filter}
  - Total Unique Species Inventory: {total_species}

LICENSE & USE TERMS:
  - License: MIT License

HOW TO CITE THIS WORKFLOW & METHODOLOGY:
  Romano, G.M. & Pérez Gorjón, S. {exec_year}. GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:

RECOMMENDED GBIF DATA CITATION STANDARD:
  GBIF.org ({exec_year}), GBIF Occurrence API Download.
  (Note: Always cite GBIF occurrence data using the execution year corresponding to the run: {exec_year})
==============================================================================
"""
    try:
        with open(citation_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f'[INFO] Citation & Metadata file generated: {citation_path}')
    except Exception as e:
        print(f'[WARNING] Failed to generate citation file: {e}')


# ==============================================================================
# 6. PARALLEL BATCH PROCESSING & CHECKPOINT MANAGEMENT
# ==============================================================================

def process_species_batch(session, species_keys, region_name, countries, bor_selected, dataset_key, coord_filter, generate_coords, output_dir, user_email="N/A", taxon_name="N/A", max_workers=4, request_delay=0.2, initial_processed_keys=None, previous_elapsed_time=0.0):
    """
    Executes parallel species processing with a maximum of 4 workers.
    Includes checkpoint persistence and automatic resume capability.
    """
    print('\n==================================================')
    print(' 5. PARALLEL PROCESSING & CHECKPOINT MANAGEMENT')
    print('==================================================')
    
    start_time = time.time()

    # Define output file paths
    results_csv = os.path.join(output_dir, 'gbiflow_results.csv')
    checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
    error_log_csv = os.path.join(output_dir, 'gbiflow_error_log.csv')
    coords_csv = os.path.join(output_dir, 'gbiflow_results_coordinates.csv')

    # Generate citation metadata file with execution year
    generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, dataset_key, coord_filter, len(species_keys), user_email)

    # Initialize processed keys
    processed_keys = set(initial_processed_keys) if initial_processed_keys else set()

    # Filter remaining keys to process
    pending_keys = [k for k in species_keys if k not in processed_keys]
    total_total = len(species_keys)
    total_pending = len(pending_keys)
    
    print(f'[INFO] Total inventory size: {total_total} species.')
    print(f'[INFO] Species pending processing: {total_pending} species.')

    if not pending_keys:
        print('[INFO] All species in inventory have already been processed according to checkpoint.')
        return

    # Prepare main CSV header if file doesn't exist
    if not os.path.exists(results_csv):
        with open(results_csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'speciesKey', 'kingdom', 'phylum', 'class', 'order', 'family',
                'genus', 'species', 'scientificNameAuthorship', 'surveyed_territory',
                'basis_of_record', 'dataset_key', 'coordinates_filter', 'total_territory_occurrences',
                'first_year_recorded', 'last_year_recorded'
            ])
            writer.writeheader()

    # Prepare coordinates CSV header if active and not exists
    if generate_coords and not os.path.exists(coords_csv):
        with open(coords_csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['species', 'latitude', 'longitude'])
            writer.writeheader()

    # Execute ThreadPoolExecutor
    processed_count = len(processed_keys)
    batch_size = 20

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for i in range(0, total_pending, batch_size):
            chunk_keys = pending_keys[i:i + batch_size]
            future_to_key = {
                executor.submit(
                    evaluate_single_species, session, sp_k, region_name, countries, bor_selected, dataset_key, coord_filter, generate_coords, error_log_csv
                ): sp_k for sp_k in chunk_keys
            }

            for future in as_completed(future_to_key):
                sp_k = future_to_key[future]
                try:
                    record, coords, err = future.result()
                    if record:
                        # Append record to main CSV
                        with open(results_csv, 'a', newline='', encoding='utf-8') as f:
                            writer = csv.DictWriter(f, fieldnames=list(record.keys()))
                            writer.writerow(record)
                        
                        # Append coordinates if available
                        if generate_coords and coords:
                            with open(coords_csv, 'a', newline='', encoding='utf-8') as f:
                                writer = csv.DictWriter(f, fieldnames=['species', 'latitude', 'longitude'])
                                writer.writerows(coords)
                        
                        processed_keys.add(sp_k)

                except Exception as ex:
                    log_error(error_log_csv, sp_k, 'THREAD_EXECUTION', type(ex).__name__, str(ex))

                time.sleep(request_delay)

            processed_count += len(chunk_keys)
            
            # Save checkpoint state incrementally
            current_session_elapsed = time.time() - start_time
            total_accumulated_time = previous_elapsed_time + current_session_elapsed
            try:
                with open(checkpoint_json, 'w', encoding='utf-8') as f:
                    json.dump({
                        'processed_keys': list(processed_keys),
                        'total_species_keys': species_keys,
                        'parameters': {
                            'taxon_name': taxon_name,
                            'region_name': region_name,
                            'countries_list': countries,
                            'bor_selected': bor_selected,
                            'dataset_key': dataset_key,
                            'coord_filter': coord_filter,
                            'generate_coords': generate_coords
                        },
                        'elapsed_time_seconds': total_accumulated_time,
                        'timestamp': datetime.now().isoformat()
                    }, f)
            except Exception as e:
                print(f'[WARNING] Checkpoint save failed: {e}')

            print(f'[PROGRESS] Processed {processed_count}/{total_total} species ({processed_count/total_total*100:.1f}% completed).')

    # Calculate final total occurrences & processing time
    total_occurrences_count = 0
    if os.path.exists(results_csv):
        try:
            with open(results_csv, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    try:
                        total_occurrences_count += int(row.get('total_territory_occurrences', 0))
                    except (ValueError, TypeError):
                        pass
        except Exception:
            pass

    final_total_time = previous_elapsed_time + (time.time() - start_time)
    minutes = int(final_total_time // 60)
    seconds = int(final_total_time % 60)
    time_str = f"{minutes}m {seconds}s" if minutes > 0 else f"{seconds}s"

    print('\n==================================================')
    print(' WORKFLOW EXECUTION COMPLETE!')
    print('==================================================')
    print(f'[SUMMARY] Total Unique Species Surveyed: {len(processed_keys):,}')
    print(f'[SUMMARY] Total Occurrences Retrieved: {total_occurrences_count:,}')
    print(f'[SUMMARY] Total Processing Time: {time_str}')
    print('--------------------------------------------------')
    print(f'[OUTPUT] Main Dataset: {results_csv}')
    print(f'[OUTPUT] Checkpoint File: {checkpoint_json}')
    print(f'[OUTPUT] Error Log File: {error_log_csv}')
    print(f'[OUTPUT] Citation & Metadata File: {os.path.join(output_dir, "gbiflow_citation_metadata.txt")}')
    if generate_coords:
        print(f'[OUTPUT] Supplementary Coordinates CSV: {coords_csv}')
    print('\n[CITATION NOTICE] When citing GBIF data, use the execution year dynamically generated in gbiflow_citation_metadata.txt.')
    print('\nThank you for using GBIFlow! If this workflow assists your research, please remember to cite us (see details in gbiflow_citation_metadata.txt). Happy researching!')


# ==============================================================================
# MAIN WORKFLOW CONTROLLER
# ==============================================================================

def main():
    print('==================================================')
    print(' GBIFlow v1.0')
    print('==================================================')
    print('Hello fellow scientist! Welcome to GBIFlow, your interactive gateway to global biodiversity data extraction.')
    print('Please follow the instructions below to configure your scientific data fetch pipeline.\n')

    # Step 0: Storage Setup
    output_dir = setup_environment_and_drive()

    # Step 0.5: Checkpoint Detection at Start
    has_checkpoint, ckpt_data = check_and_prompt_checkpoint(output_dir)

    if has_checkpoint:
        # Resume mode: Load credentials then jump directly to processing
        session, user_email = setup_session_and_credentials()
        
        species_keys = ckpt_data.get('total_species_keys', [])
        processed_keys = ckpt_data.get('processed_keys', [])
        params = ckpt_data.get('parameters', {})
        previous_elapsed_time = float(ckpt_data.get('elapsed_time_seconds', 0.0))

        taxon_name = params.get('taxon_name', 'Saved Taxon')
        region_name = params.get('region_name', 'Saved Region')
        countries_list = params.get('countries_list', [])
        bor_selected = params.get('bor_selected', 'ALL')
        dataset_key = params.get('dataset_key', None)
        coord_filter = params.get('coord_filter', 'ALL')
        generate_coords = params.get('generate_coords', False)

        print('\n==================================================')
        print(' RESTORED WORKFLOW PARAMETERS')
        print('==================================================')
        print(f'  - Taxonomic Group: {taxon_name}')
        print(f'  - Surveyed Territory: {region_name}')
        print(f'  - Basis of Record: {bor_selected}')
        print(f'  - Dataset Filter: {dataset_key}')
        print(f'  - Coordinates Filter: {coord_filter}')
        print(f'  - Generate Supplementary Coordinates CSV: {generate_coords}')
        print(f'  - Species Processed So Far: {len(processed_keys)} / {len(species_keys)}')

        process_species_batch(
            session=session,
            species_keys=species_keys,
            region_name=region_name,
            countries=countries_list,
            bor_selected=bor_selected,
            dataset_key=dataset_key,
            coord_filter=coord_filter,
            generate_coords=generate_coords,
            output_dir=output_dir,
            user_email=user_email,
            taxon_name=taxon_name,
            max_workers=4,
            request_delay=0.2,
            initial_processed_keys=processed_keys,
            previous_elapsed_time=previous_elapsed_time
        )
        return

    # Normal Mode: Interactive Setup
    # Step 1: Session & User-Agent Setup
    session, user_email = setup_session_and_credentials()

    # Step 2: Menus Selection
    taxon_key, taxon_name = select_taxonomic_group()
    region_name, countries_list = select_geographic_region()
    bor_selected = select_basis_of_record()
    dataset_key = select_dataset_filter()
    coord_filter = select_coordinates_filter()
    generate_coords = select_supplementary_mapping_file()

    # Step 3: Fetch Species Inventory
    species_keys = fetch_species_inventory(session, taxon_key, countries_list, bor_selected, dataset_key, coord_filter)

    if not species_keys:
        print('[WARNING] No species found matching the selected criteria. Exiting workflow.')
        return

    # Step 4: Confirmation Prompt before starting batch processing & output generation
    proceed = confirm_execution_start(len(species_keys), output_dir)
    if proceed == 'cancel':
        print('[INFO] Execution cancelled by user. Exiting without generating output files.')
        return
    elif proceed == 'save_later':
        # Save initial checkpoint and exit
        checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
        try:
            with open(checkpoint_json, 'w', encoding='utf-8') as f:
                json.dump({
                    'processed_keys': [],
                    'total_species_keys': species_keys,
                    'parameters': {
                        'taxon_key': taxon_key,
                        'taxon_name': taxon_name,
                        'region_name': region_name,
                        'countries_list': countries_list,
                        'bor_selected': bor_selected,
                        'dataset_key': dataset_key,
                        'coord_filter': coord_filter,
                        'generate_coords': generate_coords
                    },
                    'elapsed_time_seconds': 0,
                    'timestamp': datetime.now().isoformat()
                }, f)
            print(f'[CHECKPOINT] Initial checkpoint saved to {checkpoint_json}. You can resume execution anytime!')
        except Exception as e:
            print(f'[WARNING] Failed to save checkpoint: {e}')
        return

    # Step 5: Parallel Extraction and Output File Writing
    process_species_batch(
        session=session,
        species_keys=species_keys,
        region_name=region_name,
        countries=countries_list,
        bor_selected=bor_selected,
        dataset_key=dataset_key,
        coord_filter=coord_filter,
        generate_coords=generate_coords,
        output_dir=output_dir,
        user_email=user_email,
        taxon_name=taxon_name,
        max_workers=4,
        request_delay=0.2
    )

if __name__ == '__main__':
    main()
