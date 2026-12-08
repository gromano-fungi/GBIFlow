import os
import sys
import json
import base64
import csv
import re
import time
import io
import random
import threading
import queue
import webbrowser
import unicodedata
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import gbiflow_reproducibility as repro

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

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

def get_config_file_paths():
    paths = []
    if sys.platform == 'win32':
        base_dir = os.environ.get('APPDATA', os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming'))
    elif sys.platform == 'darwin':
        base_dir = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support')
    else:
        base_dir = os.environ.get('XDG_CONFIG_HOME', os.path.join(os.path.expanduser('~'), '.config'))
    
    app_dir = os.path.join(base_dir, 'GBIFlow')
    try:
        os.makedirs(app_dir, exist_ok=True)
        paths.append(os.path.join(app_dir, 'gbiflow_config.json'))
    except Exception:
        pass
    
    # Fallback home location
    paths.append(os.path.join(os.path.expanduser('~'), '.gbiflow_config.json'))
    return paths

CONFIG_FILE_PATH = get_config_file_paths()[0]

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

TAXON_PRESET_DATA = [
    (['1'], 'Animalia'),
    (['2'], 'Archaea'),
    (['3'], 'Bacteria'),
    (['4'], 'Chromista'),
    (['5'], 'Fungi'),
    (['6'], 'Plantae'),
    (['7'], 'Viruses')
]

REGION_PRESET_DATA = [
    ('Africa', ['AO', 'BF', 'BI', 'BJ', 'BW', 'CD', 'CF', 'CG', 'CI', 'CM', 'CV', 'DJ', 'DZ', 'EG', 'ER', 'ET', 'GA', 'GH', 'GM', 'GN', 'GQ', 'GW', 'KE', 'KM', 'LR', 'LS', 'LY', 'MA', 'MG', 'ML', 'MR', 'MU', 'MW', 'MZ', 'NA', 'NE', 'NG', 'RW', 'SC', 'SD', 'SL', 'SN', 'SO', 'SS', 'ST', 'SZ', 'TD', 'TG', 'TN', 'TZ', 'UG', 'ZA', 'ZM', 'ZW']),
    ('Asia', ['AF', 'AM', 'AZ', 'BD', 'BH', 'BN', 'BT', 'CN', 'CY', 'GE', 'ID', 'IL', 'IN', 'IQ', 'IR', 'JO', 'JP', 'KG', 'KH', 'KP', 'KR', 'KW', 'KZ', 'LA', 'LB', 'LK', 'MM', 'MN', 'MY', 'NP', 'OM', 'PH', 'PK', 'PS', 'QA', 'SA', 'SG', 'SY', 'TH', 'TJ', 'TL', 'TM', 'TW', 'UZ', 'VN', 'YE']),
    ('Europe', ['AD', 'AL', 'AT', 'BA', 'BE', 'BG', 'BY', 'CH', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GB', 'GR', 'HR', 'HU', 'IE', 'IS', 'IT', 'LI', 'LT', 'LU', 'LV', 'MC', 'MD', 'ME', 'MK', 'MT', 'NL', 'NO', 'PL', 'PT', 'RO', 'RS', 'SE', 'SI', 'SK', 'SM', 'UA', 'VA']),
    ('Latin America & Caribbean', ['AG', 'AR', 'BS', 'BB', 'BZ', 'BO', 'BR', 'CL', 'CO', 'CR', 'CU', 'DM', 'DO', 'EC', 'SV', 'GD', 'GT', 'GY', 'HT', 'HN', 'JM', 'MX', 'NI', 'PA', 'PY', 'PE', 'KN', 'LC', 'VC', 'SR', 'TT', 'UY', 'VE']),
    ('North America', ['CA', 'US', 'BM', 'GL', 'PM']),
    ('Oceania', ['AU', 'FJ', 'FM', 'KI', 'MH', 'NR', 'NZ', 'PW', 'PG', 'SB', 'TO', 'TV', 'VU', 'WS'])
]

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

SUPP_PRESET_DATA = [
    (False, repro.PRESETS['NONE'], 'NONE'),
    (True, repro.PRESETS['SDM_Preset'], 'SDM_Preset'),
    (True, repro.PRESETS['Audit_Preset'], 'Audit_Preset'),
    (True, [], 'Custom')
]

LANGUAGES = {
    'English (Default)': 'en',
    'Español': 'es',
    'Deutsch': 'de',
    'Português': 'pt',
    'Français': 'fr',
    '中文 (Chinese)': 'zh',
    '日本語 (Japanese)': 'ja',
    'हिन्दी (Hindi)': 'hi'
}

LANG_STRINGS = {
    'en': {
        'chk_generate_certificate': 'Generate reproducibility certificate',
        'btn_load_certificate': 'Load certificate',
        'repro_confirm': 'Repeat this extraction using current GBIF data and your configured credentials?',
        'repro_exact_match': 'All scientific CSV files are identical.',
        'repro_mismatch': 'The scientific CSV files differ.',
        'repro_incomplete': 'The original or repeated extraction is incomplete.',
        'repro_incompatible_version': 'The certificate uses an incompatible schema, edition or method.',
        'repro_invalid_certificate': 'The certificate is invalid.',
        'repro_write_error': 'Could not write the certificate or verification report.',
        'title': 'GBIFlow v1.0 — Desktop Biodiversity Workflow (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — Desktop Workflow',
        'header_sub': 'Reproducible biodiversity inventorying and spatial data extraction via GBIF API',
        'tab_gen': '⚙️ General Settings',
        'tab_bio': '🧬 Biological Filters',
        'tab_exec': '🚀 Execution & Console',
        'sec1_title': ' 1. GBIF Credentials & Output Directory ',
        'lbl_user': 'GBIF Username:',
        'lbl_pass': 'GBIF Password:',
        'lbl_email': 'Registered Email:',
        'lbl_outdir': 'Output Directory:',
        'btn_browse': '📁 Browse...',
        'chk_auto_subfolder': "Auto-create 'taxon_region' subfolder",
        'sec_lang_title': ' 2. Application Language ',
        'lbl_lang': 'Select Language:',
        'sec_theme_title': ' 3. Color Scheme ',
        'lbl_theme': 'Color Theme:',
        'theme_light': 'Light',
        'theme_dark': 'Dark',
        'theme_system': 'System Default',
        'sec_info_title': ' 4. Information, Citation & License ',
        'disclaimer': '📌 Disclaimer: GBIFlow is an independent open-source tool and is not officially affiliated with, maintained by, or endorsed by the GBIF Secretariat.',
        'citation': '📖 Citation: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 Official GBIF.org Website',
        'btn_github': '💻 GBIFlow GitHub Repository',
        'btn_save_cfg': '💾 Save Settings',
        'btn_next_bio': 'Go to Biological Filters ➔',
        'msg_cfg_saved': '✔ Settings saved successfully!',
        'msg_val_cred': '🔍 Validating GBIF credentials...',
        'msg_cred_ok': '✔ GBIF credentials verified & settings saved!',
        'msg_cred_fail': '❌ GBIF username, password, or email invalid',
        'msg_cred_email_mismatch': "❌ GBIF login OK, but registered email does not match",
        'sec2_title': ' Biological, Spatial Filters & Sample Preview ',
        'photo_title': ' 📷 Species Sample (GBIF / iNat Photo) ',
        'photo_placeholder': 'Photo preview\n(Loads upon validation)',
        'msg_no_photo': '📷 No photo available',
        'lbl_taxon_group': 'Taxonomic Group:',
        'lbl_geo_region': 'Geographic Region:',
        'lbl_basis_of_record': 'Basis of Record:',
        'lbl_coord_filter': 'Coordinates Filter:',
        'sec3_title': ' Supplementary CSV Dataset ',
        'lbl_supp_format': 'Supplementary Format:',
        'btn_validate': '🔍 Validate Filters',
        'btn_next_exec': 'Continue to Execution Screen ➔',
        'msg_validating': '🔍 Validating filters against GBIF API...',
        'msg_valid_all': '✔ All filters validated successfully',
        'msg_invalid_both': '⚠️ Check taxon and region filters',
        'msg_invalid_taxon': '⚠️ Check taxonomic group filter',
        'msg_invalid_region': '⚠️ Check geographic region filter',
        'btn_start': '▶ Start GBIFlow Execution',
        'btn_open': '📁 Open Output Folder',
        'proc_status': ' Process Status ',
        'status_idle': 'Status: Waiting to start parameters.',
        'status_auth': 'Status: Authenticating with GBIF API...',
        'status_auth_err': 'Status: Authentication error.',
        'status_taxon_err': 'Status: Invalid custom taxon.',
        'status_iso_err': 'Status: Invalid ISO country codes.',
        'status_inventory': 'Status: Fetching species inventory...',
        'status_no_results': 'Status: No species results found.',
        'status_proc': 'Status: Processing',
        'status_done': 'Status: Process completed successfully! 🎉',
        'status_crit_err': 'Status: Critical error.',
        'console_title': ' Output Logs (Console) ',
        'ph_taxon': 'E.g. Pinus or 212',
        'ph_iso': 'E.g. MX, ES, US',
        'ph_fields': 'Comma-separated fields (e.g. elevation, recordedBy, sex)',
        'valid_tag': '✔ Valid',
        'invalid_tag': '❌ Invalid',
        'err_cred_title': 'Credentials Error',
        'err_cred_msg': 'Please enter a valid GBIF username, password, and registered email.',
        'err_folder_title': 'Folder Error',
        'err_folder_msg': 'Please specify a valid output folder.',
        'err_no_folder_title': 'Folder Not Found',
        'err_no_folder_msg': 'The output directory does not exist yet',
        'regions': ['Africa', 'Asia', 'Europe', 'Latin America & Caribbean', 'North America', 'Oceania', 'Custom (Enter ISO country codes e.g. MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'Custom (Enter taxonKey or Name)'],
        'bor': [
            'ALL (All records)',
            'Human Observation (HUMAN_OBSERVATION)',
            'Preserved Specimen (PRESERVED_SPECIMEN)',
            'Living Specimen (LIVING_SPECIMEN)',
            'Machine Observation (MACHINE_OBSERVATION)',
            'Material Sample (MATERIAL_SAMPLE)',
            'Fossil Specimen (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'ALL (All records)',
            'With Coordinates Only (WITH_COORDINATES_ONLY)',
            'Without Coordinates Only (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'None (Main inventory only)',
            'SDM / MaxEnt Preset (6 columns)',
            'Museum / Ecological Audit Preset (10 columns)',
            'Custom (Enter Darwin Core field names)'
        ]
    },
    'es': {
        'chk_generate_certificate': 'Generar certificado de reproducibilidad',
        'btn_load_certificate': 'Cargar certificado',
        'repro_confirm': '¿Repetir la extracción con los datos actuales de GBIF y tus credenciales configuradas?',
        'repro_exact_match': 'Todos los CSV científicos son idénticos.',
        'repro_mismatch': 'Hay diferencias entre los CSV científicos.',
        'repro_incomplete': 'La extracción original o la repetida está incompleta.',
        'repro_incompatible_version': 'El esquema, la edición o el método del certificado es incompatible.',
        'repro_invalid_certificate': 'El certificado no es válido.',
        'repro_write_error': 'No se pudo guardar el certificado o el informe de verificación.',
        'title': 'GBIFlow v1.0 — Flujo de Biodiversidad de Escritorio (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — Flujo de Escritorio',
        'header_sub': 'Inventariado reproducible de biodiversidad y extracción de datos espaciales GBIF API',
        'tab_gen': '⚙️ Configuración General',
        'tab_bio': '🧬 Filtros Biológicos',
        'tab_exec': '🚀 Ejecución y Consola',
        'sec1_title': ' 1. Credenciales GBIF y Directorio de Salida ',
        'lbl_user': 'Usuario GBIF:',
        'lbl_pass': 'Contraseña GBIF:',
        'lbl_email': 'Email Registrado:',
        'lbl_outdir': 'Carpeta Salida:',
        'btn_browse': '📁 Examinar...',
        'chk_auto_subfolder': "Crear subcarpeta automática 'taxón_región'",
        'sec_lang_title': ' 2. Idioma de la Aplicación ',
        'lbl_lang': 'Seleccionar Idioma:',
        'sec_theme_title': ' 3. Esquema de Colores ',
        'lbl_theme': 'Tema de Color:',
        'theme_light': 'Claro',
        'theme_dark': 'Oscuro',
        'theme_system': 'Predeterminado del Sistema',
        'sec_info_title': ' 4. Información, Cita y Licencia ',
        'disclaimer': '📌 Descargo: GBIFlow es una herramienta independiente de código abierto y no está afiliada ni respaldada oficialmente por GBIF.',
        'citation': '📖 Cita: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 Sitio Oficial GBIF.org',
        'btn_github': '💻 Repositorio GitHub de GBIFlow',
        'btn_save_cfg': '💾 Guardar Configuración',
        'btn_next_bio': 'Ir a Filtros Biológicos ➔',
        'msg_cfg_saved': '✔ ¡Configuración guardada correctamente!',
        'msg_val_cred': '🔍 Validando credenciales en GBIF API...',
        'msg_cred_ok': '✔ ¡Credenciales verificadas y configuración guardada!',
        'msg_cred_fail': '❌ Usuario, contraseña o email de GBIF inválidos',
        'msg_cred_email_mismatch': '❌ Login GBIF correcto, pero el email no coincide',
        'sec2_title': ' Filtros Biológicos, Espaciales y Muestra de Foto ',
        'photo_title': ' 📷 Muestra de Especie (Foto GBIF / iNat) ',
        'photo_placeholder': 'Vista previa de foto\n(Se cargará al validar)',
        'msg_no_photo': '📷 Sin foto disponible',
        'lbl_taxon_group': 'Grupo Taxonómico:',
        'lbl_geo_region': 'Región Geográfica:',
        'lbl_basis_of_record': 'Base de Registro:',
        'lbl_coord_filter': 'Filtro Coordenadas:',
        'sec3_title': ' Dataset CSV Suplementario ',
        'lbl_supp_format': 'Formato Suplementario:',
        'btn_validate': '🔍 Validar Filtros',
        'btn_next_exec': 'Continuar a Pantalla de Ejecución ➔',
        'msg_validating': '🔍 Validando filtros en GBIF API...',
        'msg_valid_all': '✔ Todos los filtros validados correctamente',
        'msg_invalid_both': '⚠️ Revisa los filtros de taxón y región',
        'msg_invalid_taxon': '⚠️ Revisa el filtro de grupo taxonómico',
        'msg_invalid_region': '⚠️ Revisa el filtro de región geográfica',
        'btn_start': '▶ Iniciar Ejecución GBIFlow',
        'btn_open': '📁 Abrir Carpeta de Salida',
        'proc_status': ' Estado del Proceso ',
        'status_idle': 'Estado: En espera de iniciar parámetros.',
        'status_auth': 'Estado: Autenticando con GBIF API...',
        'status_auth_err': 'Estado: Error de autenticación.',
        'status_taxon_err': 'Estado: Error en taxón personalizado.',
        'status_iso_err': 'Estado: Error en códigos ISO de país.',
        'status_inventory': 'Estado: Obteniendo inventario de especies...',
        'status_no_results': 'Estado: Sin resultados de especies.',
        'status_proc': 'Estado: Procesando',
        'status_done': 'Estado: ¡Proceso completado exitosamente! 🎉',
        'status_crit_err': 'Estado: Error crítico.',
        'console_title': ' Registro de Salida (Console Logs) ',
        'ph_taxon': 'Ej. Pinus o 212',
        'ph_iso': 'Ej. MX, ES, US',
        'ph_fields': 'Campos separados por coma (ej: elevation, recordedBy, sex)',
        'valid_tag': '✔ Válido',
        'invalid_tag': '❌ Inválido',
        'err_cred_title': 'Error de Credenciales',
        'err_cred_msg': 'Por favor ingresa usuario, contraseña y correo registrado válido de GBIF.',
        'err_folder_title': 'Error de Carpeta',
        'err_folder_msg': 'Por favor especifica una carpeta de salida válida.',
        'err_no_folder_title': 'Carpeta no encontrada',
        'err_no_folder_msg': 'La carpeta de salida no existe aún',
        'regions': ['África', 'Asia', 'Europa', 'Latinoamérica y Caribe', 'Norteamérica', 'Oceanía', 'Personalizado (Ingresar códigos ISO ej. MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'Personalizado (Ingresar taxonKey o Nombre)'],
        'bor': [
            'TODOS (Todos los registros)',
            'Observación humana (HUMAN_OBSERVATION)',
            'Especimen preservado (PRESERVED_SPECIMEN)',
            'Especimen vivo (LIVING_SPECIMEN)',
            'Observación por máquina (MACHINE_OBSERVATION)',
            'Muestra de material (MATERIAL_SAMPLE)',
            'Especimen fósil (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'TODOS (Todos los registros)',
            'Solo con coordenadas (WITH_COORDINATES_ONLY)',
            'Solo sin coordenadas (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'Ninguno (Solo inventario principal)',
            'Preset SDM / MaxEnt (6 columnas)',
            'Preset Auditoría Museo / Ecológica (10 columnas)',
            'Personalizado (Ingresar nombres de campos Darwin Core)'
        ]
    },
    'de': {
        'chk_generate_certificate': 'Reproduzierbarkeitszertifikat erstellen',
        'btn_load_certificate': 'Zertifikat laden',
        'repro_confirm': 'Abfrage mit aktuellen GBIF-Daten und den hinterlegten Zugangsdaten wiederholen?',
        'repro_exact_match': 'Alle wissenschaftlichen CSV-Dateien sind identisch.',
        'repro_mismatch': 'Die wissenschaftlichen CSV-Dateien unterscheiden sich.',
        'repro_incomplete': 'Die ursprüngliche oder wiederholte Abfrage ist unvollständig.',
        'repro_incompatible_version': 'Das Schema, die Edition oder die Methode des Zertifikats ist inkompatibel.',
        'repro_invalid_certificate': 'Das Zertifikat ist ungültig.',
        'repro_write_error': 'Zertifikat oder Prüfbericht konnte nicht gespeichert werden.',
        'title': 'GBIFlow v1.0 — Desktop Biodiversitäts-Workflow (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — Desktop-Workflow',
        'header_sub': 'Reproduzierbare Biodiversitätsinventarisierung und räumliche Datenextraktion via GBIF API',
        'tab_gen': '⚙️ Allgemeine Einstellungen',
        'tab_bio': '🧬 Biologische Filter',
        'tab_exec': '🚀 Ausführung & Konsole',
        'sec1_title': ' 1. GBIF Zugangsdaten & Ausgabeordner ',
        'lbl_user': 'GBIF Benutzername:',
        'lbl_pass': 'GBIF Passwort:',
        'lbl_email': 'Registrierte E-Mail:',
        'lbl_outdir': 'Ausgabeordner:',
        'btn_browse': '📁 Durchsuchen...',
        'chk_auto_subfolder': "Automatisch Unterordner 'Taxon_Region' erstellen",
        'sec_lang_title': ' 2. Sprache der Anwendung ',
        'lbl_lang': 'Sprache auswählen:',
        'sec_theme_title': ' 3. Farbschema ',
        'lbl_theme': 'Farbthema:',
        'theme_light': 'Hell',
        'theme_dark': 'Dunkel',
        'theme_system': 'Systemstandard',
        'sec_info_title': ' 4. Information, Zitation & Lizenz ',
        'disclaimer': '📌 Hinweis: GBIFlow ist ein unabhängiges Open-Source-Tool und steht in keiner offiziellen Verbindung zu GBIF.',
        'citation': '📖 Zitation: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 Offizielle GBIF.org-Website',
        'btn_github': '💻 GBIFlow GitHub-Repository',
        'btn_save_cfg': '💾 Einstellungen speichern',
        'btn_next_bio': 'Weiter zu Biologischen Filtern ➔',
        'msg_cfg_saved': '✔ Einstellungen erfolgreich gespeichert!',
        'msg_val_cred': '🔍 GBIF-Zugangsdaten werden überprüft...',
        'msg_cred_ok': '✔ GBIF-Zugangsdaten verifiziert & Einstellungen gespeichert!',
        'msg_cred_fail': '❌ GBIF-Benutzername, Passwort oder E-Mail ungültig',
        'msg_cred_email_mismatch': '❌ GBIF-Login OK, aber E-Mail stimmt nicht überein',
        'sec2_title': ' Biologische, Räumliche Filter & Fotovorschau ',
        'photo_title': ' 📷 Arten-Fotoprobe (GBIF / iNat Foto) ',
        'photo_placeholder': 'Fotovorschau\n(Wird bei Validierung geladen)',
        'msg_no_photo': '📷 Kein Foto verfügbar',
        'lbl_taxon_group': 'Taxonomische Gruppe:',
        'lbl_geo_region': 'Geografische Region:',
        'lbl_basis_of_record': 'Datensatzbasis:',
        'lbl_coord_filter': 'Koordinaten-Filter:',
        'sec3_title': ' Zusätzlicher CSV-Datensatz ',
        'lbl_supp_format': 'Zusatzformat:',
        'btn_validate': '🔍 Filter validieren',
        'btn_next_exec': 'Weiter zum Ausführungsbildschirm ➔',
        'msg_validating': '🔍 Validierung der Filter über die GBIF API...',
        'msg_valid_all': '✔ Alle Filter erfolgreich validiert',
        'msg_invalid_both': '⚠️ Taxon- und Regio-Filter prüfen',
        'msg_invalid_taxon': '⚠️ Taxonomischen Gruppenfilter prüfen',
        'msg_invalid_region': '⚠️ Geografischen Regionenfilter prüfen',
        'btn_start': '▶ GBIFlow Ausführung starten',
        'btn_open': '📁 Ausgabeordner öffnen',
        'proc_status': ' Prozessstatus ',
        'status_idle': 'Status: Warten auf Parameterstart.',
        'status_auth': 'Status: Authentifizierung mit GBIF API...',
        'status_auth_err': 'Status: Authentifizierungsfehler.',
        'status_taxon_err': 'Status: Ungültiges benutzerdefiniertes Taxon.',
        'status_iso_err': 'Status: Ungültige ISO-Ländercodes.',
        'status_inventory': 'Status: Arteninventar wird abgerufen...',
        'status_no_results': 'Status: Keine Artenergebnisse gefunden.',
        'status_proc': 'Status: Verarbeite',
        'status_done': 'Status: Prozess erfolgreich abgeschlossen! 🎉',
        'status_crit_err': 'Status: Kritischer Fehler.',
        'console_title': ' Ausgabeprotokoll (Konsole) ',
        'ph_taxon': 'Z.B. Pinus oder 212',
        'ph_iso': 'Z.B. MX, ES, US',
        'ph_fields': 'Kommagetrennte Felder (z.B. elevation, recordedBy, sex)',
        'valid_tag': '✔ Gültig',
        'invalid_tag': '❌ Ungültig',
        'err_cred_title': 'Anmeldefehler',
        'err_cred_msg': 'Bitte geben Sie einen gültigen GBIF-Benutzernamen, ein Passwort und eine registrierte E-Mail ein.',
        'err_folder_title': 'Ordnerfehler',
        'err_folder_msg': 'Bitte geben Sie einen gültigen Ausgabeordner an.',
        'err_no_folder_title': 'Ordner nicht gefunden',
        'err_no_folder_msg': 'Der Ausgabeordner existiert noch nicht',
        'regions': ['Afrika', 'Asien', 'Europa', 'Lateinamerika & Karibik', 'Nordamerika', 'Ozeanien', 'Benutzerdefiniert (ISO-Ländercodes eingeben z.B. MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'Benutzerdefiniert (taxonKey oder Name eingeben)'],
        'bor': [
            'ALLE (Alle Datensätze)',
            'Menschliche Beobachtung (HUMAN_OBSERVATION)',
            'Konserviertes Präparat (PRESERVED_SPECIMEN)',
            'Lebendpräparat (LIVING_SPECIMEN)',
            'Maschinelle Beobachtung (MACHINE_OBSERVATION)',
            'Materialprobe (MATERIAL_SAMPLE)',
            'Fossiles Präparat (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'ALLE (Alle Datensätze)',
            'Nur mit Koordinaten (WITH_COORDINATES_ONLY)',
            'Nur ohne Koordinaten (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'Keine (Nur Hauptinventar)',
            'SDM / MaxEnt Voreinstellung (6 Spalten)',
            'Museums / Ökologische Audit Voreinstellung (10 Spalten)',
            'Benutzerdefiniert (Darwin Core Feldnamen eingeben)'
        ]
    },
    'pt': {
        'chk_generate_certificate': 'Gerar certificado de reprodutibilidade',
        'btn_load_certificate': 'Carregar certificado',
        'repro_confirm': 'Repetir a extração com os dados atuais do GBIF e as credenciais configuradas?',
        'repro_exact_match': 'Todos os CSV científicos são idênticos.',
        'repro_mismatch': 'Os CSV científicos apresentam diferenças.',
        'repro_incomplete': 'A extração original ou a repetida está incompleta.',
        'repro_incompatible_version': 'O esquema, a edição ou o método do certificado é incompatível.',
        'repro_invalid_certificate': 'O certificado é inválido.',
        'repro_write_error': 'Não foi possível guardar o certificado ou o relatório de verificação.',
        'title': 'GBIFlow v1.0 — Fluxo de Biodiversidade para Desktop (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — Fluxo de Trabalho Desktop',
        'header_sub': 'Inventariação reprodutível de biodiversidade e extração de dados espaciais via API GBIF',
        'tab_gen': '⚙️ Configurações Gerais',
        'tab_bio': '🧬 Filtros Biológicos',
        'tab_exec': '🚀 Execução e Console',
        'sec1_title': ' 1. Credenciais GBIF e Diretório de Saída ',
        'lbl_user': 'Usuário GBIF:',
        'lbl_pass': 'Senha GBIF:',
        'lbl_email': 'E-mail Registrado:',
        'lbl_outdir': 'Diretório de Saída:',
        'btn_browse': '📁 Procurar...',
        'chk_auto_subfolder': "Criar subpasta automática 'taxon_regiao'",
        'sec_lang_title': ' 2. Idioma do Aplicativo ',
        'lbl_lang': 'Selecionar Idioma:',
        'sec_theme_title': ' 3. Esquema de Cores ',
        'lbl_theme': 'Tema de Cor:',
        'theme_light': 'Claro',
        'theme_dark': 'Escuro',
        'theme_system': 'Padrão do Sistema',
        'sec_info_title': ' 4. Informações, Citação e Licença ',
        'disclaimer': '📌 Aviso: GBIFlow é uma ferramenta independente de código aberto e não possui afiliação oficial com o GBIF.',
        'citation': '📖 Citação: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 Site Oficial GBIF.org',
        'btn_github': '💻 Repositório GitHub do GBIFlow',
        'btn_save_cfg': '💾 Salvar Configurações',
        'btn_next_bio': 'Ir para Filtros Biológicos ➔',
        'msg_cfg_saved': '✔ Configurações salvas com sucesso!',
        'msg_val_cred': '🔍 Validando credenciais na API do GBIF...',
        'msg_cred_ok': '✔ Credenciais verificadas e configurações salvas!',
        'msg_cred_fail': '❌ Usuário, senha ou e-mail do GBIF inválidos',
        'msg_cred_email_mismatch': '❌ Login do GBIF correto, mas o e-mail não coincide',
        'sec2_title': ' Filtros Biológicos, Espaciais e Amostra de Foto ',
        'photo_title': ' 📷 Amostra de Espécie (Foto GBIF / iNat) ',
        'photo_placeholder': 'Pré-visualização da foto\n(Carregará na validação)',
        'msg_no_photo': '📷 Nenhuma foto disponível',
        'lbl_taxon_group': 'Grupo Taxonômico:',
        'lbl_geo_region': 'Região Geográfica:',
        'lbl_basis_of_record': 'Base do Registro:',
        'lbl_coord_filter': 'Filtro de Coordenadas:',
        'sec3_title': ' Conjunto de Dados CSV Suplementar ',
        'lbl_supp_format': 'Formato Suplementar:',
        'btn_validate': '🔍 Validar Filtros',
        'btn_next_exec': 'Continuar para Execução ➔',
        'msg_validating': '🔍 Validando filtros na API do GBIF...',
        'msg_valid_all': '✔ Todos os filtros validados com sucesso',
        'msg_invalid_both': '⚠️ Verifique os filtros de táxon e região',
        'msg_invalid_taxon': '⚠️ Verifique o filtro do grupo taxonômico',
        'msg_invalid_region': '⚠️ Verifique o filtro da região geográfica',
        'btn_start': '▶ Iniciar Execução do GBIFlow',
        'btn_open': '📁 Abrir Pasta de Saída',
        'proc_status': ' Status do Processo ',
        'status_idle': 'Status: Aguardando início dos parâmetros.',
        'status_auth': 'Status: Autenticando na API do GBIF...',
        'status_auth_err': 'Status: Erro de autenticação.',
        'status_taxon_err': 'Status: Táxon personalizado inválido.',
        'status_iso_err': 'Status: Códigos ISO de país inválidos.',
        'status_inventory': 'Status: Obtendo inventário de espécies...',
        'status_no_results': 'Status: Nenhuma espécie encontrada.',
        'status_proc': 'Status: Processando',
        'status_done': 'Status: Processo concluído com sucesso! 🎉',
        'status_crit_err': 'Status: Erro crítico.',
        'console_title': ' Logs de Saída (Console) ',
        'ph_taxon': 'Ex. Pinus ou 212',
        'ph_iso': 'Ex. MX, ES, US',
        'ph_fields': 'Campos separados por vírgula (ex. elevation, recordedBy, sex)',
        'valid_tag': '✔ Válido',
        'invalid_tag': '❌ Inválido',
        'err_cred_title': 'Erro de Credenciais',
        'err_cred_msg': 'Por favor, insira usuário, senha e e-mail registrado válido do GBIF.',
        'err_folder_title': 'Erro de Pasta',
        'err_folder_msg': 'Por favor, especifique uma pasta de saída válida.',
        'err_no_folder_title': 'Pasta não encontrada',
        'err_no_folder_msg': 'A pasta de saída ainda não existe',
        'regions': ['África', 'Ásia', 'Europa', 'América Latina e Caribe', 'América do Norte', 'Oceania', 'Personalizado (Inserir códigos ISO ex. MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'Personalizado (Inserir taxonKey ou Nome)'],
        'bor': [
            'TODOS (Todos os registros)',
            'Observação humana (HUMAN_OBSERVATION)',
            'Espécime preservado (PRESERVED_SPECIMEN)',
            'Espécime vivo (LIVING_SPECIMEN)',
            'Observação por máquina (MACHINE_OBSERVATION)',
            'Amostra de material (MATERIAL_SAMPLE)',
            'Espécime fóssil (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'TODOS (Todos os registros)',
            'Apenas com coordenadas (WITH_COORDINATES_ONLY)',
            'Apenas sem coordenadas (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'Nenhum (Apenas inventário principal)',
            'Predefinição SDM / MaxEnt (6 colunas)',
            'Predefinição Auditoria de Museu / Ecológica (10 colunas)',
            'Personalizado (Inserir nomes de campos Darwin Core)'
        ]
    },
    'fr': {
        'chk_generate_certificate': 'Générer un certificat de reproductibilité',
        'btn_load_certificate': 'Charger un certificat',
        'repro_confirm': 'Relancer cette extraction avec les données GBIF actuelles et vos identifiants configurés ?',
        'repro_exact_match': 'Tous les fichiers CSV scientifiques sont identiques.',
        'repro_mismatch': 'Les fichiers CSV scientifiques diffèrent.',
        'repro_incomplete': 'L’extraction d’origine ou sa répétition est incomplète.',
        'repro_incompatible_version': 'Le schéma, l’édition ou la méthode du certificat est incompatible.',
        'repro_invalid_certificate': 'Le certificat est invalide.',
        'repro_write_error': 'Impossible d’enregistrer le certificat ou le rapport de vérification.',
        'title': 'GBIFlow v1.0 — Flux de Travail Biodiversité Desktop (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — Flux de Travail Desktop',
        'header_sub': 'Inventaire reproductible de la biodiversité et extraction de données spatiales via API GBIF',
        'tab_gen': '⚙️ Paramètres Généraux',
        'tab_bio': '🧬 Filtres Biologiques',
        'tab_exec': '🚀 Exécution & Console',
        'sec1_title': ' 1. Identifiants GBIF & Dossier de Sortie ',
        'lbl_user': "Nom d'utilisateur GBIF:",
        'lbl_pass': 'Mot de passe GBIF:',
        'lbl_email': 'E-mail Enregistré:',
        'lbl_outdir': 'Dossier de Sortie:',
        'btn_browse': '📁 Parcourir...',
        'chk_auto_subfolder': "Créer sous-dossier automatique 'taxon_region'",
        'sec_lang_title': " 2. Langue de l'Application ",
        'lbl_lang': 'Sélectionner la Langue:',
        'sec_theme_title': ' 3. Thème de Couleur ',
        'lbl_theme': 'Thème de Couleur:',
        'theme_light': 'Clair',
        'theme_dark': 'Sombre',
        'theme_system': 'Système par Défaut',
        'sec_info_title': ' 4. Informations, Citation & Licence ',
        'disclaimer': "📌 Avertissement: GBIFlow est un outil indépendant open-source et n'est pas affilié officiellement au GBIF.",
        'citation': '📖 Citation: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 Site Officiel GBIF.org',
        'btn_github': '💻 Dépôt GitHub GBIFlow',
        'btn_save_cfg': '💾 Enregistrer Paramètres',
        'btn_next_bio': 'Aller aux Filtres Biologiques ➔',
        'msg_cfg_saved': '✔ Paramètres enregistrés avec succès!',
        'msg_val_cred': '🔍 Validation des identifiants GBIF...',
        'msg_cred_ok': '✔ Identifiants vérifiés et paramètres enregistrés !',
        'msg_cred_fail': "❌ Nom d'utilisateur, mot de passe ou e-mail GBIF invalides",
        'msg_cred_email_mismatch': "❌ Connexion GBIF réussie, mais l'e-mail ne correspond pas",
        'sec2_title': ' Filtres Biologiques, Spatiaux & Aperçu Photo ',
        'photo_title': " 📷 Échantillon d'Espèce (Photo GBIF / iNat) ",
        'photo_placeholder': 'Aperçu photo\n(Chargé lors de la validation)',
        'msg_no_photo': '📷 Aucune photo disponible',
        'lbl_taxon_group': 'Groupe Taxonomique:',
        'lbl_geo_region': 'Région Géographique:',
        'lbl_basis_of_record': "Base de l'Enregistrement:",
        'lbl_coord_filter': 'Filtre de Coordonnées:',
        'sec3_title': ' Jeu de Données CSV Supplémentaire ',
        'lbl_supp_format': 'Format Supplémentaire:',
        'btn_validate': '🔍 Valider les Filtres',
        'btn_next_exec': "Continuer vers l'Exécution ➔",
        'msg_validating': "🔍 Validation des filtres via l'API GBIF...",
        'msg_valid_all': '✔ Tous les filtres sont validés avec succès',
        'msg_invalid_both': '⚠️ Vérifier les filtres taxon et région',
        'msg_invalid_taxon': '⚠️ Vérifier le filtre de groupe taxonomique',
        'msg_invalid_region': '⚠️ Vérifier le filtre de région géographique',
        'btn_start': "▶ Démarrer l'Exécution GBIFlow",
        'btn_open': '📁 Ouvrir Dossier de Sortie',
        'proc_status': ' État du Processus ',
        'status_idle': 'État: En attente des paramètres.',
        'status_auth': "Statut: Authentification avec l'API GBIF...",
        'status_auth_err': "Statut: Erreur d'authentification.",
        'status_taxon_err': 'Statut: Taxon personnalisé invalide.',
        'status_iso_err': 'Statut: Codes ISO de pays invalides.',
        'status_inventory': "Statut: Récupération de l'inventaire des espèces...",
        'status_no_results': "Statut: Aucun résultat d'espèce trouvé.",
        'status_proc': 'Statut: Traitement de',
        'status_done': 'Statut: Processus terminé avec succès ! 🎉',
        'status_crit_err': 'Statut: Erreur critique.',
        'console_title': ' Journaux de Sortie (Console) ',
        'ph_taxon': 'Ex. Pinus ou 212',
        'ph_iso': 'Ex. MX, ES, US',
        'ph_fields': 'Champs séparés par des virgules (ex. elevation, recordedBy, sex)',
        'valid_tag': '✔ Valide',
        'invalid_tag': '❌ Invalide',
        'err_cred_title': "Erreur d'Identifiants",
        'err_cred_msg': "Veuillez saisir un nom d'utilisateur, un mot de passe et un e-mail enregistré GBIF valides.",
        'err_folder_title': 'Erreur de Dossier',
        'err_folder_msg': 'Veuillez spécifier un dossier de sortie valide.',
        'err_no_folder_title': 'Dossier introuvable',
        'err_no_folder_msg': "Le dossier de sortie n'existe pas encore",
        'regions': ['Afrique', 'Asie', 'Europe', 'Amérique Latine & Caraïbes', 'Amérique du Nord', 'Océanie', 'Personnalisé (Codes ISO ex. MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'Personnalisé (taxonKey ou Nom)'],
        'bor': [
            'TOUS (Tous les enregistrements)',
            'Observation humaine (HUMAN_OBSERVATION)',
            'Spécimen conservé (PRESERVED_SPECIMEN)',
            'Spécimen vivant (LIVING_SPECIMEN)',
            'Observation machine (MACHINE_OBSERVATION)',
            'Échantillon matériel (MATERIAL_SAMPLE)',
            'Spécimen fossile (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'TOUS (Tous les enregistrements)',
            'Uniquement avec coordonnées (WITH_COORDINATES_ONLY)',
            'Uniquement sans coordonnées (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'Aucun (Inventaire principal uniquement)',
            'Préréglage SDM / MaxEnt (6 colonnes)',
            'Préréglage Audit Muséum / Écologique (10 colonnes)',
            'Personnalisé (Noms de champs Darwin Core)'
        ]
    },
    'zh': {
        'chk_generate_certificate': '生成可复现性证书',
        'btn_load_certificate': '加载证书',
        'repro_confirm': '是否使用当前 GBIF 数据和已配置的凭据重新提取？',
        'repro_exact_match': '所有科研 CSV 文件完全相同。',
        'repro_mismatch': '科研 CSV 文件存在差异。',
        'repro_incomplete': '原始提取或重新提取不完整。',
        'repro_incompatible_version': '证书的架构、版本或方法不兼容。',
        'repro_invalid_certificate': '证书无效。',
        'repro_write_error': '无法保存证书或验证报告。',
        'title': 'GBIFlow v1.0 — 桌面生物多样性工作流 (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — 桌面工作流',
        'header_sub': '通过 GBIF API 实现可重复的生物多样性清查与空间数据提取',
        'tab_gen': '⚙️ 通用设置',
        'tab_bio': '🧬 生物学过滤器',
        'tab_exec': '🚀 执行与控制台',
        'sec1_title': ' 1. GBIF 凭据与输出目录 ',
        'lbl_user': 'GBIF 用户名:',
        'lbl_pass': 'GBIF 密码:',
        'lbl_email': '注册邮箱:',
        'lbl_outdir': '输出目录:',
        'btn_browse': '📁 浏览...',
        'chk_auto_subfolder': "自动创建 '分类群_区域' 子文件夹",
        'sec_lang_title': ' 2. 应用程序语言 ',
        'lbl_lang': '选择语言:',
        'sec_theme_title': ' 3. 配色方案 ',
        'lbl_theme': '颜色主题:',
        'theme_light': '浅色',
        'theme_dark': '深色',
        'theme_system': '系统默认',
        'sec_info_title': ' 4. 信息、引用与许可 ',
        'disclaimer': '📌 免责声明: GBIFlow 是一个独立的开源工具，未获得 GBIF 秘书处的官方认可或关联。',
        'citation': '📖 引用: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 官方 GBIF.org 网站',
        'btn_github': '💻 GBIFlow GitHub 仓库',
        'btn_save_cfg': '💾 保存设置',
        'btn_next_bio': '转到生物学过滤器 ➔',
        'msg_cfg_saved': '✔ 设置保存成功！',
        'msg_val_cred': '🔍 正在验证 GBIF 凭据...',
        'msg_cred_ok': '✔ GBIF 凭据验证成功，设置已保存！',
        'msg_cred_fail': '❌ GBIF 用户名、密码或邮箱无效',
        'msg_cred_email_mismatch': '❌ GBIF 登录成功，但注册邮箱不匹配',
        'sec2_title': ' 生物与空间过滤器及样品照片预览 ',
        'photo_title': ' 📷 物种样品照片 (GBIF / iNat Photo) ',
        'photo_placeholder': '照片预览\n(验证后加载)',
        'msg_no_photo': '📷 无可用照片',
        'lbl_taxon_group': '分类群组:',
        'lbl_geo_region': '地理区域:',
        'lbl_basis_of_record': '记录依据:',
        'lbl_coord_filter': '坐标过滤器:',
        'sec3_title': ' 补充 CSV 数据集 ',
        'lbl_supp_format': '补充格式:',
        'btn_validate': '🔍 验证过滤器',
        'btn_next_exec': '继续前往执行界面 ➔',
        'msg_validating': '🔍 正在通过 GBIF API 验证过滤器...',
        'msg_valid_all': '✔ 所有过滤器验证成功',
        'msg_invalid_both': '⚠️ 请检查分类群和区域过滤器',
        'msg_invalid_taxon': '⚠️ 请检查分类群组过滤器',
        'msg_invalid_region': '⚠️ 请检查地理区域过滤器',
        'btn_start': '▶ 开始执行 GBIFlow',
        'btn_open': '📁 打开输出文件夹',
        'proc_status': ' 进程状态 ',
        'status_idle': '状态：等待启动参数。',
        'status_auth': '状态：正在通过 GBIF API 进行身份验证...',
        'status_auth_err': '状态：身份验证错误。',
        'status_taxon_err': '状态：自定义分类群无效。',
        'status_iso_err': '状态：ISO 国家代码无效。',
        'status_inventory': '状态：正在获取物种清单...',
        'status_no_results': '状态：未找到物种结果。',
        'status_proc': '状态：正在处理',
        'status_done': '状态：处理成功完成！ 🎉',
        'status_crit_err': '状态：严重错误。',
        'console_title': ' 输出日志 (控制台) ',
        'ph_taxon': '例如 Pinus 或 212',
        'ph_iso': '例如 MX, ES, US',
        'ph_fields': '逗号分隔字段 (例如 elevation, recordedBy, sex)',
        'valid_tag': '✔ 有效',
        'invalid_tag': '❌ 无效',
        'err_cred_title': '凭据错误',
        'err_cred_msg': '请输入有效的 GBIF 用户名、密码和注册邮箱。',
        'err_folder_title': '文件夹错误',
        'err_folder_msg': '请指定有效的输出文件夹。',
        'err_no_folder_title': '未找到文件夹',
        'err_no_folder_msg': '输出目录尚不存在',
        'regions': ['非洲', '亚洲', '欧洲', '拉丁美洲与加勒比', '北美洲', '大洋洲', '自定义 (输入 ISO 国家代码 例如 MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', '自定义 (输入 taxonKey 或名称)'],
        'bor': [
            '全部 (所有记录)',
            '人工观测 (HUMAN_OBSERVATION)',
            '保存标本 (PRESERVED_SPECIMEN)',
            '活体标本 (LIVING_SPECIMEN)',
            '机器观测 (MACHINE_OBSERVATION)',
            '材料样品 (MATERIAL_SAMPLE)',
            '化石标本 (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            '全部 (所有记录)',
            '仅含坐标 (WITH_COORDINATES_ONLY)',
            '仅无坐标 (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            '无 (仅主清单)',
            'SDM / MaxEnt 预设 (6 列)',
            '博物馆 / 生态审计预设 (10 列)',
            '自定义 (输入 Darwin Core 字段名称)'
        ]
    },
    'ja': {
        'chk_generate_certificate': '再現性証明書を作成',
        'btn_load_certificate': '証明書を読み込む',
        'repro_confirm': '現在の GBIF データと設定済みの認証情報を使用して再抽出しますか？',
        'repro_exact_match': 'すべての研究用 CSV ファイルが一致しました。',
        'repro_mismatch': '研究用 CSV ファイルに差異があります。',
        'repro_incomplete': '元の抽出または再抽出が不完全です。',
        'repro_incompatible_version': '証明書のスキーマ、エディション、または処理方法に互換性がありません。',
        'repro_invalid_certificate': '証明書が無効です。',
        'repro_write_error': '証明書または検証レポートを保存できませんでした。',
        'title': 'GBIFlow v1.0 — デスクトップ生物多様性ワークフロー (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — デスクトップワークフロー',
        'header_sub': 'GBIF APIを介した再現可能な生物多様性インベントリ作成と空間データ抽出',
        'tab_gen': '⚙️ 一般設定',
        'tab_bio': '🧬 生物学的フィルター',
        'tab_exec': '🚀 実行とコンソール',
        'sec1_title': ' 1. GBIF 認証情報 & 出力ディレクトリ ',
        'lbl_user': 'GBIF ユーザー名:',
        'lbl_pass': 'GBIF パスワード:',
        'lbl_email': '登録メールアドレス:',
        'lbl_outdir': '出力ディレクトリ:',
        'btn_browse': '📁 参照...',
        'chk_auto_subfolder': "自動サブフォルダ '分類群_地域' を作成",
        'sec_lang_title': ' 2. アプリケーション言語 ',
        'lbl_lang': '言語を選択:',
        'sec_theme_title': ' 3. カラーテーマ ',
        'lbl_theme': 'カラーテーマ:',
        'theme_light': 'ライト',
        'theme_dark': 'ダーク',
        'theme_system': 'システム標準',
        'sec_info_title': ' 4. 情報・引用・ライセンス ',
        'disclaimer': '📌 免責事項: GBIFlowは独立したオープンソースツールであり、GBIF事務局の公式承認を受けたものではありません。',
        'citation': '📖 引用: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 公式 GBIF.org Webサイト',
        'btn_github': '💻 GBIFlow GitHub リポジトリ',
        'btn_save_cfg': '💾 設定を保存',
        'btn_next_bio': '生物学的フィルターへ ➔',
        'msg_cfg_saved': '✔ 設定が正常に保存されました！',
        'msg_val_cred': '🔍 GBIF認証情報を検証中...',
        'msg_cred_ok': '✔ GBIF認証情報が検証され、設定が保存されました！',
        'msg_cred_fail': '❌ GBIFユーザー名、パスワード、またはメールが無効です',
        'msg_cred_email_mismatch': '❌ GBIFログイン成功ですが、登録メールが一致しません',
        'sec2_title': ' 生物学的・空間フィルター & 写真プレビュー ',
        'photo_title': ' 📷 種サンプル写真 (GBIF / iNat Photo) ',
        'photo_placeholder': '写真プレビュー\n(検証時に読み込み)',
        'msg_no_photo': '📷 写真がありません',
        'lbl_taxon_group': '分類群グループ:',
        'lbl_geo_region': '地理的地域:',
        'lbl_basis_of_record': '記録の根拠:',
        'lbl_coord_filter': '座標フィルター:',
        'sec3_title': ' 追加 CSV データセット ',
        'lbl_supp_format': '追加フォーマット:',
        'btn_validate': '🔍 フィルターを検証',
        'btn_next_exec': '実行画面へ進む ➔',
        'msg_validating': '🔍 GBIF APIでフィルターを検証中...',
        'msg_valid_all': '✔ すべてのフィルターの検証が成功しました',
        'msg_invalid_both': '⚠️ 分類群および地域フィルターを確認してください',
        'msg_invalid_taxon': '⚠️ 分類群グループフィルターを確認してください',
        'msg_invalid_region': '⚠️ 地理的地域フィルターを確認してください',
        'btn_start': '▶ GBIFlow 実行開始',
        'btn_open': '📁 出力フォルダを開く',
        'proc_status': ' プロセスステータス ',
        'status_idle': 'ステータス: パラメータ開始待ち。',
        'status_auth': 'ステータス: GBIF APIで認証中...',
        'status_auth_err': 'ステータス: 認証エラー。',
        'status_taxon_err': 'ステータス: 無効なカスタム分類群。',
        'status_iso_err': 'ステータス: 無効なISO国コード。',
        'status_inventory': 'ステータス: 種インベントリを取得中...',
        'status_no_results': 'ステータス: 種の結果が見つかりません。',
        'status_proc': 'ステータス: 処理中',
        'status_done': 'ステータス: 処理が正常に完了しました！ 🎉',
        'status_crit_err': 'ステータス: 致命的なエラー。',
        'console_title': ' 出力ログ (コンソール) ',
        'ph_taxon': '例: Pinus または 212',
        'ph_iso': '例: MX, ES, US',
        'ph_fields': 'カンマ区切りフィールド (例: elevation, recordedBy, sex)',
        'valid_tag': '✔ 有効',
        'invalid_tag': '❌ 無効',
        'err_cred_title': '認証エラー',
        'err_cred_msg': '有効なGBIFユーザー名、パスワード、登録メールアドレスを入力してください。',
        'err_folder_title': 'フォルダエラー',
        'err_folder_msg': '有効な出力フォルダを指定してください。',
        'err_no_folder_title': 'フォルダが見つかりません',
        'err_no_folder_msg': '出力フォルダはまだ存在しません',
        'regions': ['アフリカ', 'アジア', 'ヨーロッパ', '中南米・カリブ海', '北米', 'オセアニア', 'カスタム (ISO国コードを入力 例: MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'カスタム (taxonKeyまたは名前を入力)'],
        'bor': [
            'すべて (全記録)',
            '人の観察 (HUMAN_OBSERVATION)',
            '標本 (PRESERVED_SPECIMEN)',
            '生体標本 (LIVING_SPECIMEN)',
            '機械観察 (MACHINE_OBSERVATION)',
            '材料サンプル (MATERIAL_SAMPLE)',
            '化石標本 (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'すべて (全記録)',
            '座標ありのみ (WITH_COORDINATES_ONLY)',
            '座標なしのみ (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'なし (メインインベントリのみ)',
            'SDM / MaxEnt プリセット (6列)',
            '博物館 / 監査プリセット (10列)',
            'カスタム (Darwin Core フィールド名を入力)'
        ]
    },
    'hi': {
        'chk_generate_certificate': 'पुनरुत्पादकता प्रमाणपत्र बनाएँ',
        'btn_load_certificate': 'प्रमाणपत्र लोड करें',
        'repro_confirm': 'क्या मौजूदा GBIF डेटा और सहेजी गई लॉगिन जानकारी से निष्कर्षण दोहराएँ?',
        'repro_exact_match': 'सभी वैज्ञानिक CSV फ़ाइलें समान हैं।',
        'repro_mismatch': 'वैज्ञानिक CSV फ़ाइलों में अंतर है।',
        'repro_incomplete': 'मूल या दोहराया गया निष्कर्षण अधूरा है।',
        'repro_incompatible_version': 'प्रमाणपत्र की संरचना, संस्करण या विधि संगत नहीं है।',
        'repro_invalid_certificate': 'प्रमाणपत्र अमान्य है।',
        'repro_write_error': 'प्रमाणपत्र या सत्यापन रिपोर्ट सहेजी नहीं जा सकी।',
        'title': 'GBIFlow v1.0 — डेस्कटॉप जैव विविधता कार्यप्रवाह (GUI)',
        'header_title': '🌿 GBIFlow v1.0 — डेस्कटॉप कार्यप्रवाह',
        'header_sub': 'GBIF API के माध्यम से पुनरुत्पादक जैव विविधता सूची और स्थानिक डेटा निष्कर्षण',
        'tab_gen': '⚙️ सामान्य सेटिंग्स',
        'tab_bio': '🧬 जैविक फ़िल्टर',
        'tab_exec': '🚀 निष्पादित और कंसोल',
        'sec1_title': ' 1. GBIF क्रेडेंशियल और आउटपुट डायरेक्टरी ',
        'lbl_user': 'GBIF उपयोगकर्ता नाम:',
        'lbl_pass': 'GBIF पासवर्ड:',
        'lbl_email': 'पंजीकृत ईमेल:',
        'lbl_outdir': 'आउटपुट डायरेक्टरी:',
        'btn_browse': '📁 ब्राउज़ करें...',
        'chk_auto_subfolder': "स्वतः 'वर्ग_क्षेत्र' सबफ़ोल्डर बनाएं",
        'sec_lang_title': ' 2. एप्लिकेशन भाषा ',
        'lbl_lang': 'भाषा चुनें:',
        'sec_theme_title': ' 3. रंग योजना ',
        'lbl_theme': 'रंग विषय:',
        'theme_light': 'हल्का',
        'theme_dark': 'गहरा',
        'theme_system': 'सिस्टम डिफ़ॉल्ट',
        'sec_info_title': ' 4. जानकारी, उद्धरण और लाइसेंस ',
        'disclaimer': '📌 अस्वीकरण: GBIFlow एक स्वतंत्र ओपन-सोर्स टूल है और आधिकारिक तौर पर GBIF से संबद्ध नहीं है।',
        'citation': '📖 उद्धरण: Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]',
        'btn_gbif': '🌐 आधिकारिक GBIF.org वेबसाइट',
        'btn_github': '💻 GBIFlow GitHub रिपॉजिटरी',
        'btn_save_cfg': '💾 सेटिंग्स सहेजें',
        'btn_next_bio': 'जैविक फ़िल्टर पर जाएं ➔',
        'msg_cfg_saved': '✔ सेटिंग्स सफलतापूर्वक सहेजी गईं!',
        'msg_val_cred': '🔍 GBIF क्रेडेंशियल सत्यापित हो रहे हैं...',
        'msg_cred_ok': '✔ GBIF क्रेडेंशियल सत्यापित और सेटिंग्स सहेजी गईं!',
        'msg_cred_fail': '❌ GBIF उपयोगकर्ता नाम, पासवर्ड या ईमेल अमान्य है',
        'msg_cred_email_mismatch': '❌ GBIF लॉगिन ठीक है, लेकिन पंजीकृत ईमेल मेल नहीं खाता',
        'sec2_title': ' जैविक, स्थानिक फ़िल्टर और फ़ोटो पूर्वावलोकन ',
        'photo_title': ' 📷 प्रजाति का फोटो (GBIF / iNat Photo) ',
        'photo_placeholder': 'फ़ोटो पूर्वावलोकन\n(सत्यापन पर लोड होगा)',
        'msg_no_photo': '📷 कोई फ़ोटो उपलब्ध नहीं है',
        'lbl_taxon_group': 'वर्गीकरण समूह:',
        'lbl_geo_region': 'भौगोलिक क्षेत्र:',
        'lbl_basis_of_record': 'रिकॉर्ड का आधार:',
        'lbl_coord_filter': 'निर्देशांक फ़िल्टर:',
        'sec3_title': ' पूरक CSV डेटासेट ',
        'lbl_supp_format': 'पूरक प्रारूप:',
        'btn_validate': '🔍 फ़िल्टर सत्यापित करें',
        'btn_next_exec': 'निष्पादन स्क्रीन पर जारी रखें ➔',
        'msg_validating': '🔍 GBIF API के माध्यम से फ़िल्टर सत्यापित हो रहे हैं...',
        'msg_valid_all': '✔ सभी फ़िल्टर सफलतापूर्वक सत्यापित हुए',
        'msg_invalid_both': '⚠️ वर्गीकरण और क्षेत्र फ़िल्टर जांचें',
        'msg_invalid_taxon': '⚠️ वर्गीकरण समूह फ़िल्टर जांचें',
        'msg_invalid_region': '⚠️ भौगोलिक क्षेत्र फ़िल्टर जांचें',
        'btn_start': '▶ GBIFlow निष्पादन शुरू करें',
        'btn_open': '📁 आउटपुट फ़ोल्डर खोलें',
        'proc_status': ' प्रक्रिया स्थिति ',
        'status_idle': 'स्थिति: पैरामीटर प्रारंभ की प्रतीक्षा में।',
        'status_auth': 'स्थिति: GBIF API से प्रमाणीकृत किया जा रहा है...',
        'status_auth_err': 'स्थिति: प्रमाणीकरण त्रुटि।',
        'status_taxon_err': 'स्थिति: अमान्य कस्टम टैक्सोन।',
        'status_iso_err': 'स्थिति: अमान्य ISO देश कोड।',
        'status_inventory': 'स्थिति: प्रजाति सूची प्राप्त की जा रही है...',
        'status_no_results': 'स्थिति: कोई प्रजाति परिणाम नहीं मिला।',
        'status_proc': 'स्थिति: संसाधित किया जा रहा है',
        'status_done': 'स्थिति: प्रक्रिया सफलतापूर्वक पूरी हुई! 🎉',
        'status_crit_err': 'स्थिति: गंभीर त्रुटि।',
        'console_title': ' आउटपुट लॉग (कंसोल) ',
        'ph_taxon': 'जैसे Pinus या 212',
        'ph_iso': 'जैसे MX, ES, US',
        'ph_fields': 'अल्पविराम से अलग किए गए फ़ील्ड (जैसे elevation, recordedBy, sex)',
        'valid_tag': '✔ मान्य',
        'invalid_tag': '❌ अमान्य',
        'err_cred_title': 'क्रेडेंशियल त्रुटि',
        'err_cred_msg': 'कृपया एक वैध GBIF उपयोगकर्ता नाम, पासवर्ड और पंजीकृत ईमेल दर्ज करें।',
        'err_folder_title': 'फ़ोल्डर त्रुटि',
        'err_folder_msg': 'कृपया एक वैध आउटपुट फ़ोल्डर निर्दिष्ट करें।',
        'err_no_folder_title': 'फ़ोल्डर नहीं मिला',
        'err_no_folder_msg': 'आउटपुट डायरेक्टरी अभी मौजूद नहीं है',
        'regions': ['अफ्रीका', 'एशिया', 'यूरोप', 'लैटिन अमेरिका और कैरिबियन', 'उत्तरी अमेरिका', 'ओशिनिया', 'कस्टम (ISO देश कोड दर्ज करें जैसे MX, ES)'],
        'taxons': ['Animalia', 'Archaea', 'Bacteria', 'Chromista', 'Fungi', 'Plantae', 'Viruses', 'कस्टम (taxonKey या नाम दर्ज करें)'],
        'bor': [
            'सभी (सभी रिकॉर्ड)',
            'मानव अवलोकन (HUMAN_OBSERVATION)',
            'संरक्षित नमूना (PRESERVED_SPECIMEN)',
            'जीवित नमूना (LIVING_SPECIMEN)',
            'मशीन अवलोकन (MACHINE_OBSERVATION)',
            'सामग्री नमूना (MATERIAL_SAMPLE)',
            'जीवाश्म नमूना (FOSSIL_SPECIMEN)'
        ],
        'coord': [
            'सभी (सभी रिकॉर्ड)',
            'केवल निर्देशांक के साथ (WITH_COORDINATES_ONLY)',
            'केवल बिना निर्देशांक के (WITHOUT_COORDINATES_ONLY)'
        ],
        'supp': [
            'कोई नहीं (केवल मुख्य सूची)',
            'SDM / MaxEnt प्रीसेट (6 कॉलम)',
            'संग्रहालय / पारिस्थितिक लेखापरीक्षा प्रीसेट (10 कॉलम)',
            'कस्टम (Darwin Core फ़ील्ड नाम दर्ज करें)'
        ]
    }
}
def sanitize_folder_name(name_str):
    nfkd = unicodedata.normalize('NFKD', str(name_str))
    no_accent = "".join([c for c in nfkd if not unicodedata.combining(c)])
    clean = re.sub(r'[^a-zA-Z0-9_-]', '_', no_accent)
    clean = re.sub(r'_+', '_', clean).strip('_')
    return clean if clean else "GBIFlow_Data"

# ==============================================================================
# PLACEHOLDER HELPERS
# ==============================================================================

KNOWN_PLACEHOLDERS = [
    "Ej. Pinus o 212", "E.g. Pinus or 212", "Z.B. Pinus oder 212", "Ex. Pinus ou 212",
    "Ej. MX, ES, US", "E.g. MX, ES, US", "Z.B. MX, ES, US", "Ex. MX, ES, US",
    "Campos separados por coma (ej: elevation, recordedBy, sex)",
    "Comma-separated fields (e.g. elevation, recordedBy, sex)",
    "Kommagetrennte Felder (z.B. elevation, recordedBy, sex)",
    "Campos separados por vírgula (ex. elevation, recordedBy, sex)",
    "Champs séparés par des virgules (ex. elevation, recordedBy, sex)"
]

def setup_entry_placeholder(entry, placeholder_text, app_ref=None):
    def _on_focus_in(event):
        val = entry.get().strip()
        if val == placeholder_text or val in KNOWN_PLACEHOLDERS:
            entry.delete(0, tk.END)
            fg = "#FFFFFF" if (app_ref and getattr(app_ref, 'current_theme', '') == 'Dark') else "#000000"
            entry.configure(foreground=fg)

    def _on_focus_out(event):
        if not entry.get().strip():
            entry.insert(0, placeholder_text)
            entry.configure(foreground="#888888")

    entry.bind("<FocusIn>", _on_focus_in)
    entry.bind("<FocusOut>", _on_focus_out)


def get_clean_entry_value(entry, placeholder_text):
    val = entry.get().strip()
    if val == placeholder_text or val in KNOWN_PLACEHOLDERS:
        return ""
    for ph in KNOWN_PLACEHOLDERS:
        if ph in val and len(val) > len(ph):
            val = val.replace(ph, "").strip()
    if placeholder_text in val and len(val) > len(placeholder_text):
        val = val.replace(placeholder_text, "").strip()
    return val

# ==============================================================================
# BACKEND API VALIDATION & FETCHING LOGIC
# ==============================================================================

def validate_gbif_taxon(session, input_str):
    input_clean = input_str.strip()
    if not input_clean or any(p in input_clean for p in ["Pinus or 212", "Pinus o 212", "Pinus oder 212", "Pinus ou 212"]):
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
    
    # 1. Primary match via /v1/species/match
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
    except Exception:
        pass

    # 2. Fallback suggestion via /v1/species/suggest
    suggest_url = SPECIES_INFO_URL + 'suggest'
    try:
        resp = session.get(suggest_url, params={'q': input_clean, 'limit': 5}, timeout=15)
        if resp.status_code == 200:
            results = resp.json()
            if results and isinstance(results, list):
                top = results[0]
                ukey = top.get('key', top.get('usageKey', top.get('speciesKey', top.get('genusKey'))))
                if ukey:
                    key = str(ukey)
                    sc_name = top.get('scientificName', top.get('canonicalName', input_clean))
                    rank = top.get('rank', 'Taxon')
                    return True, key, f"{sc_name} ({rank}, key={key}, match=SUGGEST)"
    except Exception:
        pass

    return False, None, f"No se encontró coincidencia para '{input_clean}'."


def validate_gbif_country(session, iso_code):
    code = iso_code.strip().upper()
    if len(code) != 2 or not code.isalpha():
        return False, None, "El código ISO debe ser de 2 letras (ej. MX, ES)."
    
    url = NODE_COUNTRY_URL + code
    try:
        resp = session.get(url, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            title = data.get('title', code)
            return True, code, f"{title} ({code})"
        else:
            return False, None, f"ISO '{code}' no reconocido en GBIF."
    except Exception as e:
        return False, None, f"Error de red validando ISO '{code}': {e}"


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


def fetch_species_inventory(session, taxon_keys, countries, basis_of_record, coord_filter, log_callback=print, run=None):
    log_callback('[INFO] Querying GBIF API to retrieve unique species list...')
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
            log_callback(f'[ERROR] Inventory extraction failed for taxonKey {t_key}: {e}')

    species_keys = list(all_species_keys)
    log_callback(f'[INFO] Inventory search completed. Total unique species found: {len(species_keys)}')
    return species_keys


def fetch_taxonomic_hierarchy(session, sp_key, run=None):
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
    base_params = {'speciesKey': sp_key, 'country': countries}
    if basis_of_record and basis_of_record != 'ALL':
        base_params['basisOfRecord'] = basis_of_record.split(',') if ',' in basis_of_record else basis_of_record

    if coord_filter == 'WITH_COORDINATES_ONLY':
        base_params['hasCoordinate'] = 'true'
    elif coord_filter == 'WITHOUT_COORDINATES_ONLY':
        base_params['hasCoordinate'] = 'false'

    params = {**base_params, 'facet': 'year', 'facetLimit': repro.YEAR_FACET_LIMIT, 'limit': 0}
    total_occurrences = 0
    first_year = None
    last_year = None

    reference_year = (run.config['temporal_metrics']['reference_year'] if run
                      else datetime.now().year)
    try:
        res = session.get(OCCURRENCE_SEARCH_URL, params=params, timeout=20)
        if run or res.status_code == 200:
            data = repro.checked_response(res, 'temporal_metrics', 'count', int) if run else res.json()
            if run and repro.checked_facets(data, 'YEAR', repro.YEAR_FACET_LIMIT):
                raise repro.QueryError('year_facet_limit_reached')
            total_occurrences = data.get('count', 0)
            
            for facet_block in data.get('facets', []):
                if facet_block.get('field') == 'YEAR':
                    years = []
                    for item in facet_block.get('counts', []):
                        val = str(item.get('name', '')).strip()
                        if val.isdigit():
                            y = int(val)
                            if 0 < y <= reference_year:
                                years.append(y)
                    if years:
                        first_year = min(years)
                        last_year = max(years)
                    break
    except Exception as error:
        if run:
            raise repro.query_failure('temporal_metrics_request_failed', error) from error
        total_occurrences = 0
        first_year = None
        last_year = None

    return {
        'total_territory_occurrences': total_occurrences,
        'first_year_recorded': first_year,
        'last_year_recorded': last_year
    }


def fetch_supplementary_occurrences(session, sp_key, countries, basis_of_record, fields_list, run=None):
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


def evaluate_single_species(session, sp_key, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, run=None):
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

LICENSE & USE TERMS:
  - License: MIT License

HOW TO CITE THIS WORKFLOW & METHODOLOGY:
  Romano, G.M. & Suárez-Fontanella, D. (2026). GBIFlow: An interactive Python workflow for reproducible biodiversity inventorying and spatial data extraction. Journal X(X): xx-xx. DOI: [Pending]

RECOMMENDED GBIF DATA CITATION STANDARD:
  GBIF.org ({exec_year}), GBIF Occurrence API Download.
==============================================================================
"""
    try:
        with open(citation_path, 'w', encoding='utf-8') as f:
            f.write(content)
        log_callback('[INFO] Citation and Metadata file generated')
    except Exception as e:
        log_callback(f'[WARNING] Metadata generation error: {e}')

# ==============================================================================
# TKINTER GUI APPLICATION
# ==============================================================================

class GBIFlowGUIApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("GBIFlow v1.0 — Desktop Biodiversity Workflow (GUI)")
        self.geometry("1060x840")
        self.minsize(920, 720)
        
        # Color Palette / Style
        self.style = ttk.Style(self)
        self.style.theme_use('clam')
        
        # Configure Colors
        self.PRIMARY_COLOR = "#2D6A4F"    # Forest Green
        self.BG_COLOR = "#F8F9FA"         # Clean Light Gray
        self.FG_COLOR = "#1A1A1A"
        self.ACCENT_COLOR = "#52B788"      # Emerald Green
        
        self.log_queue = queue.Queue()
        self.is_running = False
        self._widgets_created = False

        # Saved Config State
        self.current_lang = 'en'
        self.current_theme = 'Light'
        self._load_saved_config()

        self._create_widgets()
        self._widgets_created = True
        self._apply_language_strings()
        self._apply_theme_colors()
        self.after(100, self._process_log_queue)

    def _get_str(self, key):
        lang_dict = LANG_STRINGS.get(self.current_lang, LANG_STRINGS['en'])
        return lang_dict.get(key, LANG_STRINGS['en'].get(key, ''))

    def _get_list(self, key):
        lang_dict = LANG_STRINGS.get(self.current_lang, LANG_STRINGS['en'])
        return lang_dict.get(key, LANG_STRINGS['en'].get(key, []))

    def _load_saved_config(self):
        self.saved_user = ''
        self.saved_pass = ''
        self.saved_email = ''
        self.saved_out_dir = ''
        self.saved_auto_subfolder = True
        self.current_lang = 'en'
        self.current_theme = 'Light'
        
        for p in get_config_file_paths():
            if os.path.exists(p):
                try:
                    with open(p, 'r', encoding='utf-8') as f:
                        cfg = json.load(f)
                        if cfg:
                            if cfg.get('language'):
                                self.current_lang = cfg.get('language')
                            if cfg.get('theme'):
                                self.current_theme = cfg.get('theme')
                            if not self.saved_user and cfg.get('user'):
                                self.saved_user = cfg.get('user', '')
                            if not self.saved_pass and cfg.get('password'):
                                raw_pwd = cfg.get('password', '')
                                if raw_pwd.startswith('b64:'):
                                    try:
                                        self.saved_pass = base64.b64decode(raw_pwd[4:].encode('utf-8')).decode('utf-8')
                                    except Exception:
                                        self.saved_pass = raw_pwd[4:]
                                else:
                                    try:
                                        self.saved_pass = base64.b64decode(raw_pwd.encode('utf-8')).decode('utf-8')
                                    except Exception:
                                        self.saved_pass = raw_pwd
                            if not self.saved_email and cfg.get('email'):
                                self.saved_email = cfg.get('email', '')
                            if not self.saved_out_dir and cfg.get('out_dir'):
                                self.saved_out_dir = cfg.get('out_dir', '')
                            if 'auto_subfolder' in cfg:
                                self.saved_auto_subfolder = cfg.get('auto_subfolder', True)
                except Exception:
                    pass

    def _write_config_file(self, user=None, password=None, email=None, out_dir=None, auto_subfolder=None):
        if user is None:
            user = self.ent_user.get().strip() if hasattr(self, 'ent_user') else self.saved_user
        if password is None:
            password = self.ent_pass.get() if hasattr(self, 'ent_pass') else self.saved_pass
        if email is None:
            email = self.ent_email.get().strip() if hasattr(self, 'ent_email') else self.saved_email
        if out_dir is None:
            out_dir = self.ent_output_dir.get().strip() if hasattr(self, 'ent_output_dir') else self.saved_out_dir
        if auto_subfolder is None:
            auto_subfolder = self.var_auto_subfolder.get() if hasattr(self, 'var_auto_subfolder') else self.saved_auto_subfolder

        # Update in-memory state
        self.saved_user = user
        self.saved_pass = password
        self.saved_email = email
        self.saved_out_dir = out_dir
        self.saved_auto_subfolder = auto_subfolder

        encoded_pwd = "b64:" + base64.b64encode(password.encode('utf-8')).decode('utf-8') if password else ''
        cfg = {
            'language': self.current_lang,
            'theme': self.current_theme,
            'user': user,
            'password': encoded_pwd,
            'email': email,
            'out_dir': out_dir,
            'auto_subfolder': auto_subfolder
        }
        for p in get_config_file_paths():
            try:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    json.dump(cfg, f, indent=2)
            except Exception:
                pass

    def _save_config(self):
        self._write_config_file()

    def _save_config_action(self):
        user_val = self.ent_user.get().strip() if hasattr(self, 'ent_user') else ''
        pass_val = self.ent_pass.get() if hasattr(self, 'ent_pass') else ''
        email_val = self.ent_email.get().strip() if hasattr(self, 'ent_email') else ''
        out_val = self.ent_output_dir.get().strip() if hasattr(self, 'ent_output_dir') else ''
        auto_val = self.var_auto_subfolder.get() if hasattr(self, 'var_auto_subfolder') else True

        self._write_config_file(user_val, pass_val, email_val, out_val, auto_val)

        if hasattr(self, 'lbl_save_status'):
            self.lbl_save_status.configure(text=self._get_str('msg_cfg_saved'), foreground="#2D6A4F")

    def _create_widgets(self):
        # Header Banner with Bolder/Larger Title
        self.header_frame = ttk.Frame(self, padding=(15, 12, 15, 5))
        self.header_frame.pack(fill=tk.X)
        
        self.lbl_header_title = ttk.Label(self.header_frame, text=self._get_str('header_title'), font=('Segoe UI', 18, 'bold'), foreground="#2D6A4F")
        self.lbl_header_title.pack(anchor=tk.W)
        self.lbl_header_sub = ttk.Label(self.header_frame, text=self._get_str('header_sub'), font=('Segoe UI', 9, 'italic'), foreground="#555555")
        self.lbl_header_sub.pack(anchor=tk.W)

        # Main Container (Notebook with 3 Tabs)
        self.main_notebook = ttk.Notebook(self)
        self.main_notebook.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        # TAB 1: Configuración General
        self.tab_gen = ttk.Frame(self.main_notebook, padding=12)
        self.main_notebook.add(self.tab_gen, text=self._get_str('tab_gen'))

        # TAB 2: Filtros Biológicos y Espaciales
        self.tab_bio = ttk.Frame(self.main_notebook, padding=12)
        self.main_notebook.add(self.tab_bio, text=self._get_str('tab_bio'))

        # TAB 3: Ejecución y Consola
        self.tab_exec = ttk.Frame(self.main_notebook, padding=12)
        self.main_notebook.add(self.tab_exec, text=self._get_str('tab_exec'))

        # ----------------------------------------------------------------------
        # BUILD TAB 1 (CONFIGURACIÓN GENERAL)
        # ----------------------------------------------------------------------
        
        # 1. Credenciales y Carpeta
        self.sec1 = ttk.LabelFrame(self.tab_gen, text=self._get_str('sec1_title'), padding=10)
        self.sec1.pack(fill=tk.X, pady=(0, 8))

        self.sec1.columnconfigure(1, weight=1)
        self.sec1.columnconfigure(3, weight=2)

        # Row 0: Usuario (Left) | Carpeta Salida (Right)
        self.lbl_user = ttk.Label(self.sec1, text=self._get_str('lbl_user'))
        self.lbl_user.grid(row=0, column=0, sticky=tk.W, padx=5, pady=4)
        self.ent_user = ttk.Entry(self.sec1)
        if getattr(self, 'saved_user', ''):
            self.ent_user.insert(0, self.saved_user)
        self.ent_user.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=4)

        self.lbl_outdir = ttk.Label(self.sec1, text=self._get_str('lbl_outdir'))
        self.lbl_outdir.grid(row=0, column=2, sticky=tk.W, padx=5, pady=4)
        default_dir = self.saved_out_dir if getattr(self, 'saved_out_dir', '') else os.path.join(os.path.expanduser('~'), 'Downloads', 'GBIFlow_Output')
        self.ent_output_dir = ttk.Entry(self.sec1)
        self.ent_output_dir.insert(0, default_dir)
        self.ent_output_dir.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=4)

        # Row 1: Contraseña (Left) | Browse Button + Checkbox in frame aligned under Output Directory entry (Right)
        self.lbl_pass = ttk.Label(self.sec1, text=self._get_str('lbl_pass'))
        self.lbl_pass.grid(row=1, column=0, sticky=tk.W, padx=5, pady=4)
        self.ent_pass = ttk.Entry(self.sec1, show="*")
        if getattr(self, 'saved_pass', ''):
            self.ent_pass.insert(0, self.saved_pass)
        self.ent_pass.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=4)

        # Align browse and check_subfolder right under Output Directory entry
        out_sub_frame = ttk.Frame(self.sec1)
        out_sub_frame.grid(row=1, column=3, sticky=tk.W, padx=0, pady=0)

        self.btn_browse = ttk.Button(out_sub_frame, text=self._get_str('btn_browse'), command=self._browse_folder)
        self.btn_browse.pack(side=tk.LEFT, padx=(5, 10))

        self.var_auto_subfolder = tk.BooleanVar(value=getattr(self, 'saved_auto_subfolder', True))
        self.chk_auto_subfolder = ttk.Checkbutton(
            out_sub_frame, 
            text=self._get_str('chk_auto_subfolder'),
            variable=self.var_auto_subfolder
        )
        self.chk_auto_subfolder.pack(side=tk.LEFT, padx=0)

        # Row 2: Email Registrado (Left)
        self.lbl_email = ttk.Label(self.sec1, text=self._get_str('lbl_email'))
        self.lbl_email.grid(row=2, column=0, sticky=tk.W, padx=5, pady=4)
        self.ent_email = ttk.Entry(self.sec1)
        if getattr(self, 'saved_email', ''):
            self.ent_email.insert(0, self.saved_email)
        self.ent_email.grid(row=2, column=1, sticky=tk.EW, padx=5, pady=4)

        # 2. Idioma de la Aplicación
        self.sec_lang = ttk.LabelFrame(self.tab_gen, text=self._get_str('sec_lang_title'), padding=10)
        self.sec_lang.pack(fill=tk.X, pady=(0, 8))

        self.lbl_lang = ttk.Label(self.sec_lang, text=self._get_str('lbl_lang'))
        self.lbl_lang.pack(side=tk.LEFT, padx=5)

        self.combo_lang = ttk.Combobox(self.sec_lang, state="readonly", values=list(LANGUAGES.keys()), width=25)
        for k, v in LANGUAGES.items():
            if v == self.current_lang:
                self.combo_lang.set(k)
                break
        else:
            self.combo_lang.set("English (Default)")

        self.combo_lang.pack(side=tk.LEFT, padx=5)
        self.combo_lang.bind("<<ComboboxSelected>>", self._on_language_change)

        # 3. Esquema de Colores (Light / Dark / System Default)
        self.sec_theme = ttk.LabelFrame(self.tab_gen, text=self._get_str('sec_theme_title'), padding=10)
        self.sec_theme.pack(fill=tk.X, pady=(0, 8))

        self.lbl_theme = ttk.Label(self.sec_theme, text=self._get_str('lbl_theme'))
        self.lbl_theme.pack(side=tk.LEFT, padx=5)

        self.combo_theme = ttk.Combobox(
            self.sec_theme, 
            state="readonly", 
            values=[self._get_str('theme_light'), self._get_str('theme_dark'), self._get_str('theme_system')],
            width=22
        )
        self.combo_theme.set(self._get_str('theme_' + self.current_theme.lower()))
        self.combo_theme.pack(side=tk.LEFT, padx=5)
        self.combo_theme.bind("<<ComboboxSelected>>", self._on_theme_change)

        # 4. Información, Cita y Licencia (Footer Panel Box)
        self.sec_info = ttk.LabelFrame(self.tab_gen, text=self._get_str('sec_info_title'), padding=8)
        self.sec_info.pack(fill=tk.X, pady=(0, 8), side=tk.TOP)

        info_grid = ttk.Frame(self.sec_info)
        info_grid.pack(fill=tk.X, expand=True)
        info_grid.columnconfigure(0, weight=3)
        info_grid.columnconfigure(1, weight=1)

        # Left Info Text (Citation FIRST, Disclaimer SECOND below it with same font size)
        left_info = ttk.Frame(info_grid)
        left_info.grid(row=0, column=0, sticky="ew", padx=5)

        self.lbl_cit = ttk.Label(
            left_info, 
            text=self._get_str('citation'),
            justify=tk.LEFT, font=('Segoe UI', 8, 'bold'), foreground="#2D6A4F"
        )
        self.lbl_cit.pack(anchor=tk.W, pady=(0, 3))

        self.lbl_disc = ttk.Label(
            left_info, 
            text=self._get_str('disclaimer'),
            justify=tk.LEFT, font=('Segoe UI', 8, 'italic'), foreground="#555555"
        )
        self.lbl_disc.pack(anchor=tk.W, pady=(0, 2))

        # Right Links Buttons (GitHub top line, Official GBIF.org bottom line)
        right_links = ttk.Frame(info_grid)
        right_links.grid(row=0, column=1, sticky="se", padx=5)

        self.btn_github = ttk.Button(right_links, text=self._get_str('btn_github'), command=lambda: webbrowser.open("https://github.com/gromano-fungi/GBIFlow"))
        self.btn_github.pack(fill=tk.X, pady=2)

        self.btn_gbif = ttk.Button(right_links, text=self._get_str('btn_gbif'), command=lambda: webbrowser.open("https://www.gbif.org"))
        self.btn_gbif.pack(fill=tk.X, pady=2)

        # Navigation & Save Bar at bottom of Tab 1
        bottom_tab1_frame = ttk.Frame(self.tab_gen, padding=(0, 4))
        bottom_tab1_frame.pack(fill=tk.X, pady=4, side=tk.BOTTOM)

        self.lbl_save_status = ttk.Label(bottom_tab1_frame, text="", font=('Segoe UI', 9, 'bold'))
        self.lbl_save_status.pack(side=tk.LEFT, padx=5)

        self.btn_to_bio = ttk.Button(bottom_tab1_frame, text=self._get_str('btn_next_bio'), style='Accent.TButton', command=lambda: self.main_notebook.select(self.tab_bio))
        self.btn_to_bio.pack(side=tk.RIGHT, padx=5)

        self.btn_save_cfg = ttk.Button(bottom_tab1_frame, text=self._get_str('btn_save_cfg'), style='Validate.TButton', command=self._save_config_action)
        self.btn_save_cfg.pack(side=tk.RIGHT, padx=5)

        # ----------------------------------------------------------------------
        # BUILD TAB 2 (FILTROS BIOLÓGICOS)
        # ----------------------------------------------------------------------
        
        # 2. Filtros Biológicos y Espaciales + Photo Frame
        self.sec2 = ttk.LabelFrame(self.tab_bio, text=self._get_str('sec2_title'), padding=10)
        self.sec2.pack(fill=tk.X, pady=(0, 8))
        self.sec2.columnconfigure(0, weight=3)
        self.sec2.columnconfigure(1, weight=1)

        # Left Sub-frame for filters
        sec2_left = ttk.Frame(self.sec2)
        sec2_left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        sec2_left.columnconfigure(1, weight=1) # 50% width
        sec2_left.columnconfigure(2, weight=1) # 50% width

        # Right Sub-frame for Photo Box (Square Container)
        self.sec2_right = ttk.LabelFrame(self.sec2, text=self._get_str('photo_title'), padding=6)
        self.sec2_right.grid(row=0, column=1, sticky="nsew")

        # Square Box Container
        self.photo_box_frame = tk.Frame(self.sec2_right, width=200, height=200, bg="#EAEAEA", relief="groove", bd=1)
        self.photo_box_frame.pack_propagate(False)
        self.photo_box_frame.pack(padx=2, pady=2)

        # Photo Container Widgets inside photo_box_frame
        self.lbl_species_photo = tk.Label(
            self.photo_box_frame, 
            text=self._get_str('photo_placeholder'), 
            bg="#EAEAEA", 
            fg="#666666", 
            font=('Segoe UI', 8, 'italic')
        )
        self.lbl_species_photo.pack(fill=tk.BOTH, expand=True)

        self.lbl_species_caption = ttk.Label(self.sec2_right, text="", font=('Segoe UI', 8, 'italic'), foreground="#333333", wraplength=190, justify=tk.CENTER)
        self.lbl_species_caption.pack(fill=tk.X, pady=(4, 0))

        # --- FILTERS IN SEC2_LEFT ---
        # Grupo Taxonómico (Col 1 = 50% Combobox, Col 2 = 50% Custom Entry)
        self.lbl_taxon_group = ttk.Label(sec2_left, text=self._get_str('lbl_taxon_group'))
        self.lbl_taxon_group.grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.combo_taxon = ttk.Combobox(sec2_left, state="readonly", values=self._get_list('taxons'))
        self.combo_taxon.current(7) # Custom default
        self.combo_taxon.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)
        self.combo_taxon.bind("<<ComboboxSelected>>", self._on_taxon_change)

        self.PH_TAXON = self._get_str('ph_taxon')
        self.PH_ISO = self._get_str('ph_iso')
        self.PH_FIELDS = self._get_str('ph_fields')

        self.ent_custom_taxon = ttk.Entry(sec2_left)
        self.ent_custom_taxon.grid(row=0, column=2, sticky=tk.EW, padx=4, pady=4)
        self.ent_custom_taxon.insert(0, self.PH_TAXON)
        self.ent_custom_taxon.configure(state="normal", foreground="#888888")
        setup_entry_placeholder(self.ent_custom_taxon, self.PH_TAXON, self)

        self.lbl_taxon_status = ttk.Label(sec2_left, text="", font=('Segoe UI', 9, 'bold'))
        self.lbl_taxon_status.grid(row=0, column=3, sticky=tk.W, padx=4, pady=4)

        # Región Geográfica
        self.lbl_geo_region = ttk.Label(sec2_left, text=self._get_str('lbl_geo_region'))
        self.lbl_geo_region.grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        self.combo_region = ttk.Combobox(sec2_left, state="readonly", values=self._get_list('regions'))
        self.combo_region.current(6) # Custom default
        self.combo_region.grid(row=1, column=1, sticky=tk.EW, padx=4, pady=4)
        self.combo_region.bind("<<ComboboxSelected>>", self._on_region_change)

        self.ent_custom_iso = ttk.Entry(sec2_left)
        self.ent_custom_iso.grid(row=1, column=2, sticky=tk.EW, padx=4, pady=4)
        self.ent_custom_iso.insert(0, self.PH_ISO)
        self.ent_custom_iso.configure(state="normal", foreground="#888888")
        setup_entry_placeholder(self.ent_custom_iso, self.PH_ISO, self)

        self.lbl_region_status = ttk.Label(sec2_left, text="", font=('Segoe UI', 9, 'bold'))
        self.lbl_region_status.grid(row=1, column=3, sticky=tk.W, padx=4, pady=4)

        # Basis of Record
        self.lbl_basis_of_record = ttk.Label(sec2_left, text=self._get_str('lbl_basis_of_record'))
        self.lbl_basis_of_record.grid(row=2, column=0, sticky=tk.W, padx=4, pady=4)
        self.combo_bor = ttk.Combobox(sec2_left, state="readonly", values=self._get_list('bor'))
        self.combo_bor.current(0) # ALL
        self.combo_bor.grid(row=2, column=1, columnspan=2, sticky=tk.EW, padx=4, pady=4)

        # Filtro de Coordenadas
        self.lbl_coord_filter = ttk.Label(sec2_left, text=self._get_str('lbl_coord_filter'))
        self.lbl_coord_filter.grid(row=3, column=0, sticky=tk.W, padx=4, pady=4)
        self.combo_coord = ttk.Combobox(sec2_left, state="readonly", values=self._get_list('coord'))
        self.combo_coord.current(0) # ALL
        self.combo_coord.grid(row=3, column=1, columnspan=2, sticky=tk.EW, padx=4, pady=4)

        # 3. CSV Suplementario
        self.sec3 = ttk.LabelFrame(self.tab_bio, text=self._get_str('sec3_title'), padding=10)
        self.sec3.pack(fill=tk.X, pady=(0, 8))
        self.sec3.columnconfigure(1, weight=1)

        self.lbl_supp_format = ttk.Label(self.sec3, text=self._get_str('lbl_supp_format'))
        self.lbl_supp_format.grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.combo_supp = ttk.Combobox(self.sec3, state="readonly", values=self._get_list('supp'))
        self.combo_supp.current(1) # SDM / MaxEnt default
        self.combo_supp.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)
        self.combo_supp.bind("<<ComboboxSelected>>", self._on_supp_change)

        self.ent_custom_fields = ttk.Entry(self.sec3)
        self.ent_custom_fields.grid(row=1, column=0, columnspan=2, sticky=tk.EW, padx=4, pady=4)
        self.ent_custom_fields.insert(0, self.PH_FIELDS)
        self.ent_custom_fields.configure(state="normal", foreground="#888888")
        setup_entry_placeholder(self.ent_custom_fields, self.PH_FIELDS, self)

        # Bottom Frame with Validation & Next Action Buttons
        bottom_frame = ttk.Frame(self.tab_bio, padding=(0, 5))
        bottom_frame.pack(fill=tk.X, pady=5)

        self.lbl_val_msg = ttk.Label(bottom_frame, text="", font=('Segoe UI', 9, 'bold'))
        self.lbl_val_msg.pack(side=tk.LEFT, padx=5)

        self.btn_next_exec = ttk.Button(bottom_frame, text=self._get_str('btn_next_exec'), style='Accent.TButton', command=lambda: self.main_notebook.select(self.tab_exec))
        self.btn_next_exec.pack(side=tk.RIGHT, padx=5)

        self.btn_validate = ttk.Button(bottom_frame, text=self._get_str('btn_validate'), style='Validate.TButton', command=self._validate_filters_action)
        self.btn_validate.pack(side=tk.RIGHT, padx=5)

        # ----------------------------------------------------------------------
        # BUILD TAB 3 (EJECUCIÓN Y CONSOLA)
        # ----------------------------------------------------------------------

        ctrl_frame = ttk.Frame(self.tab_exec, padding=5)
        ctrl_frame.pack(fill=tk.X, pady=(0, 10))

        self.btn_start = ttk.Button(ctrl_frame, text=self._get_str('btn_start'), style='Accent.TButton', command=self._start_execution)
        self.btn_start.pack(side=tk.LEFT, padx=5)

        self.btn_open_folder = ttk.Button(ctrl_frame, text=self._get_str('btn_open'), command=self._open_output_folder)
        self.btn_open_folder.pack(side=tk.LEFT, padx=5)

        self.btn_load_certificate = ttk.Button(
            ctrl_frame, text=self._get_str('btn_load_certificate'), command=self._load_certificate,
        )
        self.btn_load_certificate.pack(side=tk.LEFT, padx=5)

        self.var_generate_certificate = tk.BooleanVar(value=True)
        self.chk_generate_certificate = ttk.Checkbutton(
            self.tab_exec, text=self._get_str('chk_generate_certificate'),
            variable=self.var_generate_certificate,
        )
        self.chk_generate_certificate.pack(anchor=tk.W, padx=10, pady=(0, 5))

        # Status & Progress Bar
        self.status_frame = ttk.LabelFrame(self.tab_exec, text=self._get_str('proc_status'), padding=10)
        self.status_frame.pack(fill=tk.X, pady=(0, 10))

        self.lbl_status = ttk.Label(self.status_frame, text=self._get_str('status_idle'), font=('Segoe UI', 10, 'bold'))
        self.lbl_status.pack(anchor=tk.W, pady=(0, 5))

        self.progressbar = ttk.Progressbar(self.status_frame, mode='determinate')
        self.progressbar.pack(fill=tk.X, pady=5)

        self.lbl_verification = ttk.Label(self.status_frame, text='', wraplength=800)
        self.lbl_verification.pack(anchor=tk.W)

        # Log Console
        self.console_frame = ttk.LabelFrame(self.tab_exec, text=self._get_str('console_title'), padding=10)
        self.console_frame.pack(fill=tk.BOTH, expand=True)

        self.txt_console = scrolledtext.ScrolledText(self.console_frame, wrap=tk.WORD, font=('Consolas', 9), bg="#1E1E1E", fg="#D4D4D4")
        self.txt_console.pack(fill=tk.BOTH, expand=True)

    # ----------------------------------------------------------------------
    # LANGUAGE & THEME UPDATE HANDLERS
    # ----------------------------------------------------------------------
    
    def _apply_language_strings(self):
        if not getattr(self, '_widgets_created', False):
            return

        def _safe_cfg(widget_attr, **kwargs):
            if hasattr(self, widget_attr):
                try:
                    getattr(self, widget_attr).configure(**kwargs)
                except Exception:
                    pass

        try:
            self.title(self._get_str('title'))
        except Exception:
            pass

        _safe_cfg('lbl_header_title', text=self._get_str('header_title'))
        _safe_cfg('lbl_header_sub', text=self._get_str('header_sub'))
        if hasattr(self, 'main_notebook'):
            try:
                self.main_notebook.tab(0, text=self._get_str('tab_gen'))
                self.main_notebook.tab(1, text=self._get_str('tab_bio'))
                self.main_notebook.tab(2, text=self._get_str('tab_exec'))
            except Exception:
                pass

        _safe_cfg('sec1', text=self._get_str('sec1_title'))
        _safe_cfg('lbl_user', text=self._get_str('lbl_user'))
        _safe_cfg('lbl_pass', text=self._get_str('lbl_pass'))
        _safe_cfg('lbl_email', text=self._get_str('lbl_email'))
        _safe_cfg('lbl_outdir', text=self._get_str('lbl_outdir'))
        _safe_cfg('btn_browse', text=self._get_str('btn_browse'))
        _safe_cfg('chk_auto_subfolder', text=self._get_str('chk_auto_subfolder'))

        _safe_cfg('sec_lang', text=self._get_str('sec_lang_title'))
        _safe_cfg('lbl_lang', text=self._get_str('lbl_lang'))

        _safe_cfg('sec_theme', text=self._get_str('sec_theme_title'))
        _safe_cfg('lbl_theme', text=self._get_str('lbl_theme'))

        if hasattr(self, 'combo_theme'):
            try:
                c_theme = self.combo_theme.current()
                self.combo_theme.configure(values=[self._get_str('theme_light'), self._get_str('theme_dark'), self._get_str('theme_system')])
                if c_theme >= 0:
                    self.combo_theme.current(c_theme)
                else:
                    self.combo_theme.set(self._get_str('theme_' + self.current_theme.lower()))
            except Exception:
                pass

        _safe_cfg('sec_info', text=self._get_str('sec_info_title'))
        _safe_cfg('lbl_disc', text=self._get_str('disclaimer'))
        _safe_cfg('lbl_cit', text=self._get_str('citation'))
        _safe_cfg('btn_gbif', text=self._get_str('btn_gbif'))
        _safe_cfg('btn_github', text=self._get_str('btn_github'))
        _safe_cfg('btn_save_cfg', text=self._get_str('btn_save_cfg'))
        _safe_cfg('btn_to_bio', text=self._get_str('btn_next_bio'))

        _safe_cfg('sec2', text=self._get_str('sec2_title'))
        _safe_cfg('sec2_right', text=self._get_str('photo_title'))
        _safe_cfg('lbl_taxon_group', text=self._get_str('lbl_taxon_group'))
        _safe_cfg('lbl_geo_region', text=self._get_str('lbl_geo_region'))
        _safe_cfg('lbl_basis_of_record', text=self._get_str('lbl_basis_of_record'))
        _safe_cfg('lbl_coord_filter', text=self._get_str('lbl_coord_filter'))

        _safe_cfg('sec3', text=self._get_str('sec3_title'))
        _safe_cfg('lbl_supp_format', text=self._get_str('lbl_supp_format'))
        _safe_cfg('btn_validate', text=self._get_str('btn_validate'))
        _safe_cfg('btn_next_exec', text=self._get_str('btn_next_exec'))

        _safe_cfg('btn_start', text=self._get_str('btn_start'))
        _safe_cfg('btn_load_certificate', text=self._get_str('btn_load_certificate'))
        _safe_cfg('chk_generate_certificate', text=self._get_str('chk_generate_certificate'))
        _safe_cfg('btn_open_folder', text=self._get_str('btn_open'))
        _safe_cfg('status_frame', text=self._get_str('proc_status'))
        _safe_cfg('console_frame', text=self._get_str('console_title'))

        if hasattr(self, 'lbl_status') and not self.is_running:
            self.lbl_status.configure(text=self._get_str('status_idle'))

        if hasattr(self, 'lbl_species_photo') and not getattr(self.lbl_species_photo, 'image', None):
            self.lbl_species_photo.configure(image="", text=self._get_str('photo_placeholder'))
            if hasattr(self, 'lbl_species_caption'):
                self.lbl_species_caption.configure(text="")

        # Update Combobox Values safely
        if hasattr(self, 'combo_taxon'):
            try:
                c_taxon = self.combo_taxon.current()
                self.combo_taxon.configure(values=self._get_list('taxons'))
                if c_taxon >= 0:
                    self.combo_taxon.current(c_taxon)
            except Exception:
                pass

        if hasattr(self, 'combo_region'):
            try:
                c_region = self.combo_region.current()
                self.combo_region.configure(values=self._get_list('regions'))
                if c_region >= 0:
                    self.combo_region.current(c_region)
            except Exception:
                pass

        if hasattr(self, 'combo_bor'):
            try:
                c_bor = self.combo_bor.current()
                self.combo_bor.configure(values=self._get_list('bor'))
                if c_bor >= 0:
                    self.combo_bor.current(c_bor)
            except Exception:
                pass

        if hasattr(self, 'combo_coord'):
            try:
                c_coord = self.combo_coord.current()
                self.combo_coord.configure(values=self._get_list('coord'))
                if c_coord >= 0:
                    self.combo_coord.current(c_coord)
            except Exception:
                pass

        if hasattr(self, 'combo_supp'):
            try:
                c_supp = self.combo_supp.current()
                self.combo_supp.configure(values=self._get_list('supp'))
                if c_supp >= 0:
                    self.combo_supp.current(c_supp)
            except Exception:
                pass

        self.PH_TAXON = self._get_str('ph_taxon')
        self.PH_ISO = self._get_str('ph_iso')
        self.PH_FIELDS = self._get_str('ph_fields')

    def _on_language_change(self, event):
        if not getattr(self, '_widgets_created', False):
            return
        sel_name = self.combo_lang.get()
        if sel_name in LANGUAGES:
            self.current_lang = LANGUAGES[sel_name]
            self._apply_language_strings()
            self._save_config()

    def _on_theme_change(self, event):
        if not getattr(self, '_widgets_created', False):
            return
        idx = self.combo_theme.current()
        if idx == 0:
            self.current_theme = 'Light'
        elif idx == 1:
            self.current_theme = 'Dark'
        else:
            self.current_theme = 'System'

        self._apply_theme_colors()
        self._save_config()

    def _apply_theme_colors(self):
        is_dark = (self.current_theme == 'Dark')
        if is_dark:
            bg = "#1E1E1E"
            fg = "#E0E0E0"
            primary = "#52B788"
            card_bg = "#2D2D2D"
            sub_fg = "#A0A0A0"
        else: # Light / System Default
            bg = "#F8F9FA"
            fg = "#1A1A1A"
            primary = "#2D6A4F"
            card_bg = "#EAEAEA"
            sub_fg = "#555555"

        self.BG_COLOR = bg
        self.FG_COLOR = fg
        self.PRIMARY_COLOR = primary

        try:
            self.configure(bg=bg)
            
            # TTK Styles Configuration
            self.style.configure('.', background=bg, foreground=fg)
            self.style.configure('TFrame', background=bg)
            self.style.configure('TLabel', background=bg, foreground=fg)
            self.style.configure('TLabelframe', background=bg, foreground=primary)
            self.style.configure('TLabelframe.Label', background=bg, foreground=primary)
            self.style.configure('Header.TLabel', background=bg, foreground=primary)
            self.style.configure('SubHeader.TLabel', background=bg, foreground=sub_fg)
            self.style.configure('TCheckbutton', background=bg, foreground=fg)
            self.style.configure('TNotebook', background=bg, borderwidth=0)
            self.style.configure(
                'TNotebook.Tab', 
                background="#333333" if is_dark else "#E0E0E0", 
                foreground=fg, 
                padding=[12, 5],
                font=('Segoe UI', 9, 'bold')
            )
            self.style.map(
                'TNotebook.Tab', 
                background=[('selected', bg)], 
                foreground=[('selected', primary)]
            )
            
            self.style.configure(
                'TEntry', 
                fieldbackground="#2A2A2A" if is_dark else "#FFFFFF", 
                foreground=fg,
                insertcolor=fg
            )
            for entry, ph in [(getattr(self, 'ent_custom_taxon', None), getattr(self, 'PH_TAXON', '')),
                              (getattr(self, 'ent_custom_iso', None), getattr(self, 'PH_ISO', '')),
                              (getattr(self, 'ent_custom_fields', None), getattr(self, 'PH_FIELDS', ''))]:
                if entry is not None:
                    try:
                        if get_clean_entry_value(entry, ph) == "":
                            entry.configure(foreground="#888888")
                        else:
                            entry.configure(foreground="#FFFFFF" if is_dark else "#000000")
                    except Exception:
                        pass
            for entry in [getattr(self, 'ent_user', None), getattr(self, 'ent_pass', None), getattr(self, 'ent_email', None), getattr(self, 'ent_output_dir', None)]:
                if entry is not None:
                    try:
                        entry.configure(foreground="#FFFFFF" if is_dark else "#000000")
                    except Exception:
                        pass
            self.style.configure(
                'TCombobox', 
                fieldbackground="#2A2A2A" if is_dark else "#FFFFFF", 
                background=bg, 
                foreground=fg,
                arrowcolor=primary
            )
            self.style.map(
                'TCombobox', 
                fieldbackground=[('readonly', "#2A2A2A" if is_dark else "#FFFFFF")], 
                foreground=[('readonly', fg)], 
                selectbackground=[('readonly', primary)]
            )
            
            self.style.configure(
                'TButton', 
                background="#333333" if is_dark else "#E0E0E0", 
                foreground=fg,
                padding=6
            )
            self.style.map(
                'TButton',
                background=[('active', "#444444" if is_dark else "#D0D0D0")]
            )

            self.style.configure('Accent.TButton', background=primary, foreground="white")
            self.style.configure('Validate.TButton', background="#0284C7", foreground="white")

            # Direct Widget Color Overrides
            if hasattr(self, 'lbl_header_title'):
                self.lbl_header_title.configure(foreground=primary)
            if hasattr(self, 'lbl_header_sub'):
                self.lbl_header_sub.configure(foreground=sub_fg)
            if hasattr(self, 'lbl_disc'):
                self.lbl_disc.configure(foreground=sub_fg)
            if hasattr(self, 'lbl_cit'):
                self.lbl_cit.configure(foreground=primary)
            if hasattr(self, 'lbl_species_caption'):
                self.lbl_species_caption.configure(foreground="#CCCCCC" if is_dark else "#333333")
            if hasattr(self, 'lbl_species_photo'):
                self.lbl_species_photo.configure(bg=card_bg, fg=fg)
            if hasattr(self, 'photo_box_frame'):
                self.photo_box_frame.configure(bg=card_bg)
            if hasattr(self, 'txt_console'):
                self.txt_console.configure(bg="#121212" if is_dark else "#1E1E1E", fg="#00FF66" if is_dark else "#D4D4D4")

        except Exception:
            pass

    def _browse_folder(self):
        folder = filedialog.askdirectory(initialdir=self.ent_output_dir.get())
        if folder:
            self.ent_output_dir.delete(0, tk.END)
            self.ent_output_dir.insert(0, folder)

    def _on_taxon_change(self, event):
        idx = self.combo_taxon.current()
        if idx == 7: # Custom
            self.ent_custom_taxon.configure(state="normal", foreground="#FFFFFF" if self.current_theme == "Dark" else "#000000")
            if not self.ent_custom_taxon.get().strip():
                self.ent_custom_taxon.insert(0, self.PH_TAXON)
                self.ent_custom_taxon.configure(foreground="#888888")
        else:
            self.ent_custom_taxon.configure(state="disabled")

    def _on_region_change(self, event):
        idx = self.combo_region.current()
        if idx == 6: # Custom
            self.ent_custom_iso.configure(state="normal", foreground="#FFFFFF" if self.current_theme == "Dark" else "#000000")
            if not self.ent_custom_iso.get().strip():
                self.ent_custom_iso.insert(0, self.PH_ISO)
                self.ent_custom_iso.configure(foreground="#888888")
        else:
            self.ent_custom_iso.configure(state="disabled")

    def _on_supp_change(self, event):
        idx = self.combo_supp.current()
        if idx == 3: # Custom
            self.ent_custom_fields.configure(state="normal", foreground="#FFFFFF" if self.current_theme == "Dark" else "#000000")
            if not self.ent_custom_fields.get().strip():
                self.ent_custom_fields.insert(0, self.PH_FIELDS)
                self.ent_custom_fields.configure(foreground="#888888")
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
    # FILTER VALIDATION & PHOTO FETCHING WORKERS
    # ----------------------------------------------------------------------

    def _validate_filters_action(self):
        self.btn_validate.configure(state="disabled")
        self.lbl_val_msg.configure(text=self._get_str('msg_validating'), foreground="#0284C7")
        threading.Thread(target=self._validate_filters_worker, daemon=True).start()

    def _validate_filters_worker(self):
        session = requests.Session()
        retry_strategy = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], raise_on_status=False)
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount('https://', adapter)
        session.mount('http://', adapter)

        # 1. Taxon Validation
        taxon_idx = self.combo_taxon.current()
        taxon_valid = False
        taxon_status_msg = ""
        target_taxon_key = None
        target_taxon_name = ""

        if taxon_idx == 7: # Custom
            raw_t = get_clean_entry_value(self.ent_custom_taxon, self.PH_TAXON)
            if not raw_t:
                taxon_valid = False
                taxon_status_msg = self._get_str('invalid_tag') + " (Taxon)"
            else:
                is_val, key_val, desc_msg = validate_gbif_taxon(session, raw_t)
                if is_val:
                    taxon_valid = True
                    taxon_status_msg = self._get_str('valid_tag')
                    target_taxon_key = key_val
                    target_taxon_name = raw_t
                else:
                    taxon_valid = False
                    taxon_status_msg = f"❌ {desc_msg}"
        else:
            taxon_keys, taxon_name = TAXON_PRESET_DATA[taxon_idx]
            taxon_valid = True
            taxon_status_msg = self._get_str('valid_tag')
            target_taxon_key = taxon_keys[0]
            target_taxon_name = taxon_name

        # 2. Region Validation
        region_idx = self.combo_region.current()
        region_valid = False
        region_status_msg = ""

        if region_idx == 6: # Custom
            raw_iso_str = get_clean_entry_value(self.ent_custom_iso, self.PH_ISO)
            raw_isos = [x.strip().upper() for x in raw_iso_str.split(',') if x.strip()]
            if not raw_isos:
                region_valid = False
                region_status_msg = self._get_str('invalid_tag') + " (ISO)"
            else:
                valid_cnt = 0
                for iso in raw_isos:
                    is_v, c_code, c_desc = validate_gbif_country(session, iso)
                    if is_v:
                        valid_cnt += 1
                if valid_cnt == len(raw_isos):
                    region_valid = True
                    region_status_msg = self._get_str('valid_tag')
                else:
                    region_valid = False
                    region_status_msg = f"❌ ISO ({valid_cnt}/{len(raw_isos)} OK)"
        else:
            region_valid = True
            region_status_msg = self._get_str('valid_tag')

        # Update Filter Checkmark Indicators on UI Thread
        def _update_filter_labels():
            self.lbl_taxon_status.configure(
                text=taxon_status_msg, 
                foreground="#2D6A4F" if taxon_valid else "#D90429"
            )
            self.lbl_region_status.configure(
                text=region_status_msg, 
                foreground="#2D6A4F" if region_valid else "#D90429"
            )

            if taxon_valid and region_valid:
                self.lbl_val_msg.configure(text=self._get_str('msg_valid_all'), foreground="#2D6A4F")
            else:
                if not taxon_valid and not region_valid:
                    self.lbl_val_msg.configure(text=self._get_str('msg_invalid_both'), foreground="#D90429")
                elif not taxon_valid:
                    self.lbl_val_msg.configure(text=self._get_str('msg_invalid_taxon'), foreground="#D90429")
                else:
                    self.lbl_val_msg.configure(text=self._get_str('msg_invalid_region'), foreground="#D90429")

            self.btn_validate.configure(state="normal")

        self.after(0, _update_filter_labels)

        # Fetch Taxon Photo if Valid
        if taxon_valid and target_taxon_key:
            self._fetch_and_display_photo(session, target_taxon_key, target_taxon_name)

    def _fetch_and_display_photo(self, session, taxon_key, taxon_name):
        def _clear_photo(msg="📷 Sin foto disponible"):
            self.lbl_species_photo.configure(image="", text=msg)
            self.lbl_species_caption.configure(text="")

        headers = {'User-Agent': 'GBIFlow/1.0'}

        # 1. Try iNaturalist API first for high-quality specimen photo + Attribution
        try:
            inat_url = "https://api.inaturalist.org/v1/taxa"
            resp_inat = session.get(inat_url, params={'q': taxon_name, 'per_page': 5}, headers=headers, timeout=8)
            if resp_inat.status_code == 200:
                results = resp_inat.json().get('results', [])
                for item in results:
                    photo = item.get('default_photo')
                    if photo:
                        img_url = photo.get('medium_url', photo.get('url', ''))
                        sp_name = item.get('name', taxon_name)
                        
                        attrib = photo.get('attribution', '')
                        user_obj = photo.get('user', {}) or item.get('user', {})
                        user_name = user_obj.get('login') or user_obj.get('name') or ''
                        
                        if attrib:
                            author_str = attrib.split(',')[0].strip()
                        elif user_name:
                            author_str = f"@{user_name}"
                        else:
                            author_str = "iNat User"

                        if img_url:
                            img_resp = session.get(img_url, headers=headers, timeout=10)
                            if img_resp.status_code == 200 and HAS_PIL:
                                img = Image.open(io.BytesIO(img_resp.content))
                                img.thumbnail((190, 190), Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.ANTIALIAS)
                                photo_tk = ImageTk.PhotoImage(img)

                                caption_text = f"📷 {sp_name}\n(iNat - {author_str})"

                                def _update_inat_ui():
                                    self.lbl_species_photo.configure(image=photo_tk, text="")
                                    self.lbl_species_photo.image = photo_tk
                                    self.lbl_species_caption.configure(text=caption_text)

                                self.after(0, _update_inat_ui)
                                return
        except Exception:
            pass

        # 2. Fallback to GBIF Occurrence Search API for photo + Attribution
        try:
            gbif_url = OCCURRENCE_SEARCH_URL
            params = {'taxonKey': taxon_key, 'mediaType': 'StillImage', 'limit': 20}
            resp_gbif = session.get(gbif_url, params=params, headers=headers, timeout=10)
            if resp_gbif.status_code == 200:
                results = resp_gbif.json().get('results', [])
                candidates = []
                for rec in results:
                    sp_name = rec.get('species', rec.get('scientificName', f'Taxon_{taxon_key}'))
                    for m in rec.get('media', []):
                        if m.get('type') == 'StillImage' and 'identifier' in m:
                            author_name = m.get('rightsHolder') or m.get('creator') or rec.get('recordedBy') or 'GBIF'
                            candidates.append((m['identifier'], sp_name, author_name))

                if candidates:
                    img_url, sp_name, author_name = random.choice(candidates)
                    img_resp = session.get(img_url, headers=headers, timeout=10)
                    if img_resp.status_code == 200 and HAS_PIL:
                        img = Image.open(io.BytesIO(img_resp.content))
                        img.thumbnail((190, 190), Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.ANTIALIAS)
                        photo_tk = ImageTk.PhotoImage(img)

                        caption_text = f"📷 {sp_name}\n(GBIF - © {author_name})"

                        def _update_gbif_ui():
                            self.lbl_species_photo.configure(image=photo_tk, text="")
                            self.lbl_species_photo.image = photo_tk
                            self.lbl_species_caption.configure(text=caption_text)

                        self.after(0, _update_gbif_ui)
                        return
        except Exception:
            pass

        self.after(0, _clear_photo)

    # ----------------------------------------------------------------------
    # EXECUTION THREAD MANAGEMENT
    # ----------------------------------------------------------------------

    def _load_certificate(self):
        if self.is_running:
            return
        title = self._get_str('btn_load_certificate')
        path = filedialog.askopenfilename(title=title, filetypes=[('JSON', '*.json')])
        if not path:
            return
        self.is_running = True
        self.btn_start.configure(state="disabled")
        self.btn_load_certificate.configure(state="disabled")
        threading.Thread(target=self._read_certificate_worker, args=(path,), daemon=True).start()

    def _read_certificate_worker(self, path):
        try:
            original = repro.load_certificate(path, 'gui', MAX_ROWS_PER_FILE)
        except repro.CertificateError as error:
            self.after(0, self._confirm_loaded_certificate, None, error)
        else:
            self.after(0, self._confirm_loaded_certificate, original, None)

    def _confirm_loaded_certificate(self, original, error):
        self._finish_execution()
        title = self._get_str('btn_load_certificate')
        if error:
            base = self.ent_output_dir.get().strip()
            if not base:
                base = filedialog.askdirectory(title=self._get_str('err_folder_title'))
            summary = self._verification_summary(error.status)
            if base:
                try:
                    output_dir = repro.new_verification_directory(base)
                    report_path = repro.verification_error(output_dir, error)
                    self.log(f"{summary}\n{report_path}")
                except OSError:
                    self.log(self._get_str('repro_write_error'))
            self.lbl_verification.configure(text=summary)
            messagebox.showerror(title, summary)
            return

        prompt = f"{repro.certificate_summary(original)}\n\n{self._get_str('repro_confirm')}"
        if messagebox.askyesno(title, prompt):
            self._start_execution(original=original)

    def _verification_summary(self, status, files=None):
        summary = f"{status} · {self._get_str('repro_' + status.lower())}"
        if files is not None:
            matches = sum(file['comparison'] == 'MATCH' for file in files)
            summary += f" ({matches}/{len(files)} CSV)"
        return summary

    def _finish_execution(self, verification_text=None):
        if verification_text:
            self.lbl_verification.configure(text=verification_text)
        self.btn_start.configure(state="normal")
        self.btn_load_certificate.configure(state="normal")
        self.is_running = False

    def _start_execution(self, original=None):
        if self.is_running:
            messagebox.showinfo("En ejecución", "El proceso de GBIFlow ya se encuentra corriendo.")
            return

        # Validate entries
        gbif_user = self.ent_user.get().strip()
        gbif_pass = self.ent_pass.get()
        user_email = self.ent_email.get().strip()
        base_output_dir = self.ent_output_dir.get().strip()

        if not gbif_user or not gbif_pass or not user_email or '@' not in user_email or '.' not in user_email:
            messagebox.showerror(self._get_str("err_cred_title"), self._get_str("err_cred_msg"))
            return

        if not base_output_dir:
            messagebox.showerror(self._get_str("err_folder_title"), self._get_str("err_folder_msg"))
            return

        # Persist config on execution start as well
        self._write_config_file(gbif_user, gbif_pass, user_email, base_output_dir, self.var_auto_subfolder.get())

        try:
            if original is not None:
                final_output_dir = repro.new_verification_directory(base_output_dir)
            else:
                # Parse Taxon and Region names for auto-subfolder
                taxon_idx = self.combo_taxon.current()
                if taxon_idx == 7: # Custom
                    clean_t = get_clean_entry_value(self.ent_custom_taxon, self.PH_TAXON)
                    clean_t_str = clean_t if clean_t else "CustomTaxon"
                else:
                    clean_t_str = TAXON_PRESET_DATA[taxon_idx][1]

                region_idx = self.combo_region.current()
                if region_idx == 6: # Custom
                    clean_r = get_clean_entry_value(self.ent_custom_iso, self.PH_ISO)
                    clean_r_str = clean_r if clean_r else "CustomRegion"
                else:
                    clean_r_str = REGION_PRESET_DATA[region_idx][0]

                # Auto subfolder check with accent/diacritic sanitization and unique folder versioning
                if self.var_auto_subfolder.get():
                    subfolder_name = sanitize_folder_name(f"{clean_t_str}_{clean_r_str}")
                    target_output_dir = os.path.join(base_output_dir, subfolder_name)
                else:
                    target_output_dir = base_output_dir

                final_output_dir = repro.reserve_output_directory(target_output_dir)
        except OSError:
            messagebox.showerror(self._get_str('err_folder_title'), self._get_str('err_folder_msg'))
            return

        self.btn_start.configure(state="disabled")
        self.btn_load_certificate.configure(state="disabled")
        self.lbl_verification.configure(text="")
        self.lbl_status.configure(text=self._get_str('status_auth'))
        self.progressbar['value'] = 0
        self.is_running = True

        threading.Thread(
            target=self._run_workflow_worker,
            args=(final_output_dir, gbif_user, gbif_pass, user_email,
                  self.var_generate_certificate.get(), original, repro.utc_now(), original is None),
            daemon=True,
        ).start()

    def _resolve_extraction_configuration(self, session):
        taxon_idx = self.combo_taxon.current()
        if taxon_idx == 7: # Custom
            raw_t = get_clean_entry_value(self.ent_custom_taxon, self.PH_TAXON)
            is_valid, key_val, desc_msg = validate_gbif_taxon(session, raw_t)
            if not is_valid:
                self.log(f"[ERROR] Invalid taxon: {desc_msg}")
                self.lbl_status.configure(text=self._get_str('status_taxon_err'))
                return
            taxon_keys = [key_val]
            taxon_name = desc_msg
        else:
            taxon_keys, taxon_name = TAXON_PRESET_DATA[taxon_idx]

        region_idx = self.combo_region.current()
        if region_idx == 6: # Custom
            raw_iso_str = get_clean_entry_value(self.ent_custom_iso, self.PH_ISO)
            raw_iso = [x.strip().upper() for x in raw_iso_str.split(',') if x.strip()]
            valid_isos = []
            for iso in raw_iso:
                is_val, code_val, desc_msg = validate_gbif_country(session, iso)
                if is_val:
                    valid_isos.append(code_val)
                else:
                    self.log(f"[WARNING] Ignored country ISO code: {desc_msg}")
            if not valid_isos:
                self.log("[ERROR] No valid country ISO codes were entered.")
                self.lbl_status.configure(text=self._get_str('status_iso_err'))
                return
            region_name = f"Custom_{'_'.join(valid_isos)}"
            countries_list = valid_isos
        else:
            region_name, countries_list = REGION_PRESET_DATA[region_idx]

        bor_idx = self.combo_bor.current()
        bor_selected = BASIS_OF_RECORD_OPTIONS[bor_idx]

        coord_idx = self.combo_coord.current()
        coord_filter = COORD_FILTER_OPTIONS[coord_idx]

        supp_idx = self.combo_supp.current()
        generate_supp, supp_fields, supp_preset_name = SUPP_PRESET_DATA[supp_idx]

        if supp_preset_name == 'Custom':
            raw_fields_str = get_clean_entry_value(self.ent_custom_fields, self.PH_FIELDS)
            raw_fields = [f.strip() for f in raw_fields_str.split(',') if f.strip()]
            validated_fields = []
            for fld in raw_fields:
                is_val, official_name, desc_msg = validate_gbif_occurrence_field(session, fld)
                if is_val:
                    validated_fields.append(official_name)
                else:
                    self.log(f"[WARNING] Ignored Darwin Core field: {desc_msg}")
            if 'species' not in validated_fields:
                validated_fields.insert(0, 'species')
            supp_fields = validated_fields

        return repro.configuration(
            'gui', taxon_name, taxon_keys, region_name, countries_list, bor_selected,
            coord_filter, generate_supp, supp_preset_name, supp_fields, MAX_ROWS_PER_FILE,
        )

    def _run_workflow_worker(self, output_dir, gbif_user, gbif_pass, user_email,
                             save_certificate=True, original=None, started_at=None, reserved_output=False):
        run = None
        try:
            if original is not None:
                config = original['configuration']
                run = repro.ExtractionRun('gui', __file__, config, started_at)

            self.log("==================================================")
            self.log(" STARTING GBIFlow v1.0 (GUI Desktop Edition)")
            self.log("==================================================")
            self.log(f"[INFO] Output directory: {output_dir}")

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
                self.log("[ERROR] User, password or registed e-mail incorrect")
                self.lbl_status.configure(text=self._get_str('status_auth_err'))
                if run:
                    run.record_error('gbif_authentication_failed')
                return

            user_info = resp.json()
            reg_email = user_info.get('email', '')
            if not reg_email or reg_email.lower() != user_email.lower():
                self.log("[ERROR] User, password or registed e-mail incorrect")
                self.lbl_status.configure(text=self._get_str('status_auth_err'))
                if run:
                    run.record_error('gbif_authentication_failed')
                return

            session.auth = (gbif_user, gbif_pass)
            self.log("[SUCCESS] Successfully authenticated with GBIF API.")

            if original is None:
                config = self._resolve_extraction_configuration(session)
                if config is None:
                    return
                if save_certificate:
                    run = repro.ExtractionRun('gui', __file__, config, started_at)
            (taxon_keys, taxon_name, region_name, countries_list, bor_selected, coord_filter,
             generate_supp, supp_fields, _) = repro.extraction_settings(config)

            # 3. Fetch Inventory
            self.lbl_status.configure(text=self._get_str('status_inventory'))
            species_keys = fetch_species_inventory(session, taxon_keys, countries_list, bor_selected, coord_filter, log_callback=self.log, run=run)

            if not species_keys:
                self.log("[WARNING] No species found for the selected criteria.")
                self.lbl_status.configure(text=self._get_str('status_no_results'))
                if run is None:
                    return

            # 4. Process Batch with Progress Updates
            start_time = time.time()
            generate_citation_metadata(output_dir, region_name, taxon_name, bor_selected, coord_filter, len(species_keys), user_email, log_callback=self.log)
            self.log(f"[INFO] Processing {len(species_keys)} species in parallel...")
            self.lbl_status.configure(text=f"{self._get_str('status_proc')} 0/{len(species_keys)} (0.0%)...", foreground="#0284C7")

            # Execute batch processing internally
            total_occurrences = self._process_batch_gui(session, species_keys, region_name, countries_list, bor_selected, coord_filter, generate_supp, supp_fields, output_dir, user_email, taxon_name, run=run) or 0
            elapsed_sec = time.time() - start_time

            result_label = self._get_str('repro_incomplete' if run and run.errors else 'status_done')
            self.lbl_status.configure(text=f"{result_label} ({len(species_keys)} species, {total_occurrences:,} occurrences in {elapsed_sec:.2f}s)")
            self.log("\n==================================================")
            self.log(f" {result_label} ({elapsed_sec:.2f}s)")
            self.log(f" Total species processed: {run.processed if run else len(species_keys)}")
            self.log(f" Total occurrences retrieved: {total_occurrences:,}")
            self.log(f" Results directory: {os.path.abspath(output_dir)}")
            self.log("==================================================")

        except Exception as e:
            if run:
                run.record_error('execution_failed')
            self.log(f"[CRITICAL ERROR] An unexpected error occurred: {e}")
            self.lbl_status.configure(text=self._get_str('status_crit_err'))
        finally:
            summary = None
            try:
                if run:
                    certificate, report = run.finish(output_dir, original, save_certificate)
                    if save_certificate:
                        self.log(f"[OUTPUT] {os.path.join(output_dir, repro.CERTIFICATE_NAME)}")
                    if report:
                        summary = self._verification_summary(report['status'], report['files'])
                        self.log(f"{summary}\n{os.path.join(output_dir, repro.VERIFICATION_NAME)}")
                    elif certificate['results']['status'] == 'INCOMPLETE':
                        summary = self._verification_summary('INCOMPLETE')
                        self.log(summary)
                elif original is not None:
                    error = repro.CertificateError('INCOMPLETE', 'Extraction could not start.')
                    repro.verification_error(output_dir, error)
                    summary = self._verification_summary('INCOMPLETE')
            except (OSError, ValueError):
                summary = self._get_str('repro_write_error')
                self.log(summary)
            finally:
                try:
                    if reserved_output:
                        repro.release_output_directory(output_dir)
                finally:
                    self.after(0, self._finish_execution, summary)

    def _process_batch_gui(self, session, species_keys, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, output_dir, user_email, taxon_name, run=None):

        checkpoint_json = os.path.join(output_dir, 'gbiflow_checkpoint.json')
        processed_keys = set()
        if os.path.exists(checkpoint_json):
            try:
                with open(checkpoint_json, 'r', encoding='utf-8') as f:
                    ckpt = json.load(f)
                    processed_keys = set(ckpt.get('processed_keys', []))
            except Exception:
                pass

        if run:
            run.identified = len(species_keys)
            if os.path.exists(checkpoint_json) or repro.scientific_paths(output_dir):
                run.record_error('unverified_resume')
            species_keys = sorted(species_keys, key=lambda key: (int(key), key))

        pending_keys = [k for k in species_keys if k not in processed_keys]
        total_total = len(species_keys)

        if not pending_keys and (not run or os.path.exists(checkpoint_json)):
            self.log('[INFO] All species were already processed according to checkpoint.')
            self.progressbar['value'] = 100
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

        with ThreadPoolExecutor(max_workers=4) as executor:
            for i in range(0, len(pending_keys), batch_size):
                chunk_keys = pending_keys[i:i + batch_size]
                future_to_key = {
                    executor.submit(
                        evaluate_single_species, session, sp_k, region_name, countries, bor_selected, coord_filter, generate_supp, supp_fields, run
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

                    time.sleep(0.1)

                processed_count += len(chunk_keys)
                pct = (processed_count / total_total) * 100
                self.progressbar['value'] = pct
                self.lbl_status.configure(text=f"{self._get_str('status_proc')} {processed_count}/{total_total} ({pct:.1f}%)...", foreground="#0284C7")
                self.log(f"[PROGRESS] Processed species: {processed_count}/{total_total} ({pct:.1f}%)")

                try:
                    with open(checkpoint_json, 'w', encoding='utf-8') as f:
                        json.dump({'processed_keys': list(processed_keys), 'timestamp': datetime.now().isoformat()}, f)
                except Exception as error:
                    if run:
                        run.record_error('checkpoint_write_failed', error)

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


if __name__ == '__main__':
    app = GBIFlowGUIApp()
    app.mainloop()
