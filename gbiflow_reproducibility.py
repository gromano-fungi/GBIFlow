"""Shared certificate, reproducible CSV rules, and verification for GBIFlow."""

import csv
from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from uuid import UUID, uuid4

VERSION = '1.0.0'
SCHEMA_VERSION = 1
MAX_CERTIFICATE_BYTES = 64 * 1024 * 1024
CERTIFICATE_NAME = 'gbiflow_reproducibility_certificate.json'
VERIFICATION_NAME = 'gbiflow_reproducibility_verification.json'
REPOSITORY = 'https://github.com/gromano-fungi/GBIFlow'
OUTPUT_RESERVATION = '.gbiflow_in_progress'
INVENTORY_FACET_LIMIT = 50000
YEAR_FACET_LIMIT = 1000
SUPPLEMENTARY_PAGE_SIZE = 300
SUPPLEMENTARY_MAX_RECORDS = 3000
SCIENTIFIC_CSV = re.compile(r'gbiflow_(results|supplementary)(?:_.*)?\.csv')
MAIN_COLUMNS = [
    'speciesKey', 'kingdom', 'phylum', 'class', 'order', 'family', 'genus',
    'species', 'scientificNameAuthorship', 'surveyed_territory', 'basis_of_record',
    'coordinates_filter', 'total_territory_occurrences', 'first_year_recorded',
    'last_year_recorded',
]
BASIS = {
    'ALL', 'FOSSIL_SPECIMEN', 'HUMAN_OBSERVATION', 'LIVING_SPECIMEN',
    'MACHINE_OBSERVATION', 'MATERIAL_SAMPLE', 'PRESERVED_SPECIMEN',
}
COORDINATES = {'ALL': None, 'WITH_COORDINATES_ONLY': True, 'WITHOUT_COORDINATES_ONLY': False}
PRESETS = {
    'NONE': [],
    'SDM_Preset': ['speciesKey', 'species', 'decimalLatitude', 'decimalLongitude', 'coordinateUncertaintyInMeters', 'year'],
    'Audit_Preset': ['gbifID', 'species', 'basisOfRecord', 'eventDate', 'countryCode', 'stateProvince', 'locality', 'decimalLatitude', 'decimalLongitude', 'datasetKey'],
}


class CertificateError(ValueError):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


class QueryError(ValueError):
    """A missing or invalid GBIF response during a certified extraction."""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def temporal_metrics(edition, reference_year):
    if edition == 'gui':
        return {
            'method': 'occurrence_year_facet_v1', 'query_limit': 0, 'facet': 'year',
            'facet_limit': YEAR_FACET_LIMIT, 'minimum_year': 1, 'reference_year': reference_year,
        }
    return {
        'method': 'separate_count_and_sorted_year_queries_v1', 'count_query_limit': 0,
        'year_query_limit': 1, 'hasYear': True, 'sort': ['year,asc', 'year,desc'],
        'reference_year': None,
    }


def configuration(edition, taxon_name, taxon_keys, region, countries, basis, coordinates,
                  supplementary, preset, columns, rows_per_file, taxon_names=None):
    return {
        'taxon_name': taxon_name,
        'taxon_keys': [str(key) for key in taxon_keys],
        'taxon_names': list(taxon_names or [taxon_name]),
        'region': region,
        'countries': list(countries),
        'basis_of_record': basis,
        'coordinates_filter': coordinates,
        'hasCoordinate': COORDINATES[coordinates],
        'supplementary': {
            'enabled': supplementary, 'preset': preset, 'columns': list(columns),
            'hasCoordinate': True, 'initial_offset': 0, 'page_size': SUPPLEMENTARY_PAGE_SIZE,
            'maximum_records_per_species': SUPPLEMENTARY_MAX_RECORDS,
        },
        'inventory': {'facet': 'speciesKey', 'facet_limit': INVENTORY_FACET_LIMIT, 'query_limit': 0},
        'temporal_metrics': temporal_metrics(edition, datetime.now().year),
        'export': {'rows_per_file': rows_per_file, 'format': 'gbiflow_deterministic_csv_v1',
                   'encoding': 'utf-8', 'delimiter': ',', 'line_ending': 'CRLF'},
    }


