# GBIFlow v1.0
# Interactive Python script for Desktop execution (Portable)
# Compliant with GBIF API policies and User-Agent standards
# ==============================================================================
# SCRIPT METADATA & ACADEMIC CITATION REFERENCE
# ==============================================================================
# Script Name: GBIFlow_v1.0_desktop.py
# Version: 1.0
# License: MIT License
#
# HOW TO CITE THIS WORKFLOW & METHODOLOGY:
#   Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:
#
# RECOMMENDED DATA CITATION (GBIF Policy):
#   GBIF.org (2026), GBIF Occurrence API Download.
# ==============================================================================

import os
import sys
import hashlib
import getpass
import time
import json
import csv
import re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import gbiflow_reproducibility as repro

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

# API Base Endpoints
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


def getpass_masked(prompt='Please enter your GBIF password: ', mask='*'):
    """
    Reads password input from terminal with visual feedback (asterisks '*').
    Handles Windows (msvcrt) and Unix/macOS (termios/tty).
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
                if ch == b'\x03':
                    raise KeyboardInterrupt
                if ch in (b'\r', b'\n'):
                    print()
                    break
                elif ch in (b'\x08', b'\x7f'):
                    if password:
                        password.pop()
                        sys.stdout.write('\b \b')
                        sys.stdout.flush()
                elif ch in (b'\x00', b'\xe0'):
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
                    if ch == '\x03':
                        raise KeyboardInterrupt
                    if ch in ('\r', '\n'):
                        sys.stdout.write('\r\n')
                        sys.stdout.flush()
                        break
                    elif ch in ('\x08', '\x7f'):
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


# ==============================================================================
# GBIF API VALIDATION FUNCTIONS & CUSTOM COLLECTOR
# ==============================================================================

def validate_gbif_taxon(session, input_str):
    """Validates a taxonKey (numeric) or taxon scientific name against GBIF API."""
    input_clean = input_str.strip()
    if not input_clean:
        return False, None, "Taxon input cannot be empty."
    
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
                return False, None, f"taxonKey '{input_clean}' not found in GBIF backbone."
        except Exception as e:
            return False, None, f"Network error validating taxonKey: {e}"
    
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
                return False, None, f"No taxon match found in GBIF for name '{input_clean}'."
        else:
            return False, None, f"Error searching taxon name '{input_clean}'."
    except Exception as e:
        return False, None, f"Network error searching taxon name: {e}"


def validate_gbif_country(session, iso_code):
    """Validates 2-letter country ISO code against GBIF Country API."""
    code = iso_code.strip().upper()
    if len(code) != 2 or not code.isalpha():
        return False, None, "ISO country code must be exactly 2 letters (e.g., MX, ES, US)."
    
    url = NODE_COUNTRY_URL + code
    try:
        resp = session.get(url, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            title = data.get('title', code)
            return True, code, f"{title} (ISO: {code})"
        else:
            return False, None, f"Country ISO code '{code}' is not recognized by GBIF."
    except Exception as e:
        return False, None, f"Network error validating country ISO '{code}': {e}"


def validate_gbif_dataset(session, dataset_key):
    """Validates a datasetKey UUID against GBIF Dataset API."""
    key = dataset_key.strip()
    if not key:
        return False, None, "datasetKey cannot be empty."
    
    url = DATASET_INFO_URL + key
    try:
        resp = session.get(url, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            title = data.get('title', key)
            return True, key, f"\"{title}\" (Key: {key[:8]}...)"
        else:
            return False, None, f"datasetKey '{key}' not found in GBIF registry."
    except Exception as e:
        return False, None, f"Network error validating datasetKey '{key}': {e}"


def validate_gbif_occurrence_field(session, field_name):
    """Validates a column field name against recognized GBIF occurrence Darwin Core fields."""
    clean = field_name.strip()
    clean_lower = clean.lower()
    
    if clean_lower in KNOWN_GBIF_FIELDS:
        official_name = KNOWN_GBIF_FIELDS[clean_lower]
        return True, official_name, f"Standard GBIF Occurrence Field '{official_name}'"
    
    try:
        resp = session.get(OCCURRENCE_SEARCH_URL, params={'limit': 1}, timeout=15)
        if resp.status_code == 200:
            results = resp.json().get('results', [])
            if results and clean in results[0]:
                return True, clean, f"GBIF Occurrence Field '{clean}' (Verified live)"
    except Exception:
        pass

    return False, None, f"Field '{clean}' is not a recognized GBIF Occurrence / Darwin Core field name."


def collect_custom_values(session, field_label, prompt_entry, validator_func):
    """
    Interactively collects and validates up to 10 custom values for a given field.
    Provides live GBIF API validation feedback and enforces the 10-item maximum limit.
    """
    print(f'\n--- CUSTOM {field_label.upper()} SELECTION (Max 10 items) ---')
    collected_keys = []
    collected_names = []

    while len(collected_keys) < 10:
        item_idx = len(collected_keys) + 1
        raw_val = input(f'Enter custom {field_label} #{item_idx}: ').strip()
        
        is_valid, key_val, desc_msg = validator_func(session, raw_val)
        if is_valid:
            if key_val in collected_keys:
                print(f"[WARNING] '{key_val}' has already been added to your selection.")
            else:
                collected_keys.append(key_val)
                collected_names.append(desc_msg)
                print(f"[VALIDATED] Successfully added: {desc_msg}")
        else:
            print(f"[ERROR] Validation failed: {desc_msg}")
            continue

        if len(collected_keys) == 10:
            print('\n[INFO] Maximum limit of 10 custom values reached.')
            break

        while True:
            add_more = input(f'Would you like to add another custom {field_label}? (y/n): ').strip().lower()
            if add_more in ['y', 'n']:
                break
            print("[ERROR] Invalid input. Please enter 'y' or 'n'.")

        if add_more == 'n':
            break

    print(f'[FINAL SELECTION] Total custom {field_label}s configured: {len(collected_keys)}')
    return collected_keys, collected_names



def check_local_file_checksum():
    """
    Calculates local binary SHA-256 checksum at startup.
    Handles private repositories and offline execution seamlessly.
    """
    print('')
    print('==================================================')
    print(' BINARY CHECKSUM VERIFICATION (SHA-256)')
    print('==================================================')
    try:
        p = sys.executable if getattr(sys, 'frozen', False) else __file__
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                h.update(chunk)
        local_hash = h.hexdigest().lower()
        print(f'[CHECKSUM] Local SHA-256: {local_hash}')
    except Exception as e:
        print(f'[CHECKSUM] Note: {e}')


# ==============================================================================
# 0. ENVIRONMENT & STORAGE SETUP (PORTABLE / DESKTOP)
# ==============================================================================


def wait_for_exit():
    """Keeps terminal window open on desktop until user presses a key."""
    print('\n==================================================')
    print(' Press Enter (or any key) to exit the application...')
    print('==================================================')
    try:
        if sys.platform == 'win32':
            import msvcrt
            msvcrt.getch()
        else:
            input()
    except Exception:
        try:
            input()
        except Exception:
            pass


def setup_environment_and_drive(verification=False):
    """Configures default output folder in system Downloads (~/Downloads/GBIFlow_Output)."""
    print('')
    print('==================================================')
    print(' 0. LOCAL STORAGE & ENVIRONMENT SETUP (DESKTOP)')
    print('==================================================')
    
    downloads_path = os.path.join(os.path.expanduser('~'), 'Downloads', 'GBIFlow_Output')
    print(f'[INFO] Default local output directory: {downloads_path}')
    
    custom_path = input('Press Enter to use default directory or type a custom folder path: ').strip()
    target_dir = custom_path if custom_path else downloads_path

    if verification:
        output_dir = repro.new_verification_directory(target_dir)
    else:
        output_dir = repro.reserve_output_directory(target_dir)
    print(f'[INFO] Output directory set to: {os.path.abspath(output_dir)}')
    return output_dir


# ==============================================================================
# 1. NETWORK & CREDENTIALS SETUP
# ==============================================================================

def setup_session_and_credentials():
    """Configures HTTP Session with retry capabilities and authenticates GBIF credentials."""
    print('')
    print('==================================================')
    print(' 1. NETWORK & CREDENTIALS SETUP')
    print('==================================================')
    
    session = requests.Session()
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
# 2. INTERACTIVE SELECTION MENUS
# ==============================================================================

def select_taxonomic_group(session, resolved_names=None):
    """Menu 2.1: Select Taxonomic Group with GBIF API validation for custom taxa."""
    print('\n=== TAXONOMIC GROUP SELECTION ===')
    print('1. Animalia')
    print('2. Archaea')
    print('3. Bacteria')
    print('4. Chromista')
    print('5. Fungi')
    print('6. Plantae')
    print('7. Viruses')
    print('8. Custom Taxon (Up to 10 validated taxonKeys or taxon names)')

    kingdom_map = {
        '1': (['1'], 'Animalia'),
        '2': (['2'], 'Archaea'),
        '3': (['3'], 'Bacteria'),
        '4': (['4'], 'Chromista'),
        '5': (['5'], 'Fungi'),
        '6': (['6'], 'Plantae'),
        '7': (['7'], 'Viruses')
    }

    while True:
        choice = input('\nSelect taxonomic group (1-8): ').strip()
        if choice in kingdom_map:
            keys, name = kingdom_map[choice]
            if resolved_names is not None:
                resolved_names.append(name)
            print(f'[SELECTED] Taxonomic Group: {name}')
            return keys, name
        elif choice == '8':
            keys, names = collect_custom_values(session, 'taxon', 'taxonKey or scientific name', validate_gbif_taxon)
            if keys:
                if resolved_names is not None:
                    resolved_names.extend(names)
                label_name = f"Custom_Taxa_{len(keys)}_items"
                return keys, label_name
            print('[ERROR] At least one valid custom taxon is required.')
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select (1-8).")


def select_geographic_region(session):
    """Menu 2.2: Select Geographic Region with GBIF API validation for custom ISO codes."""
    print('\n=== GEOGRAPHIC REGION SELECTION ===')
    print('1. Africa')
    print('2. Asia')
    print('3. Europe')
    print('4. Latin America & Caribbean')
    print('5. North America')
    print('6. Oceania')
    print('7. Custom Country ISO Code(s) (Up to 10 validated 2-letter ISO codes)')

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
            iso_list, desc_list = collect_custom_values(session, 'country ISO code', '2-letter country ISO', validate_gbif_country)
            if iso_list:
                name = f"Custom_{'_'.join(iso_list)}"
                return name, iso_list
            print('[ERROR] At least one valid country ISO code is required.')
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select (1-7).")


def select_basis_of_record():
    """Menu 2.3: Select Basis of Record."""
    print('\n=== BASIS OF RECORD SELECTION ===')
    print('1. FOSSIL_SPECIMEN (Fossil record)')
    print('2. HUMAN_OBSERVATION (iNaturalist, eBird, visual observation)')
    print('3. LIVING_SPECIMEN (Botanical gardens, living collections)')
    print('4. MACHINE_OBSERVATION (Camera traps, audio recorders, GPS)')
    print('5. MATERIAL_SAMPLE (DNA, tissue, environmental sample)')
    print('6. PRESERVED_SPECIMEN (Museum / Herbaria Specimen)')
    print('7. ALL (No basisOfRecord filter applied)')

    bor_map = {
        '1': 'FOSSIL_SPECIMEN', '2': 'HUMAN_OBSERVATION', '3': 'LIVING_SPECIMEN',
        '4': 'MACHINE_OBSERVATION', '5': 'MATERIAL_SAMPLE', '6': 'PRESERVED_SPECIMEN',
        '7': 'ALL'
    }

    while True:
        choice = input('\nSelect basis of record (1-7): ').strip()
        if choice in bor_map:
            selected = bor_map[choice]
            print(f'[SELECTED] Basis of Record: {selected}')
            return selected
        print(f"[ERROR] Invalid option '{choice}'. Please select (1-7).")


def select_coordinates_filter():
    """Menu 2.4: Select Coordinates Filter."""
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
        print(f"[ERROR] Invalid option '{choice}'. Please select (1-3).")


def select_supplementary_csv_preset(session):
    """
    Menu 2.5: Supplementary CSV Output Presets & Custom Field Selection.
    Offers presets for SDM / MaxEnt modeling, Museum/Ecological audit, or Custom (up to 10 fields).
    """
    print('\n=== SUPPLEMENTARY CSV OUTPUT SELECTION ===')
    print('Do you want to generate an additional supplementary occurrence CSV?')
    print('1. NO (Only generate the main species inventory dataset)')
    print('2. PRESET: Species Distribution Modeling / SDM (speciesKey, species, decimalLatitude, decimalLongitude, coordinateUncertaintyInMeters, year)')
    print('3. PRESET: Museum & Ecological Audit (gbifID, species, basisOfRecord, eventDate, countryCode, stateProvince, locality, decimalLatitude, decimalLongitude, datasetKey)')
    print('4. CUSTOM: Build custom output table (Up to 10 validated GBIF occurrence fields)')

    preset_sdm = repro.PRESETS['SDM_Preset']
    preset_audit = repro.PRESETS['Audit_Preset']

    while True:
        choice = input('\nSelect supplementary CSV option (1-4): ').strip()
        if choice == '1':
            print('[SELECTED] Supplementary CSV: NONE')
            return False, [], "NONE"
        elif choice == '2':
            print('[SELECTED] Supplementary CSV: SDM / MaxEnt Preset (6 columns)')
            return True, preset_sdm, "SDM_Preset"
        elif choice == '3':
            print('[SELECTED] Supplementary CSV: Museum & Ecological Audit Preset (10 columns)')
            return True, preset_audit, "Audit_Preset"
        elif choice == '4':
            fields, names = collect_custom_values(session, 'occurrence field', 'Darwin Core field name (e.g. elevation, recordedBy)', validate_gbif_occurrence_field)
            if fields:
                if 'species' not in fields:
                    fields.insert(0, 'species')
                print(f'[SELECTED] Supplementary CSV: Custom ({len(fields)} columns configured)')
                return True, fields, "Custom"
            print('[ERROR] At least one valid field is required for custom output.')
        else:
            print(f"[ERROR] Invalid option '{choice}'. Please select (1-4).")


# ==============================================================================
# 3. SPECIES INVENTORY & METRICS EXTRACTION
# ==============================================================================

def fetch_species_inventory(session, taxon_keys, countries, basis_of_record, coord_filter, run=None):
    """Queries GBIF API to obtain all unique species for the given filters."""
    print('\n==================================================')
    print(' 3. SPECIES INVENTORY EXTRACTION')
    print('==================================================')
    print('[INFO] Fetching unique species list from GBIF Occurrence API...')
    
    all_species_keys = set()

    for t_key in taxon_keys:
        params = {
            'taxonKey': t_key,
            'country': countries,
            'facet': 'speciesKey',
            'facetLimit': repro.INVENTORY_FACET_LIMIT,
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
            if run:
                data = repro.checked_response(response, 'inventory', 'count', int)
            else:
                response.raise_for_status()
                data = response.json()
            if run and repro.checked_facets(data, 'SPECIES_KEY', repro.INVENTORY_FACET_LIMIT):
                run.record_error('inventory_facet_limit_reached', species_key=t_key)
            
            for facet_block in data.get('facets', []):
                if facet_block.get('field') == 'SPECIES_KEY':
                    for item in facet_block.get('counts', []):
                        if 'name' in item:
                            all_species_keys.add(str(item['name']))
                    break
        except Exception as e:
            if run:
                run.record_error('inventory_request_failed', e, t_key)
            print(f'[ERROR] Failed extracting inventory for taxonKey {t_key}: {e}')

    species_keys = list(all_species_keys)
    print('[INFO] Inventory Search Completed.')
    print(f'[INFO] Total unique species found across selected filters: {len(species_keys)}')
    return species_keys


def fetch_taxonomic_hierarchy(session, sp_key, run=None):
    """Retrieves full taxonomy hierarchy for a species key from GBIF Species API."""
    target_url = SPECIES_INFO_URL + str(sp_key)
    try:
        resp = session.get(target_url, timeout=20)
        if run or resp.status_code == 200:
            data = repro.checked_response(resp, 'taxonomy') if run else resp.json()
            if run:
                repro.check_taxonomy(data, sp_key)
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
    except Exception as error:
        if run:
            raise repro.query_failure('taxonomy_request_failed', error) from error

    return {
        'kingdom': 'Unassigned', 'phylum': 'Unassigned', 'class': 'Unassigned',
        'order': 'Unassigned', 'family': 'Unassigned', 'genus': 'Unassigned',
        'species': 'Unassigned', 'scientificNameAuthorship': ''
    }


def fetch_territorial_metrics(session, sp_key, countries, basis_of_record, coord_filter, run=None):
    """Retrieves occurrences count, first year, and last year recorded."""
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
        if run:
            total_occurrences = repro.checked_response(res_count, 'territorial_count', 'count', int)['count']
            if total_occurrences < 0:
                raise repro.QueryError('territorial_count_invalid_count')
        else:
            total_occurrences = res_count.json().get('count', 0) if res_count.status_code == 200 else 0
    except Exception as error:
        if run:
            raise repro.query_failure('territorial_count_request_failed', error) from error
        total_occurrences = 0

    params_first = {**base_params, 'limit': 1, 'sort': 'year,asc', 'hasYear': 'true'}
    first_year = None
    try:
        res_first = session.get(OCCURRENCE_SEARCH_URL, params=params_first, timeout=20)
        if run or res_first.status_code == 200:
            res = (repro.checked_results(res_first, 'first_year', 1)
                   if run else res_first.json().get('results', []))
            if res:
                first_year = res[0].get('year')
                if run and type(first_year) is not int:
                    raise repro.QueryError('first_year_invalid_year')
    except Exception as error:
        if run:
            raise repro.query_failure('first_year_request_failed', error) from error
        first_year = None

    params_last = {**base_params, 'limit': 1, 'sort': 'year,desc', 'hasYear': 'true'}
    last_year = None
    try:
        res_last = session.get(OCCURRENCE_SEARCH_URL, params=params_last, timeout=20)
        if run or res_last.status_code == 200:
            res = (repro.checked_results(res_last, 'last_year', 1)
                   if run else res_last.json().get('results', []))
            if res:
                last_year = res[0].get('year')
                if run and type(last_year) is not int:
                    raise repro.QueryError('last_year_invalid_year')
    except Exception as error:
        if run:
            raise repro.query_failure('last_year_request_failed', error) from error
        last_year = None

    return {
        'total_territory_occurrences': total_occurrences,
        'first_year_recorded': first_year,
        'last_year_recorded': last_year
    }


def fetch_supplementary_occurrences(session, sp_key, countries, basis_of_record, fields_list, run=None):
    """Fetches occurrences records extracting specified custom/preset columns."""
    params = {
        'speciesKey': sp_key,
        'country': countries,
        'hasCoordinate': 'true',
        'limit': repro.SUPPLEMENTARY_PAGE_SIZE
    }
    if basis_of_record and basis_of_record != 'ALL':
        params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    records_list = []
    offset = 0
    max_records = repro.SUPPLEMENTARY_MAX_RECORDS

    while offset < max_records:
        params['offset'] = offset
        try:
            resp = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=20)
            if run:
                results = repro.checked_results(resp, 'supplementary', params['limit'], offset)
            else:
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
        except Exception as error:
            if run:
                raise repro.query_failure('supplementary_request_failed', error) from error
            break

    return repro.stable_supplementary(records_list, fields_list) if run else records_list


def evaluate_single_species(session, sp_key, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, error_log_path, run=None):
    """Evaluates taxonomy, metrics, and supplementary data for a single species."""
    try:
        taxonomy = fetch_taxonomic_hierarchy(session, sp_key, run=run)
        metrics = fetch_territorial_metrics(session, sp_key, countries, bor_selected, coord_filter, run=run)
        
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
            supp_records = fetch_supplementary_occurrences(session, sp_key, countries, bor_selected, supp_fields, run=run)

        return record, supp_records, None
    except Exception as e:
        return None, [], e


# ==============================================================================
# 4. PARALLEL BATCH PROCESSING WITH AUTOMATIC FILE CHUNKING (50,000 ROWS MAX)
# ==============================================================================

def generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, coord_filter, total_species, user_email):
    """Generates gbiflow_citation_metadata.txt file."""
    exec_year = datetime.now().year
    citation_path = os.path.join(output_dir, 'gbiflow_citation_metadata.txt')
    clean_taxon_name = re.sub(r'\s*\([^)]*taxonKey[^)]*\)', '', str(taxon_name)).strip()
    clean_taxon_name = clean_taxon_name.split(' (')[0].strip()
    content = f"""==============================================================================
