import {afterEach,describe,expect,it,vi} from 'vitest';
import {api,ApiError} from './api.js';

const catalog={study_area:{study_area_id:'meknes'},geography:{status:'unavailable'},layers:[{id:'lst',label:'Surface temperature',colors:['blue','red'],range:[20,40],status:'unavailable',dataset:null}]};
function respond(data,status=200,headers={'content-type':'application/json'}){
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(typeof data==='string'?data:JSON.stringify(data),{status,headers})));
}
afterEach(()=>vi.unstubAllGlobals());
describe('Geographic API transport and contracts',()=>{
 it('preserves the actual catalog, including unavailability and provenance',async()=>{
  const actual={...catalog,geography:{status:'available',source:'TEST ONLY',osm_base_timestamp:'2026-01-01T00:00:00Z'}};
  respond(actual);expect(await api('geo/catalog?city=meknes')).toEqual(actual);
  expect(fetch.mock.calls[0][0]).toBe('/api/geo/catalog?city=meknes');
 });
 it('retains the failing URL, status, headers, body and timing for a route 404',async()=>{
  respond({detail:'Not Found'},404,{'server':'TEST uvicorn','content-type':'application/json'});
  const error=await api('geo/catalog?city=meknes').catch(e=>e);
  expect(error).toBeInstanceOf(ApiError);expect(error.message).toContain('HTTP 404');
  expect(error.message).toContain('Restart');expect(error.url).toContain('/api/geo/catalog?city=meknes');
  expect(error.status).toBe(404);expect(error.data).toEqual({detail:'Not Found'});
  expect(error.headers.server).toBe('TEST uvicorn');expect(error.elapsedMs).toBeGreaterThanOrEqual(0);
 });
 it('does not convert missing OSM data into successful empty geometry',async()=>{
  const body={type:'FeatureCollection',features:[],detail:'No snapshot connected',metadata:{city:'fes',status:'unavailable',reason:'snapshot_missing'}};
  respond(body,503);await expect(api('geo/context?city=fes')).rejects.toMatchObject({status:503,data:body});
 });
 it('rejects HTML and malformed success schemas',async()=>{
  respond('<html>TEST frontend fallback</html>');await expect(api('geo/catalog?city=meknes')).rejects.toThrow('Expected a JSON response');
  respond({layers:[]});await expect(api('geo/catalog?city=meknes')).rejects.toThrow('Invalid geographic response structure');
  respond({type:'FeatureCollection',features:[]});await expect(api('geo/context?city=meknes')).rejects.toThrow('Invalid geographic response structure');
 });
 it('keeps cancellation distinct from a transport failure',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new DOMException('Cancelled','AbortError')));
  await expect(api('geo/catalog?city=meknes')).rejects.toMatchObject({name:'AbortError'});
  vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
  await expect(api('geo/catalog?city=meknes')).rejects.toMatchObject({name:'ApiError',status:null});
 });
 it('preserves a server error with a non-JSON body',async()=>{
  respond('TEST upstream unavailable',502,{'content-type':'text/plain'});
  await expect(api('geo/context?city=meknes')).rejects.toMatchObject({status:502,data:'TEST upstream unavailable'});
 });
 it('rejects a response belonging to the other city',async()=>{
  respond(catalog);await expect(api('geo/catalog?city=fes')).rejects.toThrow('Invalid geographic response structure');
  respond({type:'FeatureCollection',features:[],metadata:{city:'meknes',status:'available'}});
  await expect(api('geo/context?city=fes')).rejects.toThrow('Invalid geographic response structure');
 });
});
