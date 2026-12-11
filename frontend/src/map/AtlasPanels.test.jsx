import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ExplorerPanel,LabPanel,ObservationPanel,PredictionPanel,AtlasLegend} from './AtlasPanels.jsx';
import {LAB_DEFAULTS} from './atlasConfig.js';
import {buildingExtrusionSpec,outsideMask} from './mapStyle.js';

const lst={id:'lst',label:'Land surface temperature',colors:['#08306b','#a50026'],range:[290,330],unit:'K',status:'connected',dataset:{periods:{2025:{status:'derived',acquired_at:'2025-09-04T10:57:00Z',satellite:'LANDSAT_8',unit:'K',range:[300,325],tiles:['/api/geo/tiles/lst/2025/{z}/{x}/{y}.png'],method:'QA-masked ST_B10',product_id:'LC08_X',resolution:[30,30],resolution_unit:'m',crs:'EPSG:32630',quality:{valid_percent:100,missing_pixels:0},attribution:'USGS'}}}};
const s2={id:'s2_ndvi',label:'Sentinel-2 NDVI',colors:['#a50026','#1a9850'],dataset:{periods:{}}};
const report={target:'LST anomaly (°C) relative to the municipal scene mean',model_version:'lst-anomaly-v1',trained_at:'2026-12-10T10:00:00Z',features:['ndvi','ndbi'],selected_model:'xgboost',prediction_interval_90_c:2.6,
 train:{product_id:'A',acquired_at:'2024-08-16',pixels:100},test:{product_id:'B',acquired_at:'2025-09-04',pixels:100},
 validation:{spatial_cv:'GroupKFold k=5',temporal_holdout:'2024→2025',model_selection:'lowest spatial-CV RMSE'},
 results:{linear_regression:{spatial_cv:{rmse:2.5,r2:.4},temporal_holdout:{mae:2,rmse:2.7,r2:.4}},xgboost:{spatial_cv:{rmse:1.6,r2:.77},temporal_holdout:{mae:1.7,rmse:2.1,r2:.78}}},
 shap:{model:'xgboost',mean_abs_shap_c:{ndvi:.8,ndbi:1.1},direction_correlation:{ndvi:-.2,ndbi:.85},sample_size:2000},limitations:['Not a forecast.']};

describe('Atlas mode panels',()=>{
 it('laboratory always carries the synthetic notice and seed',()=>{
  const html=renderToStaticMarkup(<LabPanel lab={LAB_DEFAULTS} setLab={()=>{}} themeId="lst" setThemeId={()=>{}} year={2025} setYear={()=>{}} clusters={false} setClusters={()=>{}}/>);
  expect(html).toContain('SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS');expect(html).toContain('seed 42');expect(html).toContain('Reset simulation');
 });
 it('observations show acquisition provenance and mark missing products unavailable',()=>{
  const html=renderToStaticMarkup(<ObservationPanel themes={[lst,s2]} themeId="lst" setThemeId={()=>{}} year={2025} setYear={()=>{}} dataset={lst.dataset.periods[2025]} display={{opacity:.8,smooth:false}} setDisplay={()=>{}} hotspot={{enabled:false,method:'gistar',radius:150,z:1.96}} setHotspot={()=>{}}/>);
  expect(html).toContain('LC08_X');expect(html).toContain('2025-09-04');expect(html).toContain('no thermal band');expect(html).toContain('Unavailable');expect(html).toContain('Getis-Ord Gi*');
  expect(html).not.toContain('SYNTHETIC');
 });
 it('prediction shows nothing but a training prompt until a validated model exists',()=>{
  const html=renderToStaticMarkup(<PredictionPanel model={{trained:false,report:null}} themes={[]} display={{opacity:.8}} setDisplay={()=>{}} layerId="predictions"/>);
  expect(html).toContain('No validated model yet');expect(html).toContain('Train &amp; validate models');expect(html).not.toContain('Model comparison');
 });
 it('prediction reports metrics for every model and marks the selection',()=>{
  const html=renderToStaticMarkup(<PredictionPanel model={{trained:true,report}} themes={[{id:'predictions',status:'connected'}]} display={{opacity:.8}} setDisplay={()=>{}} layerId="predictions"/>);
  for(const text of ['Linear regression','XGBoost','selected','2.10','0.78','SHAP','temporal holdout — not a forecast'])expect(html).toContain(text);
 });
 it('explorer lists geographic layers with mapped counts and no environmental products',()=>{
  const html=renderToStaticMarkup(<ExplorerPanel catalog={{geography:{accepted_features:10,store:{category_counts:{building:7,park:3}}}}} visibility={{}} setVisibility={()=>{}} onSearch={()=>{}} results={[]} dimOutside setDimOutside={()=>{}}/>);
  expect(html).toContain('Buildings');expect(html).toContain('Land use &amp; green space');expect(html).not.toContain('Surface temperature');
 });
 it('labels illustrative building extrusion in the legend',()=>{
  const html=renderToStaticMarkup(<AtlasLegend mode="explorer" view3d={{enabled:true,buildings:'illustrative'}}/>);
  expect(html).toContain('ILLUSTRATIVE');
 });
});

describe('Map style integrity',()=>{
 it('mapped mode only extrudes buildings with OSM height or level tags',()=>{
  const spec=buildingExtrusionSpec('mapped');
  expect(JSON.stringify(spec.filter)).toContain('height_m');expect(JSON.stringify(spec.filter)).toContain('levels');
  expect(JSON.stringify(spec.height)).not.toContain('7');
 });
 it('builds an outside mask with the municipality as a hole',()=>{
  const ring=[[0,0],[1,0],[1,1],[0,0]];
  const mask=outsideMask({features:[{geometry:{type:'Polygon',coordinates:[ring]}}]});
  expect(mask.features[0].geometry.coordinates).toHaveLength(2);
 });
});
