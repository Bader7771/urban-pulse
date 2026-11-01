"""Start and verify this checkout's backend and Vite together (macOS/Linux)."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import check_api

ROOT = Path(__file__).resolve().parents[1]


def listeners(port):
    result = subprocess.run(['lsof', '-nP', '-a', f'-iTCP:{port}', '-sTCP:LISTEN', '-Fpc'], capture_output=True, text=True)
    if result.returncode not in (0, 1):
        raise RuntimeError('Cannot inspect port ownership: '+result.stderr.strip())
    records = {}
    pid = None
    for line in result.stdout.splitlines():
        if line.startswith('p'):
            pid = int(line[1:])
        elif line.startswith('c') and pid is not None:
            records[pid] = line[1:]
    return records


def project_listener(pid, command):
    result = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True, text=True)
    directories = [Path(line[1:]).resolve() for line in result.stdout.splitlines() if line.startswith('n')]
    return result.returncode == 0 and any(path in (ROOT, ROOT/'backend', ROOT/'frontend') for path in directories) and command.lower().startswith(('python', 'uvicorn', 'node', 'npm', 'vite'))


def prepare_ports(ports, restart):
    occupied = {port: listeners(port) for port in ports}
    pids = {pid: command for owners in occupied.values() for pid, command in owners.items()}
    if not pids:
        return
    if not restart:
        raise RuntimeError(f'Ports already occupied: {occupied}. Stop those servers or run npm start -- --restart to replace project-owned listeners.')
    # Validate every listener before stopping any; never kill unrelated services.
    for pid, command in pids.items():
        if not project_listener(pid, command):
            raise RuntimeError(f'Refusing to stop PID {pid} ({command}): it is not an identified listener from this project. Free the port manually.')
    for pid, command in pids.items():
        # Stopping a reload supervisor can also stop its listening child.
        if not any(pid in listeners(port) for port in ports):
            continue
        # Re-check ownership immediately before signalling the process.
        if not project_listener(pid, command):
            raise RuntimeError(f'Ownership changed for PID {pid}; no signal sent.')
        print(f'Stopping existing project listener {pid} ({command})', flush=True)
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic()+8
    while time.monotonic()<deadline:
        if not any(listeners(port) for port in ports):
            return
        time.sleep(.2)
    raise RuntimeError('Project ports are still occupied after SIGTERM. Stop the existing supervisor in its terminal; no forced kill was attempted.')


def wait_health(base, process, timeout=40):
    fetch = check_api.http_fetch(base, .8)
    deadline = time.monotonic()+timeout
    last = 'No response'
    while time.monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError(f'Server exited with code {process.returncode}; inspect .runtime logs.')
        try:
            status, data = fetch('/api/system/health')
            if (status == 200 and isinstance(data, dict) and data.get('status') == 'ok'
                    and data.get('application') == 'urbanpulse-ai'
                    and data.get('source_fingerprint') == check_api.source_fingerprint()
                    and not data.get('source_changed_since_start')
                    and isinstance(data.get('geographic_routes'), dict)
                    and all(data.get('geographic_routes', {}).get(name) is True for name in ('catalog', 'context'))):
                return
            last = f'HTTP {status}: {data}'
        except (OSError, ValueError) as exc:
            last = str(exc)
        time.sleep(.2)
    raise RuntimeError(f'{base}/api/system/health did not become ready: {last}')


def stop_children(children):
    for child in reversed(children):
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for child in children:
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            # These are process groups created by this supervisor only.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restart', action='store_true', help='Replace Python/Node listeners whose working directory is this project')
    parser.add_argument('--api-port', type=int, default=8000)
    parser.add_argument('--frontend-port', type=int, default=5173)
    args = parser.parse_args(argv)
    if any(port<1 or port>65535 for port in (args.api_port, args.frontend_port)) or args.api_port==args.frontend_port:
        parser.error('Choose two distinct ports between 1 and 65535')
    children, logs = [], []
    def terminate(signum, frame):
        raise KeyboardInterrupt
    previous_signal=signal.signal(signal.SIGTERM,terminate)
    try:
        if not shutil.which('lsof') or not shutil.which('npm'):
            raise RuntimeError('npm and lsof must be installed and available on PATH.')
        python = ROOT/'.venv/bin/python'
        if not python.exists() or not (ROOT/'frontend/node_modules/.bin/vite').exists():
            raise RuntimeError('Dependencies missing. Install backend requirements into .venv and run npm --prefix frontend ci first.')
        # Validate the checkout before replacing a running server.
        subprocess.run([str(python), '-c', 'from backend.app.main import health; h=health(); assert h["status"]=="ok" and all(h["geographic_routes"].values())'], cwd=ROOT, check=True)
        prepare_ports((args.api_port, args.frontend_port), args.restart)
        runtime = ROOT/'.runtime'
        runtime.mkdir(exist_ok=True)
        backend_url = f'http://127.0.0.1:{args.api_port}'
        frontend_url = f'http://127.0.0.1:{args.frontend_port}'
        env = {**os.environ, 'PYTHONUNBUFFERED': '1', 'API_PROXY_TARGET': backend_url}
        commands = [
            ('backend', [str(python), '-m', 'uvicorn', 'backend.app.main:app', '--reload', '--reload-dir', str(ROOT/'backend/app'), '--host', '127.0.0.1', '--port', str(args.api_port)], backend_url),
            ('frontend', ['npm', '--prefix', 'frontend', 'run', 'dev', '--', '--host', '127.0.0.1', '--port', str(args.frontend_port), '--strictPort'], frontend_url),
        ]
        for name, command, base in commands:
            log = (runtime/f'{name}.log').open('a')
            log.write(f'\n=== {datetime.now(timezone.utc).isoformat()} {name} ===\n');log.flush();logs.append(log)
            print(f'Starting {name}: {base} (log: {log.name})', flush=True)
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            children.append(child)
            wait_health(base, child)
        report_path = runtime/'api-check.json'
        with report_path.open('w') as output:
            result = subprocess.run([str(python), str(ROOT/'scripts/check_api.py'), '--api-url', backend_url, '--frontend-url', frontend_url], cwd=ROOT, stdout=output)
        if result.returncode:
            raise RuntimeError(f'Direct/proxy geographic contract checks failed. Read {report_path}.')
        print(f'Verified both cities through the backend and Vite proxy. Open {frontend_url}\nMissing OSM snapshots remain unavailable (503), not demonstration geometry.\nKeep this terminal open; Ctrl+C stops both servers. Evidence: {report_path}', flush=True)
        while True:
            for child in children:
                if child.poll() is not None:
                    raise RuntimeError(f'Server PID {child.pid} exited with code {child.returncode}; inspect .runtime logs.')
            time.sleep(.5)
    except KeyboardInterrupt:
        print('\nStopping UrbanPulse servers.', flush=True)
        return 0
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'UrbanPulse startup failed: {exc}', file=sys.stderr)
        return 1
    finally:
        stop_children(children)
        for log in logs:
            log.close()
        signal.signal(signal.SIGTERM,previous_signal)


if __name__ == '__main__':
    raise SystemExit(main())