GBIFlow v1.0 - CITATION & METADATA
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
  Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI:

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
        print(f'[INFO] Citation & Metadata file generated: {citation_path}')
    except Exception as e:
        print(f'[WARNING] Failed generating citation metadata: {e}')


def process_species_batch(session, species_keys, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, output_dir, user_email="N/A", taxon_name="N/A", max_workers=4, request_delay=0.2, run=None):
    """
    Executes parallel species processing with automatic 50,000-row CSV file chunking.
    Safely creates gbiflow_results_part1.csv, part2.csv... if size exceeds 50,000 rows.
    """
    print('\n==================================================')
    print(' 4. PARALLEL PROCESSING & AUTO-PARTITIONED OUTPUT')
    print('==================================================')
    print(f'[INFO] Maximum rows per file limit: {MAX_ROWS_PER_FILE} (Optimized for AI tools, Sheets & Excel)')

    checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
    error_log_csv = os.path.join(output_dir, 'gbiflow_error_log.csv')
    
    generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, coord_filter, len(species_keys), user_email)

    processed_keys = set()
    if os.path.exists(checkpoint_json):
        try:
            with open(checkpoint_json, 'r', encoding='utf-8') as f:
                ckpt = json.load(f)
                processed_keys = set(ckpt.get('processed_keys', []))
            if processed_keys:
                print(f'[CHECKPOINT] Resuming execution. Already processed: {len(processed_keys)} species.')
        except Exception:
            pass

    if run:
        run.identified = len(species_keys)
        if os.path.exists(checkpoint_json) or repro.scientific_paths(output_dir):
            run.record_error('unverified_resume')
        species_keys = sorted(species_keys, key=lambda key: (int(key), key))

    pending_keys = [k for k in species_keys if k not in processed_keys]
    total_total = len(species_keys)
    total_pending = len(pending_keys)

    if not pending_keys and (not run or os.path.exists(checkpoint_json)):
        print('[INFO] All species in inventory have already been processed according to checkpoint.')
        return

    main_part = 1
    main_rows = 0
    main_fieldnames = repro.MAIN_COLUMNS
    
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

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for i in range(0, total_pending, batch_size):
            chunk_keys = pending_keys[i:i + batch_size]
            future_to_key = {
                executor.submit(
                    evaluate_single_species, session, sp_k, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, error_log_csv, run
                ): sp_k for sp_k in chunk_keys
            }

            for future in (future_to_key if run else as_completed(future_to_key)):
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
                        if run:
                            run.record_species(record['total_territory_occurrences'])
                    elif run:
                        run.record_error('species_processing_failed', err, sp_k)
                except Exception as error:
                    if run:
                        run.record_error('csv_write_failed', error, sp_k)

                time.sleep(request_delay)

            processed_count += len(chunk_keys)
            
            try:
                with open(checkpoint_json, 'w', encoding='utf-8') as f:
                    json.dump({'processed_keys': list(processed_keys), 'timestamp': datetime.now().isoformat()}, f)
            except Exception as error:
                if run:
                    run.record_error('checkpoint_write_failed', error)

            print(f'[PROGRESS] Processed {processed_count}/{total_total} species ({processed_count/total_total*100:.1f}% completed).')

    final_main_path = os.path.join(output_dir, 'gbiflow_results.csv')
    p1 = get_main_csv_path(1)
    if main_part == 1 and os.path.exists(p1):
        if os.path.exists(final_main_path):
            os.remove(final_main_path)
        os.rename(p1, final_main_path)
        print(f'[OUTPUT] Main Dataset: {final_main_path}')
    else:
        print(f'[OUTPUT] Main Dataset: Split across {main_part} files (e.g., gbiflow_results_part1.csv ... part{main_part}.csv)')

    if generate_supp:
        final_supp_path = os.path.join(output_dir, 'gbiflow_supplementary.csv')
        sp1 = get_supp_csv_path(1)
        if supp_part == 1 and os.path.exists(sp1):
            if os.path.exists(final_supp_path):
                os.remove(final_supp_path)
            os.rename(sp1, final_supp_path)
            print(f'[OUTPUT] Supplementary Dataset: {final_supp_path}')
        else:
            print(f'[OUTPUT] Supplementary Dataset: Split across {supp_part} files (max 50,000 rows each)')

    print('\n==================================================')
    print(' WORKFLOW EXECUTION INCOMPLETE' if run and run.errors else ' WORKFLOW EXECUTION COMPLETE!')
    print('==================================================')
    print('Thank you for using GBIFlow!')

    if run:
        return run.occurrences

    tot_occ = 0
    for fname in os.listdir(output_dir):
        if fname.startswith('gbiflow_results') and fname.endswith('.csv'):
            fpath = os.path.join(output_dir, fname)
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        val = row.get('total_territory_occurrences', 0)
                        if str(val).isdigit():
                            tot_occ += int(val)
            except Exception:
                pass
    return tot_occ


