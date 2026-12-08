import copy
from contextlib import redirect_stdout
import csv
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import requests

import GBIFlow_v1_0_console as console
import gbiflow_reproducibility as repro

try:
    import GBIFlow_v1_0_app as gui
except ModuleNotFoundError as error:
    if error.name not in ('tkinter', '_tkinter'):
        raise
    # The GUI worker is exercised through fake widgets on machines without Tk.
    stub = ModuleType('tkinter')
    stub.Tk = object
    stub.ttk = stub.filedialog = stub.messagebox = stub.scrolledtext = SimpleNamespace()
    with patch.dict(sys.modules, {'tkinter': stub}):
        gui = importlib.import_module('GBIFlow_v1_0_app')


EMAIL = 'private@example.test'
USERNAME = 'test-secret-user'
PASSWORD = 'test-secret-password'
COLUMNS = ['species', 'year', 'gbifID', 'dynamicProperties']
SPECIES = ['30', '2', '10']


class Response:
    def __init__(self, data=None, status=200):
        self.data = data
        self.status_code = status

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(f'Sensitive response header {PASSWORD}')


class FakeGBIF:
    def __init__(self, *, reverse=False, changed=False, failure=None, empty=False, paginated=False):
        self.reverse = reverse
        self.changed = changed
        self.failure = failure
        self.empty = empty
        self.paginated = paginated
        self.calls = []
        self.headers = {}

    def mount(self, *_):
        pass

    def get(self, url, params=None, **options):
        params = dict(params or {})
        self.calls.append((url, params))
        if url.endswith('/user/login'):
            if options.get('auth') != (USERNAME, PASSWORD):
                return Response(status=401)
            return Response({'email': EMAIL})
        if '/species/' in url:
            key = url.rsplit('/', 1)[-1]
            if key not in SPECIES:
                raise AssertionError(f'Unexpected taxon resolution call {url}')
            if key == '10' and self.failure == 'taxonomy':
                return Response({'key': 10})
            return Response({'key': int(key), 'canonicalName': f'Species {key}', 'kingdom': 'Plantae'})

        if params.get('facet') == 'speciesKey':
            if self.failure == 'inventory':
                raise requests.ConnectionError(EMAIL)
            species = [] if self.empty else SPECIES
            if self.reverse:
                species = list(reversed(species))
            return Response({'count': len(species), 'facets': [{
                'field': 'SPECIES_KEY', 'counts': [{'name': key} for key in species],
            }]})

        key = params['speciesKey']
        if params['limit'] == 0:
            if key == '10' and self.failure == 'metrics':
                return Response(status=503)
            total = 2 if not self.changed or key != '10' else 3
            return Response({'count': total, 'facets': [{'field': 'YEAR', 'counts': [
                {'name': '2012'}, {'name': '2024'},
            ]}]})
        if params['limit'] == 1:
            if key == '10' and self.failure == 'first_year' and params['sort'] == 'year,asc':
                return Response(status=503)
            return Response({'results': [{'year': 2012 if params['sort'] == 'year,asc' else 2024}]})

        if params['limit'] != 300 or params['hasCoordinate'] != 'true':
            raise AssertionError(f'Unexpected supplementary parameters {params}')
        offset = params['offset']
        if key == '10' and self.failure == 'supplementary' and offset == 300:
            raise requests.Timeout(PASSWORD)
        if self.paginated:
            size = 300 if offset == 0 else 1
        else:
            size = 2
        properties = {'z': ['a', {'z': 1, 'a': 2}], 'a': 'dato'}
        records = [
            {'species': f'Species {key}', 'year': 2012, 'gbifID': f'{key}00',
             'dynamicProperties': properties}
            for _ in range(size)
        ]
        if not self.paginated:
            records[0]['year'] = 2024
        if self.reverse:
            records.reverse()
            for item in records:
                item['dynamicProperties'] = {'a': 'dato', 'z': ['a', {'a': 2, 'z': 1}]}
        return Response({'results': records, 'endOfRecords': size < 300})


class Label(dict):
    def configure(self, **fields):
        self.update(fields)


class HeadlessGUI:
    _process_batch_gui = gui.GBIFlowGUIApp._process_batch_gui
    _run_workflow_worker = gui.GBIFlowGUIApp._run_workflow_worker
    _verification_summary = gui.GBIFlowGUIApp._verification_summary

    def __init__(self, config):
        self._resolve_extraction_configuration = Mock(return_value=config)
        self.lbl_status = Label()
        self.progressbar = Label()
        self.log = Mock()
        self._finish_execution = Mock()

    def _get_str(self, key):
        return gui.LANG_STRINGS['en'][key]

    def after(self, _, callback, *args):
        callback(*args)


class ReproducibilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch('time.sleep'))

    def config(self, edition, *, limit=2, supplementary=True):
        return repro.configuration(
            edition, 'Plantae', ['6'], 'Custom_ES_FR', ['ES', 'FR'], 'HUMAN_OBSERVATION',
            'WITHOUT_COORDINATES_ONLY', supplementary, 'Custom' if supplementary else 'NONE',
            COLUMNS if supplementary else [], limit,
        )

    def run_paths(self, config, session, *, original=None, order=None):
        edition = 'gui' if config['temporal_metrics']['method'] == 'occurrence_year_facet_v1' else 'console'
        module = gui if edition == 'gui' else console
        base = repro.new_verification_directory(self.root)
        finished = []
        evaluate = module.evaluate_single_species
        done = {key: threading.Event() for key in SPECIES}

        def reordered_workers(*args, **kwargs):
            result = evaluate(*args, **kwargs)
            key = args[1]
            index = order.index(key)
            if index:
                self.assertTrue(done[order[index - 1]].wait(3))
            finished.append(key)
            done[key].set()
            return result

        with patch.object(module, 'MAX_ROWS_PER_FILE', config['export']['rows_per_file']):
            with patch.object(module, 'evaluate_single_species', side_effect=reordered_workers if order else evaluate):
                if edition == 'gui':
                    interface = HeadlessGUI(config)
                    if original:
                        interface._resolve_extraction_configuration.side_effect = AssertionError('Resolved again')
                    with patch.object(gui.requests, 'Session', return_value=session):
                        interface._run_workflow_worker(base, USERNAME, PASSWORD, EMAIL, original=original)
                    if original:
                        interface._resolve_extraction_configuration.assert_not_called()
                        self.assertTrue(interface._finish_execution.call_args.args[0])
                else:
                    run = repro.ExtractionRun(edition, module.__file__, config)
                    console.run_extraction(session, EMAIL, base, config, run)
                    run.finish(base, original)
        if order:
            self.assertEqual(order, finished)
        certificate = repro.load_certificate(base / repro.CERTIFICATE_NAME, edition, config['export']['rows_per_file'])
        report = json.loads((base / repro.VERIFICATION_NAME).read_text()) if original else None
        return base, certificate, report

    def test_round_trip_parallel_results_are_identical_in_both_editions(self):
        for edition in ('console', 'gui'):
            with self.subTest(edition=edition):
                config = self.config(edition)
                if edition == 'gui':
                    config['temporal_metrics']['reference_year'] = 2020
                first_session = FakeGBIF()
                original_dir, original, _ = self.run_paths(config, first_session, order=SPECIES)
                second_session = FakeGBIF(reverse=True)
                result_dir, repeated, report = self.run_paths(
                    original['configuration'], second_session, original=original, order=SPECIES[::-1],
                )
                self.assertEqual(original['configuration'], config)
                self.assertEqual(repeated['configuration'], config)
                self.assertEqual(report['status'], 'EXACT_MATCH')
                self.assertNotEqual(original['run_id'], repeated['run_id'])
                stats = original['results']
                self.assertEqual((stats['species_identified'], stats['species_processed'], stats['occurrences'],
                                  stats['main_rows'], stats['supplementary_rows']), (3, 3, 6, 3, 6))
                self.assertEqual(len(stats['files']), 5)
                for file in stats['files']:
                    self.assertEqual((original_dir / file['name']).read_bytes(), (result_dir / file['name']).read_bytes())
                    self.assertEqual(repro.sha256_file(original_dir / file['name']), file['sha256'])
                with (original_dir / 'gbiflow_results_part1.csv').open(newline='') as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual([row['speciesKey'] for row in rows], ['2', '10'])
                if edition == 'gui':
                    self.assertEqual(rows[0]['last_year_recorded'], '2012')
                else:
                    self.assertEqual(rows[0]['last_year_recorded'], '2024')
                inventory = next(params for _, params in second_session.calls if params.get('facet') == 'speciesKey')
                self.assertEqual(inventory['taxonKey'], '6')
                self.assertEqual(inventory['country'], ['ES', 'FR'])
                self.assertEqual(inventory['hasCoordinate'], 'false')
                self.assertEqual(inventory['basisOfRecord'], 'HUMAN_OBSERVATION')

    def test_single_file_csvs_and_no_credentials(self):
        base, document, _ = self.run_paths(self.config('console', limit=10), FakeGBIF())
        self.assertEqual([item['name'] for item in document['results']['files']],
                         ['gbiflow_results.csv', 'gbiflow_supplementary.csv'])
        for credential in (EMAIL, USERNAME, PASSWORD):
            self.assertNotIn(credential, (base / repro.CERTIFICATE_NAME).read_text())

    def test_duplicate_rows_are_preserved_across_parts(self):
        _, document, _ = self.run_paths(
            self.config('console', limit=200), FakeGBIF(paginated=True),
        )
        self.assertEqual(document['results']['supplementary_rows'], 903)
        self.assertEqual(document['results']['status'], 'COMPLETE')

    def test_changed_response_is_mismatch(self):
        config = self.config('console')
        _, original, _ = self.run_paths(config, FakeGBIF())
        _, _, report = self.run_paths(config, FakeGBIF(changed=True), original=original)
        self.assertEqual(report['status'], 'MISMATCH')
        differences = [file for file in report['files'] if file['comparison'] != 'MATCH']
        self.assertEqual([file['name'] for file in differences], ['gbiflow_results_part1.csv'])
        self.assertNotEqual(differences[0]['original_sha256'], differences[0]['new_sha256'])

    def test_missing_and_unexpected_files_cannot_match(self):
        config = self.config('console', limit=2)
        _, original, _ = self.run_paths(config, FakeGBIF())
        _, _, report = self.run_paths(config, FakeGBIF(empty=True), original=original)
        self.assertEqual(report['status'], 'MISMATCH')
        self.assertEqual({item['comparison'] for item in report['files']}, {'MISSING', 'UNEXPECTED'})

    def test_supplementary_cap_and_pagination(self):
        for module in (console, gui):
            with self.subTest(module=module.__name__):
                calls = []

                def get(url, params, timeout):
                    calls.append(dict(params))
                    return Response({'results': [{'species': 'Example'}] * 300, 'endOfRecords': False})

                result = module.fetch_supplementary_occurrences(
                    SimpleNamespace(get=get), '2', ['ES'], 'ALL', ['species'], run=True,
                )
                self.assertEqual(len(result), 3000)
                self.assertEqual([call['offset'] for call in calls], list(range(0, 3000, 300)))
                self.assertTrue(all(call['limit'] == 300 and call['hasCoordinate'] == 'true' for call in calls))

    def test_empty_valid_and_inventory_network_error_are_distinct(self):
        config = self.config('console', supplementary=False)
        _, original, _ = self.run_paths(config, FakeGBIF(empty=True))
        self.assertEqual(original['results']['status'], 'COMPLETE')
        self.assertEqual(original['results']['files'][0]['rows'], 0)
        base, incomplete, report = self.run_paths(config, FakeGBIF(failure='inventory'), original=original)
        self.assertEqual(report['status'], 'INCOMPLETE')
        self.assertEqual(incomplete['results']['errors'][0]['code'], 'inventory_request_failed')
        self.assertNotIn(EMAIL, (base / repro.CERTIFICATE_NAME).read_text())

    def test_taxonomy_year_metrics_and_later_page_errors_are_reported(self):
        for edition, failure, code in (
            ('console', 'taxonomy', 'taxonomy_missing_species'),
            ('console', 'first_year', 'first_year_http_503'),
            ('gui', 'metrics', 'temporal_metrics_http_503'),
            ('gui', 'supplementary', 'supplementary_request_failed'),
        ):
            with self.subTest(edition=edition, failure=failure):
                config = self.config(edition, limit=500)
                _, original, _ = self.run_paths(config, FakeGBIF())
                base, incomplete, report = self.run_paths(
                    config, FakeGBIF(failure=failure, paginated=failure == 'supplementary'), original=original,
                )
                self.assertEqual(report['status'], 'INCOMPLETE')
                self.assertEqual(incomplete['results']['species_processed'], 2)
                self.assertIn(code, {error['code'] for error in incomplete['results']['errors']})
                self.assertNotIn(PASSWORD, (base / repro.VERIFICATION_NAME).read_text())
                _, _, repeat_report = self.run_paths(config, FakeGBIF(), original=incomplete)
                self.assertEqual(repeat_report['status'], 'INCOMPLETE')

    def test_resume_is_never_complete(self):
        config = self.config('console', supplementary=False, limit=10)
        base, _, _ = self.run_paths(config, FakeGBIF())
        run = repro.ExtractionRun('console', console.__file__, config)
        with patch.object(console, 'MAX_ROWS_PER_FILE', 10):
            console.run_extraction(FakeGBIF(), EMAIL, base, config, run)
        result, _ = run.finish(base)
        self.assertEqual(result['results']['status'], 'INCOMPLETE')
        self.assertIn('unverified_resume', {error['code'] for error in result['results']['errors']})

    def test_output_directory_is_reserved_across_overlapping_runs(self):
        destination = self.root / 'extraction'
        first = repro.reserve_output_directory(destination)
        try:
            second = repro.reserve_output_directory(destination)
            self.assertEqual(second, self.root / 'extraction_v2')
            repro.release_output_directory(second)
            (first / 'gbiflow_results.csv').touch()
        finally:
            repro.release_output_directory(first)
        self.assertEqual(first, destination)
        self.assertFalse((first / repro.OUTPUT_RESERVATION).exists())
        self.assertTrue((first / 'gbiflow_results.csv').exists())

    def test_invalid_and_incompatible_certificates(self):
        base, document, _ = self.run_paths(self.config('console'), FakeGBIF())
        path = base / repro.CERTIFICATE_NAME
        cases = [
            ('INVALID_CERTIFICATE', lambda d: d['configuration'].update(taxon_keys=['not-a-key'])),
            ('INVALID_CERTIFICATE', lambda d: d['configuration']['supplementary'].update(hasCoordinate=False)),
            ('INVALID_CERTIFICATE', lambda d: d['results']['files'][0].update(name='../other.csv')),
            ('INVALID_CERTIFICATE', lambda d: d['results']['files'].clear()),
            ('INVALID_CERTIFICATE', lambda d: d['results']['files'].append(d['results']['files'][0])),
            ('INCOMPATIBLE_VERSION', lambda d: d.update(schema_version=2)),
            ('INCOMPATIBLE_VERSION', lambda d: d['software'].update(version='3.9.2')),
            ('INCOMPATIBLE_VERSION', lambda d: d['software'].update(edition='gui')),
            ('INCOMPATIBLE_VERSION', lambda d: d['configuration']['temporal_metrics'].update(method='other')),
        ]
        for status, change in cases:
            modified = copy.deepcopy(document)
            change(modified)
            path.write_text(json.dumps(modified), encoding='utf-8')
            with self.assertRaises(repro.CertificateError) as err:
                repro.load_certificate(path, 'console', 2)
            self.assertEqual(err.exception.status, status)
        path.write_text('{"schema_version": 1, "schema_version": 1}', encoding='utf-8')
        with self.assertRaises(repro.CertificateError) as err:
            repro.load_certificate(path, 'console', 2)
        report = repro.verification_error(base, err.exception)
        self.assertEqual(json.loads(report.read_text())['status'], 'INVALID_CERTIFICATE')

    def test_console_replay_menu_uses_original_configuration(self):
        config = self.config('console')
        original_dir, original, _ = self.run_paths(config, FakeGBIF())
        original_path = original_dir / repro.CERTIFICATE_NAME
        original_bytes = original_path.read_bytes()
        destination = repro.new_verification_directory(self.root)
        session = FakeGBIF()
        with patch.object(console, 'MAX_ROWS_PER_FILE', 2), patch('builtins.input', side_effect=['2', str(original_path), 'yes']), \
             patch.object(console, 'check_local_file_checksum'), patch.object(console, 'wait_for_exit'), \
             patch.object(console, 'setup_environment_and_drive', return_value=destination) as folder, \
             patch.object(console, 'setup_session_and_credentials', return_value=(session, EMAIL)), \
             patch.object(console, 'select_taxonomic_group', side_effect=AssertionError('Resolved again')):
            console.main()
        folder.assert_called_once_with(verification=True)
        report = json.loads((destination / repro.VERIFICATION_NAME).read_text())
        self.assertEqual(report['original_run_id'], original['run_id'])
        self.assertEqual(report['status'], 'EXACT_MATCH')
        self.assertEqual(original_path.read_bytes(), original_bytes)

    def test_standard_extraction_without_certificate(self):
        for edition in ('console', 'gui'):
            config = self.config(edition, limit=10)
            base = repro.new_verification_directory(self.root)
            session = FakeGBIF()
            if edition == 'gui':
                app = HeadlessGUI(config)
                with patch.object(gui.requests, 'Session', return_value=session):
                    app._run_workflow_worker(base, USERNAME, PASSWORD, EMAIL, save_certificate=False)
            else:
                console.run_extraction(session, EMAIL, base, config)
            self.assertTrue((base / 'gbiflow_results.csv').is_file())
            self.assertTrue((base / 'gbiflow_supplementary.csv').is_file())
            self.assertTrue((base / 'gbiflow_checkpoint.json').is_file())
            self.assertTrue((base / 'gbiflow_citation_metadata.txt').is_file())
            self.assertFalse((base / repro.CERTIFICATE_NAME).exists())

    def test_all_gui_languages_include_certificate_strings(self):
        expected = set(gui.LANG_STRINGS['en'])
        for language in gui.LANGUAGES.values():
            self.assertTrue({key for key in expected if key.startswith('repro_') or 'certificate' in key}
                            <= set(gui.LANG_STRINGS[language]))

    def test_synthetic_certificate_uses_current_schema(self):
        sample = Path(__file__).resolve().parents[1] / 'examples' / 'gbiflow_reproducibility_certificate_sample.json'
        document = repro.load_certificate(sample, 'console', console.MAX_ROWS_PER_FILE)
        self.assertEqual(document['results']['status'], 'COMPLETE')


if __name__ == '__main__':
    unittest.main()
