import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {MapLegend,MapNotice,MapInspector} from './MapPanels.jsx';
import {datasetForMode,availableYears,periodLabel,rasterSource,FALLBACK_THEMES} from './catalog.js';

const theme=FALLBACK_THEMES[0];
const observed={origin:'TEST source',attribution:'TEST',acquired_at:'2023-07-01',status:'derived',unit:'K',range:[293.15,313.15],data_range:[298.15,308.15],colors:theme.colors,type:'raster',tiles:['/TEST/{z}/{x}/{y}.png']};
describe('Scientific atlas presentation contracts',()=>{
 it('separates predictions from observations, including the available timeline',()=>{
  const predicted={...observed,status:'predicted',model_id:'TEST-model',model_version:'1',input_features:['ndvi'],validation:{status:'validated',method:'TEST spatial holdout'},evaluation_metrics:{mae:2},prediction_period:'2025 summer'};
  const layer={...theme,dataset:{periods:{2023:observed,2025:{...predicted,acquired_at:'2025-07-01'}}}};
  expect(datasetForMode(layer,2023,'observed')).toBe(observed);
  expect(datasetForMode(layer,2025,'observed')).toBeNull();
  expect(datasetForMode(layer,2023,'predicted')).toBeNull();
  expect(availableYears(layer,'observed',{})).toEqual([2023]);
  expect(availableYears(layer,'predicted',{})).toEqual([2025]);
  expect(periodLabel(predicted)).toBe('2025 summer');
  expect(periodLabel({...predicted,prediction_period:null})).toBe('Prediction period not declared');
 });
 it('uses Celsius for LST labels while preserving the Kelvin source contract',()=>{
  const html=renderToStaticMarkup(<MapLegend theme={theme} dataset={observed}/>);
  for(const tick of ['20.0','25.0','30.0','35.0','40.0'])expect(html).toContain(tick);
  expect(html).toContain('°C');expect(html).toContain('2023-07-01');expect(html).toContain('TEST source');
  expect(html).toContain('Valid data');expect(observed.range).toEqual([293.15,313.15]);
 });
 it('labels synthetic legends and does not manufacture an acquisition',()=>{
  const html=renderToStaticMarkup(<MapLegend theme={theme} dataset={{...observed,status:'synthetic',acquired_at:null,year:2025}} synthetic/>);
  expect(html).toContain('SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS');
  expect(html).toContain('Laboratory year 2025');expect(html).not.toContain('2023-07-01');
 });
 it('keeps the failed context URL and the additional provider error available in details',()=>{
  const html=renderToStaticMarkup(<MapNotice error={{message:'GET /api/geo/context?city=meknes — HTTP 503',data:{metadata:{reason:'snapshot_missing'}}}} additional={[{message:'HTTP 404 https://TEST.invalid/resource'}]} onRetry={()=>{}} onDismiss={()=>{}}/>);
  expect(html).toContain('Local geographic features unavailable');expect(html).toContain('Retry');
  expect(html).toContain('/api/geo/context?city=meknes');expect(html).toContain('https://TEST.invalid/resource');
 });
 it('does not invent building attributes or a raster reading',()=>{
  const selected={kind:'building',id:'way/TEST',coordinates:[-5.55,33.9],tags:{building:'school'},metrics:{},theme};
  const html=renderToStaticMarkup(<MapInspector selected={selected} mode="context" context={{metadata:{}}} themes={[theme]} year={2023} onClose={()=>{}}/>);
  expect(html).toContain('school');expect(html).toContain('Unavailable');expect(html).not.toContain('pixel-reading');
 });
 it('limits a local raster source to its genuine footprint',()=>{
  expect(rasterSource({...observed,bounds:[-5.6,33.8,-5.5,33.9]}).bounds).toEqual([-5.6,33.8,-5.5,33.9]);
 });
});
