"""Temporary service fixtures test diagnostic failures; none represent actual observations."""
import importlib.util
from pathlib import Path
import json
import subprocess
import sys
import urllib.error
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import geography

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('check_api', ROOT/'scripts/check_api.py')
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)

@pytest.fixture
def actual_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(geography, 'DATA_DIR', tmp_path)
    monkeypatch.delenv('MAP_DATA_CATALOG', raising=False)
    monkeypatch.delenv('STUDY_AREA_REGISTRY', raising=False)
    with TestClient(app) as client:
        yield lambda path: (lambda r: (r.status_code, r.json()))(client.get(path))


def test_checks_both_cities_plain_and_viewport_context(actual_checkout):
    report = diag.check(actual_checkout)
    assert report['backend_identity_matches'] and report['geographic_routes_verified']
    assert not report['context_http_200']
    for city in ('meknes', 'fes'):
        assert report['responses'][f'/api/geo/catalog?city={city}']['result'] == 'catalog_ok'
        assert report['responses'][f'/api/geo/context?city={city}']['http_status'] == 503
    assert len(report['responses']) == 8
    assert 'snapshot_missing' in ' '.join(report['diagnoses'])


def test_actual_404_is_distinct_from_a_missing_snapshot(actual_checkout):
    def route_missing(path):
        return (404, {'detail': 'Not Found'}) if path.startswith('/api/geo/') else actual_checkout(path)
    report = diag.check(route_missing)
    assert not report['geographic_routes_verified']
    assert report['responses']['/api/geo/catalog?city=meknes']['result'] == 'route_missing'
    assert 'Actual geographic HTTP 404' in ' '.join(report['diagnoses'])
    assert 'frontend proxy failed' in diag.compare_components({'backend': diag.check(actual_checkout), 'frontend_proxy': report})


def test_old_backend_identity_and_different_prefix_are_identified(actual_checkout):
    def wrong_app(path):
        if path == '/api/system/health':
            return 200, {'status': 'ok', 'application': 'urbanpulse-ai', 'api_version': 'old', 'source_fingerprint': 'old'}
        if path == '/api/openapi.json':
            return 200, {'paths': {'/geo/catalog': {'get': {}}, '/geo/context': {'get': {}}}}
        return actual_checkout(path)
    report = diag.check(wrong_app)
    assert not report['backend_identity_matches'] and not report['geographic_routes_verified']
    assert report['responses']['/api/openapi.json']['related_paths'] == ['/geo/catalog', '/geo/context']
    assert 'different, stale or unverifiable' in ' '.join(report['diagnoses'])


def test_catalog_503_and_cross_city_catalog_are_not_success(actual_checkout):
    for replacement, result in [((503, {'detail': 'Catalog inaccessible'}), 'server_or_data_error'),
                                ((200, {'layers': [], 'study_area': {'study_area_id': 'fes'}}), 'study_area_mismatch')]:
        report = diag.check(lambda path: replacement if path == '/api/geo/catalog?city=meknes' else actual_checkout(path))
        assert not report['geographic_routes_verified']
        assert report['responses']['/api/geo/catalog?city=meknes']['result'] == result


def test_network_denial_does_not_claim_an_http_status():
    def denied(path):
        raise urllib.error.URLError(PermissionError(1, 'Operation not permitted'))
    report = diag.check(denied)
    assert not report['backend_identity_matches'] and not report['geographic_routes_verified']
    assert all(r['http_status'] is None and r['result'] == 'connection_error' for r in report['responses'].values())


def test_non_json_response_keeps_actual_http_status_and_content_type():
    def html(path):
        raise diag.NonJSONResponse(502, 'text/html', b'<html>TEST proxy error</html>')
    report = diag.check(html)
    assert not report['geographic_routes_verified']
    assert report['responses']['/api/system/health']['http_status'] == 502
    assert report['responses']['/api/system/health']['content_type'] == 'text/html'
    assert diag.inspect_response('/api/geo/catalog?city=meknes', 200, {'layers': [], 'study_area': []})['result'] == 'unexpected_response'
    assert diag.inspect_response('/api/geo/context?city=meknes', 200, {'type': 'FeatureCollection', 'features': [], 'metadata': 'invalid'})['result'] == 'unexpected_response'