def extraction_settings(config):
    supplementary = config['supplementary']
    return (
        config['taxon_keys'], config['taxon_name'], config['region'], config['countries'],
        config['basis_of_record'], config['coordinates_filter'], supplementary['enabled'],
        supplementary['columns'], supplementary['preset'],
    )


def certificate_summary(certificate):
    config = certificate['configuration']
    keys = ', '.join(config['taxon_keys'])
    countries = ', '.join(config['countries'])
    supplementary = config['supplementary']
    columns = ', '.join(supplementary['columns'])
    results = certificate['results']
    return (
        f"GBIFlow {certificate['software']['version']} ({certificate['software']['edition']})\n"
        f"{certificate['started_at_utc']} · {certificate['run_id']}\n"
        f"{config['taxon_name']} [{keys}]\n{config['region']} [{countries}]\n"
        f"{config['basis_of_record']} · {config['coordinates_filter']}\n"
        f"{supplementary['preset']} [{columns}]\n"
        f"{results['status']} · {len(results['files'])} CSV"
    )


def sha256_file(path):
    with open(path, 'rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def software_metadata(edition, entry_point):
    dependencies = {}
    packages = {'requests': 'requests', 'urllib3': 'urllib3'}
    if edition == 'gui':
        packages['Pillow'] = 'PIL'
        tkinter = sys.modules.get('tkinter')
        if tkinter is not None:
            dependencies['Tk'] = str(tkinter.TkVersion)
    for package, module_name in packages.items():
        imported_version = getattr(sys.modules.get(module_name), '__version__', None)
        if imported_version:
            dependencies[package] = imported_version
            continue
        try:
            dependencies[package] = version(package)
        except PackageNotFoundError:
            pass
    metadata = {
        'version': VERSION, 'edition': edition, 'repository': REPOSITORY,
        'python': platform.python_version(), 'dependencies': dependencies,
    }
    if getattr(sys, 'frozen', False):
        metadata['fingerprints'] = {Path(sys.executable).name: sha256_file(sys.executable)}
        metadata['fingerprint_type'] = 'executable'
        return metadata

    sources = [Path(entry_point).resolve(), Path(__file__).resolve()]
    metadata['fingerprints'] = {source.name: sha256_file(source) for source in sources}
    metadata['fingerprint_type'] = 'source'
    # Claim a Git commit only if its tracked source bytes match the running source files.
    try:
        root = sources[0].parent
        commit = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=root, stderr=subprocess.DEVNULL, timeout=2,
        ).decode('ascii').strip()
        for source in sources:
            committed = subprocess.check_output(
                ['git', 'show', f'{commit}:./{source.name}'], cwd=root,
                stderr=subprocess.DEVNULL, timeout=2,
            )
            if hashlib.sha256(committed).hexdigest() != metadata['fingerprints'][source.name]:
                break
        else:
            metadata['git_commit'] = commit
    except (OSError, subprocess.SubprocessError):
        pass
    return metadata


def _write_json(directory, name, document):
    target = Path(directory) / name
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(document, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
            stream.close()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return target


def new_verification_directory(base_directory):
    base = Path(base_directory).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix='gbiflow_verification_', dir=base))


def reserve_output_directory(target_directory):
    """Keep simultaneous runs from selecting the same empty output directory."""
    target = Path(target_directory).expanduser().absolute()
    candidate = target
    version_number = 1
    while True:
        candidate.mkdir(parents=True, exist_ok=True)
        if not any(candidate.iterdir()):
            marker = candidate / OUTPUT_RESERVATION
            try:
                with marker.open('x'):
                    pass
            except FileExistsError:
                pass
            else:
                keep = False
                try:
                    keep = not any(path != marker for path in candidate.iterdir())
                    if keep:
                        return candidate
                finally:
                    if not keep:
                        marker.unlink()
        version_number += 1
        candidate = Path(f'{target}_v{version_number}')


def release_output_directory(directory):
    (Path(directory) / OUTPUT_RESERVATION).unlink(missing_ok=True)


def scientific_paths(directory):
    return sorted(path for path in Path(directory).iterdir() if SCIENTIFIC_CSV.fullmatch(path.name))