def run_extraction(session, user_email, output_dir, config, run=None):
    (taxon_keys, taxon_name, region_name, countries_list, bor_selected, coord_filter,
     generate_supp, supp_fields, _) = repro.extraction_settings(config)
    species_keys = fetch_species_inventory(
        session, taxon_keys, countries_list, bor_selected, coord_filter, run=run,
    )
    if not species_keys:
        print('[WARNING] No species found matching the selected criteria.')
        if run is None:
            return 0, 0

    total_occurrences = process_species_batch(
        session=session, species_keys=species_keys, region_name=region_name,
        countries=countries_list, bor_selected=bor_selected, coord_filter=coord_filter,
        generate_supp=generate_supp, supp_fields=supp_fields, output_dir=output_dir,
        user_email=user_email, taxon_name=taxon_name, run=run,
    ) or 0
    return len(species_keys), total_occurrences


def main():
    start_time = time.time()
    started_at = repro.utc_now()
    check_local_file_checksum()
    print('==================================================')
    print(' GBIFlow v1.0')
    print('==================================================')
    print('Welcome to GBIFlow - Scientific Biodiversity Inventorying & Extraction.\n')

    print('1. New extraction')
    print('2. Load certificate and repeat extraction')
    choice = input('Select an option [1]: ').strip()
    while choice not in ('', '1', '2'):
        choice = input('Enter 1 or 2 [1]: ').strip()

    original = None
    run = None
    if choice == '2':
        path = os.path.expanduser(input('Path to reproducibility certificate JSON: ').strip())
        try:
            original = repro.load_certificate(path, 'console', MAX_ROWS_PER_FILE)
        except repro.CertificateError as error:
            print(f'[{error.status}] {error}')
            output_dir = setup_environment_and_drive(verification=True)
            print(f'[OUTPUT] {repro.verification_error(output_dir, error)}')
            wait_for_exit()
            return
        print('\n' + repro.certificate_summary(original))
        if input('Repeat this extraction using current GBIF data? [y/N]: ').strip().lower() not in ('y', 'yes'):
            return
        output_dir = setup_environment_and_drive(verification=True)
        config = original['configuration']
        run = repro.ExtractionRun('console', __file__, config, started_at)
        save_certificate = True
    else:
        save_certificate = input('Generate reproducibility certificate? [Y/n]: ').strip().lower() not in ('n', 'no')
        output_dir = setup_environment_and_drive()

    total_species = total_occurrences = 0
    execution_status = 'COMPLETE'
    try:
        session, user_email = setup_session_and_credentials()
        if original is None:
            names = []
            taxon_keys, taxon_name = select_taxonomic_group(session, names)
            region_name, countries_list = select_geographic_region(session)
            bor_selected = select_basis_of_record()
            coord_filter = select_coordinates_filter()
            generate_supp, supp_fields, preset = select_supplementary_csv_preset(session)
            config = repro.configuration(
                'console', taxon_name, taxon_keys, region_name, countries_list, bor_selected,
                coord_filter, generate_supp, preset, supp_fields, MAX_ROWS_PER_FILE, names,
            )
            if save_certificate:
                run = repro.ExtractionRun('console', __file__, config, started_at)
        total_species, total_occurrences = run_extraction(session, user_email, output_dir, config, run)
    except (Exception, KeyboardInterrupt) as error:
        if run is None:
            raise
        run.record_error('execution_interrupted' if isinstance(error, KeyboardInterrupt) else 'execution_failed')
        print('[ERROR] Extraction did not finish.')
    finally:
        try:
            if run is not None:
                certificate, report = run.finish(output_dir, original, save_certificate)
                execution_status = certificate['results']['status']
                total_species, total_occurrences = run.identified, run.occurrences
                print(f'[OUTPUT] {os.path.join(output_dir, repro.CERTIFICATE_NAME)}')
                if report:
                    print(f"[{report['status']}] {os.path.join(output_dir, repro.VERIFICATION_NAME)}")
        except OSError:
            execution_status = 'INCOMPLETE'
            print('[ERROR] Could not write the certificate or verification report.')
        finally:
            if original is None:
                repro.release_output_directory(output_dir)

    elapsed_sec = time.time() - start_time
    hours, rem = divmod(int(elapsed_sec), 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        time_str = f"{hours}h {minutes}m {seconds}s"
    elif minutes > 0:
        time_str = f"{minutes}m {seconds}s"
    else:
        time_str = f"{seconds}s"

    print('\n==================================================')
    print(f' EXECUTION SUMMARY ({execution_status})')
    print('==================================================')
    print(f' - Total Species Identified   : {total_species}')
    print(f' - Total Occurrences Retrieved : {total_occurrences:,}')
    print(f' - Total Execution Time       : {elapsed_sec:.2f} seconds ({time_str})')
    print(f' - Destination Folder         : {os.path.abspath(output_dir)}')
    print('==================================================')

    wait_for_exit()

if __name__ == '__main__':
    main()
