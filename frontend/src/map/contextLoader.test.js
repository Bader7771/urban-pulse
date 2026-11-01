import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {contextQuery,createContextLoader} from './contextLoader.js';
const bounds=[-5.589,33.86,-5.519,33.93];
const query=city=>contextQuery(city,bounds,13.2);
function setup(request=vi.fn().mockResolvedValue({type:'FeatureCollection',features:[]})) {
 const callbacks={onData:vi.fn(),onError:vi.fn(),onBusy:vi.fn()};
 return {...callbacks,request,...createContextLoader({request,...callbacks})};
}
describe('Geographic context request lifecycle',()=>{
 beforeEach(()=>vi.useFakeTimers());afterEach(()=>vi.useRealTimers());
 it('coalesces map load/resize/moveend events for the same viewport',async()=>{
  const loader=setup();
  for(let i=0;i<15;i++)loader.schedule(query('meknes'));
  await vi.advanceTimersByTimeAsync(240);
  for(let i=0;i<15;i++)loader.schedule(query('meknes'));
  await vi.advanceTimersByTimeAsync(1000);
  expect(loader.request).toHaveBeenCalledTimes(1);
  expect(loader.onData).toHaveBeenCalledTimes(1);
 });
 it('cancels an intervening viewport when returning to the already loaded one',async()=>{
  const loader=setup();loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  loader.schedule(query('fes'));loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(1000);
  expect(loader.request).toHaveBeenCalledTimes(1);
 });
 it('debounces changing viewports and keeps Meknes and Fes separate',async()=>{
  const loader=setup();loader.schedule(query('meknes'));
  await vi.advanceTimersByTimeAsync(100);loader.schedule(query('fes'));
  await vi.advanceTimersByTimeAsync(240);
  expect(loader.request).toHaveBeenCalledTimes(1);
  expect(loader.request.mock.calls[0][0]).toContain('city=fes');
 });
 it('aborts obsolete work and ignores stale responses even if transport resolves',async()=>{
  const pending=[];const request=vi.fn((path,options)=>new Promise(resolve=>pending.push({resolve,signal:options.signal})));
  const loader=setup(request);loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  loader.schedule(query('fes'));expect(pending[0].signal.aborted).toBe(true);
  await vi.advanceTimersByTimeAsync(240);pending[0].resolve({source:'TEST stale response'});await Promise.resolve();
  expect(loader.onData).not.toHaveBeenCalled();
  pending[1].resolve({source:'TEST current response'});await Promise.resolve();
  expect(loader.onData).toHaveBeenCalledWith({source:'TEST current response'});
  expect(loader.onBusy).toHaveBeenLastCalledWith(false);
 });
 it('keeps route errors visible without retrying each render, then permits retry',async()=>{
  const error=new Error('TEST HTTP 404: Not Found');const loader=setup(vi.fn().mockRejectedValue(error));
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(loader.onError).toHaveBeenCalledWith(error);expect(loader.onData).not.toHaveBeenCalled();
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(1000);
  expect(loader.request).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(30000);loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(loader.request).toHaveBeenCalledTimes(2);
 });
 it('does not run a scheduled request after unmount and permits an aborted retry',async()=>{
  const loader=setup();loader.schedule(query('meknes'));loader.cancel();await vi.advanceTimersByTimeAsync(1000);
  expect(loader.request).not.toHaveBeenCalled();
  const pending=setup(vi.fn(()=>new Promise(()=>{})));pending.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  pending.cancel();pending.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(pending.request).toHaveBeenCalledTimes(2);pending.cancel();
 });
 it('normalizes sub-pixel camera jitter, validates bounds and preserves API parameters',()=>{
  expect(contextQuery('meknes',[-5.589000000001,33.86,-5.519,33.93],13.2)).toBe(query('meknes'));
  const params=new URLSearchParams(query('meknes').split('?')[1]);
  expect(params.get('bbox')).toBe(bounds.join(','));expect(params.get('zoom')).toBe('13.2');expect(params.get('limit')).toBe('2500');
  expect(contextQuery(null,bounds,13.2)).toBeNull();expect(contextQuery('meknes',[0,0,0,1],13.2)).toBeNull();
  expect(contextQuery('meknes',[NaN,0,1,1],13.2)).toBeNull();
 });
 it('cancels obsolete requests when no valid study-area viewport remains',async()=>{
  const loader=setup(vi.fn(()=>new Promise(()=>{})));
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  const signal=loader.request.mock.calls[0][1].signal;
  loader.schedule(null);expect(signal.aborted).toBe(true);
  expect(loader.onBusy).toHaveBeenLastCalledWith(false);
 });
 it('remembers city-wide snapshot unavailability across different viewports and allows explicit retry',async()=>{
  const error=Object.assign(new Error('No local OSM snapshot'),{status:503,data:{metadata:{reason:'snapshot_missing',city:'meknes'}}});
  const request=vi.fn().mockRejectedValue(error);const loader=setup(request);
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  for(let i=0;i<20;i++)loader.schedule(contextQuery('meknes',[-5.60+i*.001,33.86,-5.50+i*.001,33.93],13.5));
  await vi.advanceTimersByTimeAsync(1000);expect(request).toHaveBeenCalledTimes(1);
  expect(loader.onError).toHaveBeenLastCalledWith(error);
  request.mockResolvedValue({type:'FeatureCollection',features:[]});
  loader.schedule(query('fes'));await vi.advanceTimersByTimeAsync(240);expect(request).toHaveBeenCalledTimes(2);
  loader.reset();loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(request).toHaveBeenCalledTimes(3);expect(loader.onData).toHaveBeenCalledTimes(2);
 });
 it('restores cached viewport data after another viewport has loaded',async()=>{
  const request=vi.fn().mockImplementation(async path=>({viewport:path}));const loader=setup(request);
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  loader.schedule(query('fes'));await vi.advanceTimersByTimeAsync(240);
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(request).toHaveBeenCalledTimes(2);
  expect(loader.onData).toHaveBeenLastCalledWith({viewport:query('meknes')});
 });
 it('permits a missing city to be checked again after its cooldown',async()=>{
  const error=Object.assign(new Error('No snapshot'),{status:503,data:{metadata:{reason:'snapshot_missing',city:'meknes'}}});
  const loader=setup(vi.fn().mockRejectedValue(error));
  loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  await vi.advanceTimersByTimeAsync(60000);loader.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);
  expect(loader.request).toHaveBeenCalledTimes(2);
 });
 it('preserves known city unavailability when the map is remounted',async()=>{
  const store={responses:new Map(),unavailable:new Map()};
  const error=Object.assign(new Error('No snapshot'),{status:503,data:{metadata:{reason:'snapshot_missing',city:'meknes'}}});
  const request=vi.fn().mockRejectedValue(error),onError=vi.fn();
  const config={store,request,onError,onData:vi.fn(),onBusy:vi.fn()};
  const first=createContextLoader(config);first.schedule(query('meknes'));await vi.advanceTimersByTimeAsync(240);first.cancel();
  const next=createContextLoader(config);next.schedule(contextQuery('meknes',[-5.6,33.8,-5.5,33.95],14));
  await vi.advanceTimersByTimeAsync(240);expect(request).toHaveBeenCalledTimes(1);expect(onError).toHaveBeenLastCalledWith(error);
 });
});