def inspect_csv(path):
    with path.open(encoding='utf-8', newline='') as stream:
        reader = csv.reader(stream, strict=True)
        columns = next(reader, [])
        rows = 0
        for row in reader:
            if len(row) != len(columns):
                raise ValueError('invalid CSV row width')
            rows += 1
    return {'name': path.name, 'columns': columns, 'rows': rows,
            'bytes': path.stat().st_size, 'sha256': sha256_file(path)}


def checked_response(response, stage, field=None, field_type=None):
    if response.status_code != 200:
        raise QueryError(f'{stage}_http_{response.status_code}')
    try:
        data = response.json()
    except ValueError as exc:
        raise QueryError(f'{stage}_invalid_json') from exc
    if not isinstance(data, dict):
        raise QueryError(f'{stage}_invalid_response')
    if field and type(data.get(field)) is not field_type:
        raise QueryError(f'{stage}_invalid_{field}')
    return data


def checked_facets(data, field, limit):
    count = data['count']
    facets = data.get('facets')
    if count < 0:
        raise QueryError(f'{field.lower()}_invalid_count')
    # A query with zero matches can legitimately omit facets.
    if count == 0 and not facets:
        return False
    if not isinstance(facets, list) or not all(isinstance(item, dict) for item in facets):
        raise QueryError(f'{field.lower()}_invalid_facets')
    for facet in facets:
        if facet.get('field') == field:
            values = facet.get('counts')
            if not isinstance(values, list) or any(
                not isinstance(item, dict) or type(item.get('name')) not in (str, int)
                for item in values
            ):
                raise QueryError(f'{field.lower()}_invalid_facet_values')
            if field == 'SPECIES_KEY' and any(not _pattern(str(item['name']), r'[1-9][0-9]{0,31}')
                                              for item in values):
                raise QueryError('species_key_invalid_facet_values')
            return len(values) >= limit
    raise QueryError(f'{field.lower()}_missing_facet')


def checked_results(response, stage, limit, offset=0):
    data = checked_response(response, stage, 'results', list)
    results = data['results']
    if len(results) > limit or any(not isinstance(item, dict) for item in results):
        raise QueryError(f'{stage}_invalid_records')
    if not results and type(data.get('count')) is int and data['count'] > offset:
        raise QueryError(f'{stage}_missing_records')
    if len(results) < limit and data.get('endOfRecords') is False:
        raise QueryError(f'{stage}_truncated_page')
    return results


def query_failure(code, error):
    return QueryError(str(error) if isinstance(error, QueryError) else code)


def check_taxonomy(data, species_key):
    name = data.get('species', data.get('canonicalName'))
    if str(data.get('key')) != str(species_key) or not isinstance(name, str) or not name.strip():
        raise QueryError('taxonomy_missing_species')
    for field in ('kingdom', 'phylum', 'class', 'order', 'family', 'genus', 'species',
                  'canonicalName', 'authorship'):
        if field in data and data[field] is not None and not isinstance(data[field], str):
            raise QueryError('taxonomy_invalid_hierarchy')
    if not any(data.get(field) for field in ('rank', 'kingdom', 'phylum', 'class', 'order', 'family', 'genus')):
        raise QueryError('taxonomy_missing_hierarchy')


def stable_supplementary(rows, columns):
    def canonical_value(value):
        if isinstance(value, dict):
            return {key: canonical_value(value[key]) for key in sorted(value)}
        if isinstance(value, list):
            return [canonical_value(item) for item in value]
        return value

    for row in rows:
        for column in row:
            row[column] = canonical_value(row[column])
    # Equal keys generate identical CSV rows. Stable sorting preserves all duplicates.
    return sorted(rows, key=lambda row: tuple('' if row[col] is None else str(row[col]) for col in columns))


