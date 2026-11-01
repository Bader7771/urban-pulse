import {describe,it,expect} from 'vitest';
import {distance,area,measurementGeoJSON} from './measurements.js';
import {labBounds,validatedPrediction,datasetForMode} from './catalog.js';
import {MODES} from './modes.js';
describe('GIS tools and mode contracts',()=>{
 it('measures physical distance and area at the equator',()=>{expect(distance([[0,0],[1,0]])).toBeCloseTo(111195.08,0);expect(area([[0,0],[1,0],[1,1],[0,1]])/1e6).toBeCloseTo(12363.72,1);expect(area([])).toBe(0)});
 it('closes area geometry without mutating clicked vertices',()=>{const points=[[0,0],[1,0],[1,1]];const g=measurementGeoJSON(points,'area');expect(g.features.at(-1).geometry.coordinates[0]).toHaveLength(4);expect(points).toHaveLength(3)});
 it('uses the same 8 km Mercator domain for both cities',()=>{for(const city of ['meknes','fes']){const [w,s,e,n]=labBounds(city);expect((e-w)*Math.PI/180*6378137).toBeCloseTo(8000,6);expect(n).toBeGreaterThan(s)}});
 it('requires validation rather than accepting an arbitrary prediction label',()=>{expect(validatedPrediction({status:'predicted',model_id:'TEST'})).toBeFalsy();expect(datasetForMode({dataset:{periods:{2025:{origin:'TEST',attribution:'TEST',acquired_at:'2025-07-01',status:'predicted',model_id:'TEST'}}}},2025,'predicted')).toBeNull();expect(MODES.context.layers).toEqual([]);expect(MODES.demo.layers).toContain('lst')});
});
