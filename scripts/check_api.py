"""Diagnose actual backend/proxy HTTP responses; in-process checks are explicitly separate."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
GEO_PATHS = ('/api/geo/catalog', '/api/geo/context')
EXTENTS = {'meknes': '-5.589,33.86,-5.519,33.93', 'fes': '-5.038,34.0,-4.968,34.07'}


def source_fingerprint():
    # HTTP diagnostics must not import/start the app or require its scientific dependencies.
    return hashlib.sha256((ROOT/'backend/app/main.py').read_bytes() + (ROOT/'backend/app/geography.py').read_bytes()).hexdigest()


class NonJSONResponse(ValueError):
    def __init__(self, status, content_type, body):
        super().__init__('Expected JSON, received ' + (content_type or 'an undeclared content type'))
        self.status = status
        self.content_type = content_type
        self.preview = body[:4096].decode('utf-8', errors='replace')


def http_fetch(base, timeout):
    host = urllib.parse.urlsplit(base).hostname
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if host in ('localhost', '127.0.0.1', '::1') else urllib.request.build_opener()

    def fetch(path):
        fetch.last_headers = None
        fetch.last_status = None
        request = urllib.request.Request(base.rstrip('/') + path, headers={'Accept': 'application/json'})
        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            response = exc  # Preserve the real status/body, including 404 and 503.
        with response:
            fetch.last_status = response.status
            fetch.last_headers = dict(response.headers.items())
            # Keep familiar case-insensitive lookup keys in the JSON report.
            fetch.last_headers = {key.lower(): value for key,value in fetch.last_headers.items()}
            body = response.read(2_000_001)
            if len(body) > 2_000_000:
                raise ValueError('Diagnostic JSON response exceeds 2 MB')
            try:
                data = json.loads(body)
            except (ValueError, UnicodeDecodeError) as exc:
                raise NonJSONResponse(response.status, response.headers.get('Content-Type'), body) from exc
            return response.status, data
    fetch.base_url = base.rstrip('/')
    return fetch


def inspect_response(path, status, data):
    result = {'http_status': status, 'response_keys': list(data) if isinstance(data, dict) else [], 'result': 'server_or_data_error' if status>=500 else 'http_not_found' if status==404 else 'unexpected_response', 'response_body': data}
    if not isinstance(data, dict):
        return result
    result['detail'] = data.get('detail')
    if status >= 400:
        result['response_body'] = data
    endpoint = path.split('?')[0]
    if status == 404:
        result['result'] = 'route_missing' if data.get('detail') == 'Not Found' else 'domain_not_found'
    elif endpoint == '/api/system/health' and status == 200:
        routes=data.get('geographic_routes') if isinstance(data.get('geographic_routes'),dict) else {}
        result.update(result='healthy' if data.get('status') == 'ok' and data.get('application') == 'urbanpulse-ai' and not data.get('source_changed_since_start',False) and all(routes.get(name) is True for name in ('catalog','context')) else 'wrong_or_legacy_application',
                      application=data.get('application'), api_version=data.get('api_version'), source_fingerprint=data.get('source_fingerprint'),
                      import_target=data.get('import_target'), geographic_routes=data.get('geographic_routes'),
                      process_id=data.get('process_id'),started_at=data.get('started_at'),source_changed_since_start=data.get('source_changed_since_start'))
    elif endpoint == '/api/openapi.json' and status == 200 and isinstance(data.get('paths'), dict):
        routes = {route: isinstance(data['paths'].get(route), dict) and 'get' in data['paths'][route] for route in GEO_PATHS}
        result.update(result='routes_declared' if all(routes.values()) else 'geographic_routes_missing', routes=routes,
                      application_title=(data.get('info') if isinstance(data.get('info'), dict) else {}).get('title'),
                      api_version=(data.get('info') if isinstance(data.get('info'), dict) else {}).get('version'),
                      related_paths=[p for p in data['paths'] if p.endswith(('/catalog', '/context'))])
    elif endpoint == '/api/geo/catalog' and status == 200 and isinstance(data.get('layers'), list) and isinstance(data.get('study_area'), dict):
        city = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('city', [None])[0]
        area = data.get('study_area') or {}
        valid=all(isinstance(layer,dict) and isinstance(layer.get('id'),str) and isinstance(layer.get('label'),str) and isinstance(layer.get('colors'),list) and len(layer['colors'])>=2 and isinstance(layer.get('range'),list) and len(layer['range'])==2 and layer.get('status') in ('connected','unavailable') and (layer.get('dataset') is None or isinstance(layer.get('dataset'),dict) and isinstance(layer['dataset'].get('periods'),dict)) for layer in data['layers']) and bool(data['layers']) and isinstance(data.get('geography'),dict)
        result.update(result=('catalog_ok' if valid else 'invalid_catalog_schema') if area.get('study_area_id') == city else 'study_area_mismatch', layer_count=len(data['layers']),
                      study_area=area.get('study_area_id'), data_status=(data.get('geography') if isinstance(data.get('geography'), dict) else {}).get('status', 'not declared'))
    elif endpoint == '/api/geo/context' and data.get('type') == 'FeatureCollection' and isinstance(data.get('features'), list) and isinstance(data.get('metadata'), dict):
        metadata = data.get('metadata') or {}
        if status == 200:
            city = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('city', [None])[0]
            valid=all(isinstance(feature,dict) and feature.get('type')=='Feature' and isinstance(feature.get('geometry'),dict) and isinstance(feature.get('properties'),dict) for feature in data['features'])
            result['result'] = ('context_ok' if valid and metadata.get('status')=='available' else 'invalid_context_schema') if metadata.get('city') == city else 'study_area_mismatch'
        elif status == 503 and metadata.get('status') == 'unavailable' and metadata.get('reason') == 'snapshot_missing' and metadata.get('city') == urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('city', [None])[0] and not data['features']:
            result['result'] = 'data_unavailable'
        result.update(data_status=metadata.get('status'), feature_count=len(data['features']), reason=metadata.get('reason'))
    elif status >= 500:
        result['result'] = 'server_or_data_error'
    return result


def check(fetch):
    report = {'expected_source_fingerprint': source_fingerprint(), 'checked_at': datetime.now(timezone.utc).isoformat(), 'responses': {}}
    urls = ['/api/system/health', '/api/openapi.json']
    for city, extent in EXTENTS.items():
        urls.extend([f'/api/geo/catalog?city={city}', f'/api/geo/context?city={city}',
                     f'/api/geo/context?city={city}&bbox={extent}&zoom=13.2&limit=2500'])
    for path in urls:
        started=time.perf_counter()
        try:
            status, data = fetch(path)
            report['responses'][path] = inspect_response(path, status, data)
        except NonJSONResponse as exc:
            report['responses'][path] = {'http_status': exc.status, 'result': 'non_json_response', 'content_type': exc.content_type, 'body_preview': exc.preview}
        except (OSError, ValueError) as exc:
            report['responses'][path] = {'http_status': getattr(fetch,'last_status',None), 'result': 'connection_error' if isinstance(exc, OSError) else 'invalid_response', 'error': str(exc)}
        report['responses'][path]['url']=getattr(fetch,'base_url','in-process:')+path
        report['responses'][path]['elapsed_ms']=round((time.perf_counter()-started)*1000,2)
        if hasattr(fetch, 'last_headers'):
            report['responses'][path]['response_headers'] = fetch.last_headers
    health = report['responses'][urls[0]]
    declaration = report['responses'][urls[1]]
    report['backend_identity_matches'] = health.get('result') == 'healthy' and health.get('source_fingerprint') == report['expected_source_fingerprint']
    geographic = [report['responses'][url] for url in urls[2:]]
    report['geographic_routes_verified'] = declaration.get('result') == 'routes_declared' and all(r['result'] in ('catalog_ok', 'context_ok', 'data_unavailable') for r in geographic)
    report['context_http_200'] = all(r.get('http_status') == 200 for url, r in report['responses'].items() if url.startswith('/api/geo/context'))
    report['diagnoses'] = []
    if any(r['result'] == 'connection_error' for r in report['responses'].values()):
        report['diagnoses'].append('Transport failure: inspect each URL, status and error. A null HTTP status means no response was received; check process, port and local network permissions.')
    if health.get('http_status') is not None and not report['backend_identity_matches']:
        report['diagnoses'].append('Backend identity is different, stale or unverifiable. Compare application/version/fingerprint and restart the intended checkout; this alone does not identify the process.')
    if declaration.get('result') == 'geographic_routes_missing':
        report['diagnoses'].append('Responding OpenAPI document does not declare both geographic GET routes. Inspect import target, router registration and related_paths for a different prefix.')
    if any(r['result'] == 'route_missing' for r in geographic):
        report['diagnoses'].append('Actual geographic HTTP 404 received. The responding app or proxy does not serve the requested path; no fallback data was substituted.')
    if any(r['result'] == 'data_unavailable' for r in geographic):
        report['diagnoses'].append('Context route responded with explicit 503 snapshot_missing: route exists, but genuine local OSM data is unavailable.')
    if any(r['result'] == 'non_json_response' for r in report['responses'].values()):
        report['diagnoses'].append('Non-JSON HTTP response: check whether an HTML frontend, proxy error page or another service answered. See status/content_type/body_preview.')
    report['operational_data_claim'] = False
    return report


def compare_components(reports):
    backend, proxy = reports.get('backend'), reports.get('frontend_proxy')
    if not backend or not proxy:
        return 'Direct backend and frontend proxy were not both checked.'
    if backend['backend_identity_matches'] and backend['geographic_routes_verified']:
        if not proxy['backend_identity_matches'] or not proxy['geographic_routes_verified']:
            return 'Direct backend passed; frontend proxy failed. Check API_PROXY_TARGET in the Vite process and restart Vite.'
        direct_status = {p: (r.get('http_status'), r.get('result')) for p, r in backend['responses'].items()}
        proxy_status = {p: (r.get('http_status'), r.get('result')) for p, r in proxy['responses'].items()}
        return 'Direct backend and Vite proxy match (unavailable data may still return 503).' if direct_status == proxy_status else 'Both route checks passed, but direct/proxy statuses differ; inspect each response.'
    return 'Direct backend failed or could not be verified; proxy correctness cannot be established. Inspect component responses before changing routing.'


def proxy_matches_backend(reports):
    if 'backend' not in reports or 'frontend_proxy' not in reports:
        return None
    backend,proxy=reports['backend'],reports['frontend_proxy']
    if not all(report['backend_identity_matches'] and report['geographic_routes_verified'] for report in (backend,proxy)):
        return False
    direct_health=backend['responses']['/api/system/health']
    proxy_health=proxy['responses']['/api/system/health']
    return direct_health.get('process_id')==proxy_health.get('process_id') and all(
        (response.get('http_status'),response['result'])==(proxy['responses'][path].get('http_status'),proxy['responses'][path]['result'])
        for path,response in backend['responses'].items())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-url', default='http://127.0.0.1:8000')
    parser.add_argument('--frontend-url', help='Also test actual HTTP responses through Vite, e.g. http://127.0.0.1:5173')
    parser.add_argument('--in-process', action='store_true', help='ASGI checkout tests only; does NOT verify running servers or Vite')
    parser.add_argument('--timeout', type=float, default=5)
    parser.add_argument('--require-context', action='store_true', help='Also fail if context is unavailable rather than HTTP 200')
    parser.add_argument('--output', help='Save diagnostics JSON')
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.in_process and args.frontend_url:
        parser.error('--in-process cannot test a frontend URL; run HTTP diagnostics separately')
    reports = {}
    if args.in_process:
        sys.path.insert(0, str(ROOT))
        from backend.app.main import app
        from fastapi.testclient import TestClient
        with TestClient(app) as client:
            reports['in_process'] = check(lambda path: (lambda r: (r.status_code, r.json()))(client.get(path)))
    else:
        for name, base in [('backend', args.api_url), ('frontend_proxy', args.frontend_url)]:
            if not base:
                continue
            parsed = urllib.parse.urlsplit(base)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
                parser.error('Use an HTTP(S) base URL without credentials, query or fragment')
            reports[name] = check(http_fetch(base, args.timeout))
    matches=proxy_matches_backend(reports)
    report = {'verification_mode': 'in_process_only' if args.in_process else 'actual_http', 'components': reports, 'proxy_matches_backend':matches, 'summary': compare_components(reports)}
    if matches is False:
        report['summary']+=' Direct/proxy identity or response checks did not match; validation failed.'
    text = json.dumps(report, indent=2)
    print(text)
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text+'\n')
    return 0 if matches is not False and all(r['backend_identity_matches'] and r['geographic_routes_verified'] and (not args.require_context or r['context_http_200']) for r in reports.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