class ExtractionRun:
    """Track only non-sensitive execution diagnostics and scientific output files."""

    def __init__(self, edition, entry_point, config, started_at=None):
        self.config = config
        self.software = software_metadata(edition, entry_point)
        self.started_at = started_at or utc_now()
        self.id = str(uuid4())
        self.identified = 0
        self.processed = 0
        self.occurrences = 0
        self.errors = {}

    def record_error(self, stage, error=None, species_key=None):
        # Never persist raw exceptions, URLs, response bodies, or request headers.
        if isinstance(error, QueryError):
            stage = str(error)
        item = self.errors.setdefault(stage, {'code': stage, 'count': 0, 'example_species_keys': []})
        item['count'] += 1
        if species_key is not None and len(item['example_species_keys']) < 5:
            item['example_species_keys'].append(str(species_key))

    def record_species(self, occurrences):
        self.processed += 1
        self.occurrences += occurrences

    def finish(self, directory, original=None, save_certificate=True):
        files = []
        for path in scientific_paths(directory):
            try:
                files.append(inspect_csv(path))
            except (OSError, ValueError, csv.Error):
                self.record_error('csv_inspection_failed')

        main_rows = sum(file['rows'] for file in files if file['name'].startswith('gbiflow_results'))
        supplementary_rows = sum(file['rows'] for file in files if file['name'].startswith('gbiflow_supplementary'))
        if self.identified != self.processed or main_rows != self.processed:
            self.record_error('species_counts_incomplete')
        if not self.errors and not valid_layout(files, self.config):
            self.record_error('csv_layout_incomplete')
        document = {
            'schema_version': SCHEMA_VERSION, 'run_id': self.id, 'started_at_utc': self.started_at,
            'finished_at_utc': utc_now(), 'software': self.software, 'configuration': self.config,
            'citations': {
                'software': f'Romano, G. M. and Suárez-Fontanella, D. GBIFlow {VERSION}. {REPOSITORY}',
                'data': 'GBIF Occurrence Search API (v1), accessed during the recorded UTC interval.',
                'source': 'https://api.gbif.org/v1/occurrence/search',
            },
            'results': {
                'status': 'INCOMPLETE' if self.errors else 'COMPLETE',
                'species_identified': self.identified, 'species_processed': self.processed,
                'occurrences': self.occurrences, 'main_rows': main_rows,
                'supplementary_rows': supplementary_rows, 'rows_exported': main_rows + supplementary_rows,
                'errors': list(self.errors.values()), 'files': files,
            },
        }
        if save_certificate:
            _write_json(directory, CERTIFICATE_NAME, document)
        report = None
        if original is not None:
            report = verify(directory, original, document)
        return document, report


def valid_layout(files, config):
    for stem, columns in (
        ('gbiflow_results', MAIN_COLUMNS),
        ('gbiflow_supplementary', config['supplementary']['columns']),
    ):
        group = [file for file in files if file['name'].startswith(stem)]
        if not columns:
            if group:
                return False
            continue
        required = {f'{stem}.csv'} if len(group) == 1 else {
            f'{stem}_part{i}.csv' for i in range(1, len(group) + 1)
        }
        if not group or {file['name'] for file in group} != required:
            return False
        limit = config['export']['rows_per_file']
        last_name = f'{stem}_part{len(group)}.csv'
        if any(file['columns'] != columns or file['rows'] > limit or (
            len(group) > 1 and (file['rows'] == 0 or (file['name'] != last_name and file['rows'] != limit))
        ) for file in group):
            return False
    return True


def _require(condition, detail):
    if not condition:
        raise CertificateError('INVALID_CERTIFICATE', detail)


