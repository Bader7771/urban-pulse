"""Startup ownership and readiness checks; no real processes are signalled."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
spec=importlib.util.spec_from_file_location('urbanpulse_dev',ROOT/'scripts/dev.py')
dev=importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


def test_occupied_port_requires_explicit_restart(monkeypatch):
    monkeypatch.setattr(dev,'listeners',lambda port:{123:'Python'} if port==8000 else {})
    monkeypatch.setattr(dev.os,'kill',lambda *args:pytest.fail('No restart was requested'))
    with pytest.raises(RuntimeError,match='Ports already occupied'):
        dev.prepare_ports((8000,5173),False)


def test_unrelated_listener_prevents_any_restart(monkeypatch):
    monkeypatch.setattr(dev,'listeners',lambda port:{123:'Python'} if port==8000 else {456:'node'})
    monkeypatch.setattr(dev,'project_listener',lambda pid,command:pid==123)
    monkeypatch.setattr(dev.os,'kill',lambda *args:pytest.fail('All ownership must be checked before signalling'))
    with pytest.raises(RuntimeError,match='Refusing to stop PID 456'):
        dev.prepare_ports((8000,5173),True)


def test_restart_signals_project_listeners_and_waits_until_ports_are_free(monkeypatch):
    owners={8000:{123:'Python'},5173:{456:'node'}}
    monkeypatch.setattr(dev,'listeners',lambda port:owners[port])
    monkeypatch.setattr(dev,'project_listener',lambda pid,command:True)
    signalled=[]
    def stop(pid,sig):
        signalled.append(pid)
        for processes in owners.values():processes.pop(pid,None)
    monkeypatch.setattr(dev.os,'kill',stop)
    dev.prepare_ports((8000,5173),True)
    assert signalled==[123,456]


def test_project_ownership_requires_both_cwd_and_runtime(monkeypatch):
    monkeypatch.setattr(dev.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout=f'p123\nn{ROOT}\n'))
    assert dev.project_listener(123,'Python')
    assert not dev.project_listener(123,'unrelated-service')
    monkeypatch.setattr(dev.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout='p123\nn/tmp/unrelated\n'))
    assert not dev.project_listener(123,'Python')


def test_readiness_rejects_stale_source_and_missing_routes(monkeypatch):
    good={'application':'urbanpulse-ai','status':'ok','source_fingerprint':dev.check_api.source_fingerprint(),'geographic_routes':{'catalog':True,'context':True}}
    responses=iter([(200,{**good,'source_fingerprint':'old'}),(200,{**good,'geographic_routes':{'catalog':False,'context':True}}),(200,good)])
    monkeypatch.setattr(dev.check_api,'http_fetch',lambda *args:lambda path:next(responses))
    monkeypatch.setattr(dev.time,'sleep',lambda _:None)
    dev.wait_health('http://TEST.invalid',SimpleNamespace(poll=lambda:None))
    with pytest.raises(StopIteration):next(responses)


def test_startup_pins_proxy_and_cleans_up_after_contract_failure(tmp_path,monkeypatch):
    for relative in ('.venv/bin/python','frontend/node_modules/.bin/vite'):
        path=tmp_path/relative;path.parent.mkdir(parents=True,exist_ok=True);path.touch()
    monkeypatch.setattr(dev,'ROOT',tmp_path)
    monkeypatch.setattr(dev.shutil,'which',lambda name:'/TEST/'+name)
    monkeypatch.setattr(dev,'listeners',lambda port:{})
    monkeypatch.setattr(dev,'wait_health',lambda *args:None)
    monkeypatch.setattr(dev.subprocess,'run',lambda command,**kwargs:SimpleNamespace(returncode=1 if any('check_api.py' in part for part in command) else 0))
    launches=[];stopped=[]
    def launch(command,**kwargs):
        child=SimpleNamespace(pid=100+len(launches));launches.append((command,kwargs,child));return child
    monkeypatch.setattr(dev.subprocess,'Popen',launch)
    monkeypatch.setattr(dev,'stop_children',lambda children:stopped.extend(children))
    assert dev.main(['--api-port','8010','--frontend-port','5180'])==1
    assert len(launches)==2 and stopped==[entry[2] for entry in launches]
    assert all(entry[1]['env']['API_PROXY_TARGET']=='http://127.0.0.1:8010' for entry in launches)
    assert '--reload' in launches[0][0] and '8010' in launches[0][0]
    assert '--strictPort' in launches[1][0] and '5180' in launches[1][0]
