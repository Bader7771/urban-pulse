import {describe,it,expect} from 'vitest';
import {availableYears,themeDataset,rasterSource,validCoordinateQuery,displayMetric,observedRasterDatasets} from './catalog.js';
describe('Acquisition integrity',()=>{
 const d={type:'raster',tiles:['/tiles/{z}/{x}/{y}.png'],origin:'Test fixture',attribution:'Test',acquired_at:'2023-07-01',status:'derived'};
 const theme={dataset:{periods:{2023:d,2025:{...d,acquired_at:'2025-06-01'}}}};
 it('never relabels a raster under an unsupported year',()=>{expect(themeDataset(theme,2024)).toBeNull();expect(availableYears(theme,'observed',{})).toEqual([2023,2025])});
 it('requires provenance to render observations',()=>{expect(rasterSource({...d,acquired_at:null})).toBeNull();expect(rasterSource({...d,acquired_at:'REPLACE_WITH_DATE'})).toBeNull();expect(rasterSource(d).attribution).toBe('Test')});
 it('preserves unavailable values and zero',()=>{expect(displayMetric(null)).toBe('Unavailable');expect(displayMetric(NaN)).toBe('Unavailable');expect(displayMetric(0)).toBe('0.00')});
 it('validates geographic search bounds',()=>{expect(validCoordinateQuery('-5.55, 33.9')).toEqual([-5.55,33.9]);expect(validCoordinateQuery('181, 33')).toBeNull();expect(validCoordinateQuery('Meknes')).toBeNull();expect(validCoordinateQuery('33,')).toBeNull()});
});

describe('Independent observed rasters',()=>{
 const period=(id,date)=>({id,dataset:{periods:{[date.slice(0,4)]:{type:'raster',tiles:['/api/tiles/'+id],origin:'Unit test metadata',attribution:'Test only',acquired_at:date,status:'derived'}}}});
 const themes=[period('lst','2023-07-01'),period('ndvi','2023-07-01'),period('ndbi','2025-07-01')];
 it('toggles one product without hiding another',()=>{
  expect(observedRasterDatasets(themes,2023,{lst:true,ndvi:true}).map(x=>x.theme.id)).toEqual(['lst','ndvi']);
  expect(observedRasterDatasets(themes,2023,{lst:false,ndvi:true}).map(x=>x.theme.id)).toEqual(['ndvi']);
 });
 it('uses the requested acquisition on either comparison side',()=>{
  expect(observedRasterDatasets(themes,2025,{lst:true,ndvi:true,ndbi:true}).map(x=>x.theme.id)).toEqual(['ndbi']);
 });
 it('never exposes a test fixture as an observation',()=>{
  const fixture=period('lst','2023-07-01');fixture.dataset.periods['2023'].data_kind='synthetic-test-fixture';
  expect(themeDataset(fixture,2023)).toBeNull();
  expect(observedRasterDatasets([fixture],2023,{lst:true})).toEqual([]);
 });
});

// Product compatibility checks protect inspection/comparison from cross-source joins.
import {comparisonCompatible,samplingGroup,displayValue} from './catalog.js';
describe('Scientific inspection and comparison',()=>{
 const d={type:'raster',sample_path:'test-only',origin:'test metadata',attribution:'test',acquired_at:'2023-07-01',status:'derived',product_id:'test-product',crs:'EPSG:32630',resolution:[30,30],processing_version:'v1',method:'test',unit:'°C',range:[0,50],colors:['#000000','#ffffff'],study_boundary:{sha256:'boundary-test'}};
 const t=(id,dataset)=>({id,dataset:{periods:{2023:dataset}}});
 it('does not combine unrelated products or periods',()=>{
  const active=t('lst',d);const layers=[active,t('ndvi',{...d,unit:'dimensionless'}),t('ndbi',{...d,product_id:'other'}),t('population',{...d,acquired_at:'2023-08-01'})];
  expect(samplingGroup(layers,active,2023).map(x=>x.id)).toEqual(['lst','ndvi']);
 });
 it('requires matching units, grids, methods and display scales for comparison',()=>{
  const b={...d,acquired_at:'2025-07-01'};
  expect(comparisonCompatible(d,b)).toBe(true);
  expect(comparisonCompatible(d,{...b,unit:'K'})).toBe(false);
  expect(comparisonCompatible(d,{...b,range:[20,60]})).toBe(false);
  expect(comparisonCompatible(d,{...b,resolution:[100,100]})).toBe(false);
 });
 it('keeps zero measurements and categorical assignments',()=>{expect(displayValue(0)).toBe('0.00');expect(displayValue('Cluster A')).toBe('Cluster A');expect(displayValue(null)).toBe('Unavailable')});
});
import {sharedDisplayRange,sourceForDisplay,validAcquisition} from './catalog.js';
describe('Dataset-specific LST scales',()=>{
 const a={type:'raster',tiles:['/api/geo/tiles/lst/2023/{z}/{x}/{y}.png?city=meknes'],origin:'TEST METADATA',attribution:'test',acquired_at:'2023-07-01',status:'derived',method:'same processing',crs:'EPSG:32630',resolution:[30,30],unit:'°C',colors:['#000000','#ffffff'],range:[12,42]};
 it('uses a shared comparison display scale without changing source values',()=>{
  const b={...a,acquired_at:'2025-07-01',range:[15,49]};
  expect(comparisonCompatible(a,b)).toBe(true);
  const range=sharedDisplayRange(a,b);expect(range).toEqual([12,49]);
  expect(sourceForDisplay(a,range).tiles[0]).toContain('display_min=12&display_max=49');
  expect(a.range).toEqual([12,42]);
 });
 it('does not pretend an external precolored image can be rescaled',()=>{
  const b={...a,tiles:['https://test.invalid/{z}/{x}/{y}.png'],acquired_at:'2025-07-01',range:[15,49]};
  expect(comparisonCompatible(a,b)).toBe(false);
 });
 it('rejects invalid calendar dates and unavailable products',()=>{
  expect(validAcquisition('2023-02-31')).toBe(false);
  expect(themeDataset({dataset:{periods:{2023:{...a,status:'unavailable'}}}},2023)).toBeNull();
 });
});

import {indicatorDisplay,periodLabel} from './catalog.js';
describe('Scientific storage and reference periods',()=>{
 it('converts Kelvin only for LST display while preserving NoData and zero',()=>{
  expect(indicatorDisplay('lst',302.63,'K').value).toBeCloseTo(29.48);
  expect(indicatorDisplay('lst',null,'K')).toEqual({value:null,unit:'°C'});
  expect(indicatorDisplay('lst',0,'°C').value).toBe(0);
  expect(indicatorDisplay('ndvi',0,'dimensionless').value).toBe(0);
 });
 it('allows annual model estimates without inventing acquisition dates or density units',()=>{
  const d={type:'raster',tiles:['/test-only/{z}/{x}/{y}.png'],origin:'TEST model metadata',attribution:'TEST',status:'predicted',temporal_type:'annual-estimate',reference_year:2020,unit:'people/pixel'};
  expect(themeDataset({dataset:{periods:{2020:d}}},2020)).toBe(d);
  expect(themeDataset({dataset:{periods:{2021:d}}},2021)).toBeNull();
  expect(periodLabel(d)).toBe('2020 annual estimate');
  expect(rasterSource(d)).toBeTruthy();expect(d.acquired_at).toBeUndefined();
 });
});