def _pattern(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _integer(value):
    return type(value) is int and value >= 0


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 1024 and all(
        char.isprintable() for char in value
    )


def _utc_datetime(value):
    result = datetime.fromisoformat(value)
    _require(result.utcoffset() == timezone.utc.utcoffset(None), 'Timestamps must be UTC.')
    return result


def _validate_config(config, edition, rows_per_file):
    keys = config['taxon_keys']
    _require(isinstance(keys, list) and keys and all(_pattern(key, r'[0-9]{1,32}') and int(key) > 0
             for key in keys), 'Invalid taxon keys.')
    names = config['taxon_names']
    _require(isinstance(names, list) and names and all(_text(name) for name in names)
             and _text(config['taxon_name']) and _text(config['region']), 'Invalid taxon or region.')
    countries = config['countries']
    _require(isinstance(countries, list) and countries and all(_pattern(code, r'[A-Z]{2}')
             for code in countries), 'Invalid ISO country codes.')
    basis = config['basis_of_record']
    _require(_text(basis) and (basis == 'ALL' or all(item in BASIS - {'ALL'} for item in basis.split(','))),
             'Invalid basis of record.')
    coord = config['coordinates_filter']
    _require(coord in COORDINATES and config['hasCoordinate'] is COORDINATES[coord],
             'Invalid coordinate filter.')
    supp = config['supplementary']
    preset = supp['preset']
    columns = supp['columns']
    _require((preset in PRESETS or preset == 'Custom') and supp['enabled'] is (preset != 'NONE')
             and isinstance(columns, list) and all(_pattern(col, r'[A-Za-z][A-Za-z0-9_.:-]{0,127}') for col in columns)
             and (('species' in columns) if preset == 'Custom' else (columns == PRESETS[preset])),
             'Invalid supplementary preset or columns.')
    _require(supp['hasCoordinate'] is True, 'Invalid supplementary coordinate filter.')
    export = config['export']
    _require(_integer(export['rows_per_file']) and export['rows_per_file'] > 0, 'Invalid CSV partition limit.')
    reference_year = config['temporal_metrics']['reference_year']
    _require((edition == 'gui' and _integer(reference_year) and 1 <= reference_year <= 9999)
             or (edition == 'console' and reference_year is None), 'Invalid temporal reference year.')
    expected = configuration(
        edition, config['taxon_name'], keys, config['region'], countries, config['basis_of_record'],
        coord, supp['enabled'], preset, columns, rows_per_file, names,
    )
    expected['temporal_metrics'] = temporal_metrics(edition, reference_year)
    for section in ('inventory', 'temporal_metrics', 'export', 'supplementary'):
        _require(isinstance(config[section], dict) and expected[section].keys() <= config[section].keys(),
                 f'Missing {section} settings.')
        actual_json = json.dumps(config[section], sort_keys=True)
        if actual_json != json.dumps(expected[section], sort_keys=True):
            raise CertificateError('INCOMPATIBLE_VERSION', f'Unsupported {section} settings.')


def _validate_results(results, config):
    status = results['status']
    _require(status in ('COMPLETE', 'INCOMPLETE'), 'Invalid extraction status.')
    for field in ('species_identified', 'species_processed', 'occurrences', 'main_rows',
                  'supplementary_rows', 'rows_exported'):
        _require(_integer(results[field]), f'Invalid result count ({field}).')
    errors = results['errors']
    _require(isinstance(errors, list) and (bool(errors) == (status == 'INCOMPLETE')), 'Invalid extraction errors.')
    for error in errors:
        keys = error['example_species_keys']
        _require(_pattern(error['code'], r'[a-z0-9_]{1,80}') and _integer(error['count'])
                 and error['count'] > 0 and isinstance(keys, list) and len(keys) <= 5
                 and all(_pattern(key, r'[0-9]{1,32}') for key in keys), 'Invalid extraction error.')
    files = results['files']
    _require(isinstance(files, list), 'Missing CSV inventory.')
    seen = set()
    counts = {'results': 0, 'supplementary': 0}
    for file in files:
        name = file['name']
        _require(_pattern(name, r'gbiflow_(results|supplementary)(?:_[A-Za-z0-9_-]+)?\.csv')
                 and name not in seen and _pattern(file['sha256'], r'[0-9a-f]{64}')
                 and _integer(file['rows']) and _integer(file['bytes']) and file['bytes'] > 0
                 and isinstance(file['columns'], list) and all(_text(col) for col in file['columns']),
                 'Invalid CSV metadata or duplicate filename.')
        seen.add(name)
        counts[SCIENTIFIC_CSV.fullmatch(name).group(1)] += file['rows']
    _require(counts['results'] == results['main_rows'] and counts['supplementary'] == results['supplementary_rows']
             and sum(counts.values()) == results['rows_exported'], 'CSV row totals are inconsistent.')
    if status == 'COMPLETE':
        _require(results['species_identified'] == results['species_processed'] == results['main_rows']
                 and valid_layout(files, config), 'Complete certificate has an incomplete CSV inventory.')


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Duplicate JSON property.')
        result[key] = value
    return result


def load_certificate(path, edition, rows_per_file):
    try:
        with open(path, 'rb') as stream:
            content = stream.read(MAX_CERTIFICATE_BYTES + 1)
        _require(len(content) <= MAX_CERTIFICATE_BYTES, 'Certificate exceeds 64 MiB.')
        document = json.loads(content.decode('utf-8'), object_pairs_hook=_unique_keys)
        _require(type(document['schema_version']) is int and document['schema_version'] > 0,
                 'Invalid certificate schema version.')
        if document['schema_version'] != SCHEMA_VERSION:
            raise CertificateError('INCOMPATIBLE_VERSION', 'Unsupported certificate schema version.')
        UUID(document['run_id'])
        _require(_utc_datetime(document['started_at_utc']) <= _utc_datetime(document['finished_at_utc']),
                 'Invalid execution timestamps.')
        software = document['software']
        _require(software['edition'] in ('gui', 'console') and _text(software['version']), 'Invalid software identification.')
        if software['edition'] != edition or software['version'] != VERSION:
            raise CertificateError('INCOMPATIBLE_VERSION', 'Certificate uses a different GBIFlow edition or version.')
        fingerprints = software['fingerprints']
        _require(software['fingerprint_type'] in ('source', 'executable') and isinstance(fingerprints, dict)
                 and fingerprints and all(_text(name) and _pattern(digest, r'[0-9a-f]{64}')
                                          for name, digest in fingerprints.items()), 'Invalid software fingerprints.')
        _require(_text(software['python']) and _text(software['repository'])
                 and isinstance(software['dependencies'], dict)
                 and all(_text(name) and _text(value) for name, value in software['dependencies'].items()),
                 'Invalid runtime metadata.')
        if 'git_commit' in software:
            _require(_pattern(software['git_commit'], r'[0-9a-f]{40,64}'), 'Invalid Git revision.')
        citations = document['citations']
        _require(all(_text(citations[field]) for field in ('software', 'data', 'source')), 'Invalid citations.')
        config = document['configuration']
        _validate_config(config, edition, rows_per_file)
        _validate_results(document['results'], config)
        return document
    except CertificateError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        raise CertificateError('INVALID_CERTIFICATE', 'Unreadable JSON or missing or invalid certificate fields.') from exc


def verification_error(directory, error):
    report = {'schema_version': SCHEMA_VERSION, 'verified_at_utc': utc_now(), 'status': error.status,
              'original_run_id': None, 'new_run_id': None, 'reason': str(error), 'files': []}
    return _write_json(directory, VERIFICATION_NAME, report)


def verify(directory, original, new):
    before = {file['name']: file['sha256'] for file in original['results']['files']}
    after = {file['name']: file['sha256'] for file in new['results']['files']}
    # Include files that could not be inspected, so an extra CSV can never go unnoticed.
    for path in scientific_paths(directory):
        after.setdefault(path.name, None)
    comparisons = []
    for name in sorted(before.keys() | after.keys()):
        if name not in after:
            difference = 'MISSING'
        elif name not in before:
            difference = 'UNEXPECTED'
        elif after[name] is None:
            difference = 'UNREADABLE'
        else:
            difference = 'MATCH' if before[name] == after[name] else 'CHANGED'
        comparisons.append({'name': name, 'original_sha256': before.get(name),
                            'new_sha256': after.get(name), 'comparison': difference})
    if any(run['results']['status'] != 'COMPLETE' for run in (original, new)):
        status = 'INCOMPLETE'
    else:
        status = 'EXACT_MATCH' if before and all(item['comparison'] == 'MATCH' for item in comparisons) else 'MISMATCH'
    report = {
        'schema_version': SCHEMA_VERSION, 'verified_at_utc': utc_now(), 'status': status,
        'original_run_id': original['run_id'], 'new_run_id': new['run_id'],
        'original_status': original['results']['status'], 'new_status': new['results']['status'],
        'original_errors': original['results']['errors'], 'new_errors': new['results']['errors'],
        'files': comparisons,
    }
    _write_json(directory, VERIFICATION_NAME, report)
    return report