def test_http_diagnostic_can_run_without_backend_dependencies():
    result = subprocess.run([sys.executable, '-S', str(ROOT/'scripts/check_api.py'), '--help'], capture_output=True, text=True)
    assert result.returncode == 0
    assert '--frontend-url' in result.stdout


def test_exit_codes_keep_route_health_separate_from_data_availability(tmp_path, monkeypatch, actual_checkout, capsys):
    monkeypatch.setattr(diag, 'http_fetch', lambda base, timeout: actual_checkout)
    args = ['--frontend-url', 'http://test.invalid', '--output', str(tmp_path/'diagnostic.json')]
    assert diag.main(args) == 0
    report = json.loads((tmp_path/'diagnostic.json').read_text())
    assert 'Direct backend and Vite proxy match' in report['summary']
    assert diag.main(args + ['--require-context']) == 1
    capsys.readouterr()


def test_http_error_preserves_server_headers_and_parsed_response_body(monkeypatch):
    import io
    from email.message import Message
    headers=Message();headers['server']='TEST uvicorn';headers['content-type']='application/json'
    class Opener:
        def open(self, request, timeout):
            raise urllib.error.HTTPError(request.full_url,404,'Not Found',headers,io.BytesIO(b'{"detail":"Not Found"}'))
    monkeypatch.setattr(diag.urllib.request,'build_opener',lambda *args:Opener())
    report=diag.check(diag.http_fetch('http://127.0.0.1:8000',1))
    response=report['responses']['/api/geo/catalog?city=meknes']
    assert response['http_status']==404 and response['result']=='route_missing'
    assert response['response_headers']['server']=='TEST uvicorn'
    assert response['response_headers']['content-type']=='application/json'
    assert response['response_body']=={'detail':'Not Found'}
    assert response['url']=='http://127.0.0.1:8000/api/geo/catalog?city=meknes'
    assert response['elapsed_ms']>=0


def test_invalid_success_and_non_object_server_errors_are_not_healthy(actual_checkout):
    for replacement,result in [((200,{'layers':[],'study_area':{'study_area_id':'meknes'}}),'invalid_catalog_schema'),
                               ((500,['TEST server failure']),'server_or_data_error')]:
        report=diag.check(lambda path:replacement if path=='/api/geo/catalog?city=meknes' else actual_checkout(path))
        assert not report['geographic_routes_verified']
        response=report['responses']['/api/geo/catalog?city=meknes']
        assert response['result']==result and response['response_body']==replacement[1]


def test_stale_source_or_missing_route_flags_fail_identity(actual_checkout):
    for patch in ({'source_changed_since_start':True},{'geographic_routes':{'catalog':True,'context':False}},{'geographic_routes':None}):
        def changed(path):
            status,data=actual_checkout(path)
            return status,{**data,**patch} if path=='/api/system/health' else data
        assert not diag.check(changed)['backend_identity_matches']


def test_a_different_proxy_backend_fails_even_when_both_contracts_pass(actual_checkout,monkeypatch,capsys):
    def proxy(path):
        status,data=actual_checkout(path)
        return status,{**data,'process_id':-1} if path=='/api/system/health' else data
    monkeypatch.setattr(diag,'http_fetch',lambda base,timeout:proxy if base=='http://proxy.invalid' else actual_checkout)
    assert diag.main(['--frontend-url','http://proxy.invalid'])==1
    report=json.loads(capsys.readouterr().out)
    assert report['proxy_matches_backend'] is False
    assert all(component['geographic_routes_verified'] for component in report['components'].values())
