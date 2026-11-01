export const EMPTY = {type:'FeatureCollection',features:[]};
export const CITY_CAMERAS = {
  meknes:{center:[-5.562,33.895],zoom:14.2,bearing:-22,pitch:48},
  fes:{center:[-4.986,34.061],zoom:13.7,bearing:-18,pitch:48},
};
export const FALLBACK_THEMES = [
  ['lst','Surface temperature','°C',[20,40],['#24478f','#287cb8','#35b6c4','#71c5a4','#c3d68c','#eed079','#e99a58','#dc6446','#b83542']],
  ['ndvi','Vegetation / NDVI','NDVI',[0,1],['#e5eac3','#87c47f','#279966','#08634c']],
  ['ndbi','Built-up index','NDBI',[0,1],['#e6def3','#a995cc','#7152a3','#402866']],
  ['risk','Environmental vulnerability','/100',[0,100],['#57b59a','#e6ce70','#e5944a','#ce5159']],
  ['population','Population','Dataset units',[0,10000],['#dae9ef','#88c1d3','#337da9','#19395c']],
  ['clusters','Urban clusters','class',[0,1],['#8ca8b6','#a6bba2','#b4a4bd']],
  ['predictions','Predictions','Dataset units',[0,1],['#c2cde0','#7a87b2','#554c7e']],
  ['anomaly','Detected anomalies','Decision score',[-.2,.2],['#de7770','#f3cb91']],
].map(([id,label,unit,range,colors])=>({id,label,unit,range,colors,status:'unavailable'}));
export const BASEMAPS = {
  dark:'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
  light:'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
};
export function imageBounds(city){
  const [x,y]=city==='meknes'?[-5.554,33.895]:[-5.003,34.035];
  return [[x-.052,y+.04],[x+.052,y+.04],[x+.052,y-.04],[x-.052,y-.04]];
}
export function themeDataset(theme,year){
  if(!theme?.dataset)return null;
  // Each period is explicitly catalogued; never reuse one acquisition under a new year.
  const d=theme.dataset.periods?.[String(year)];
  return d?.origin&&d?.attribution&&d.data_kind!=='synthetic-test-fixture'&&!['unavailable','error','synthetic'].includes(d.status)&&(d.temporal_type==='annual-estimate'?d.reference_year===Number(year)&&['predicted','derived'].includes(d.status):validAcquisition(d.acquired_at,year))?d:null;
}
export function availableYears(theme,mode,catalog){
  return mode==='demo'?(catalog?.demo_years||[]):Object.keys(theme?.dataset?.periods||{}).map(Number).filter(y=>Number.isFinite(y)&&datasetForMode(theme,y,mode)).sort((a,b)=>a-b);
}
export function datasetForMode(theme,year,mode){
 const dataset=themeDataset(theme,year);if(!dataset)return null;
 if(mode==='predicted')return validatedPrediction(dataset)?dataset:null;
 if(mode==='observed')return ['observed','derived'].includes(dataset.status)?dataset:null;
 return dataset;
}
export function ndviInterpretation(value){
 if(!Number.isFinite(value))return 'No valid pixel';
 if(value<0)return 'Negative NDVI; may include water or non-vegetated surfaces';
 if(value<.2)return 'Low vegetation signal';
 if(value<.5)return 'Moderate vegetation signal';
 return 'High vegetation signal; thresholds are descriptive, not a land-cover classification';
}
export function validAcquisition(date,year){
  if(typeof date!=='string'||!/^\d{4}-\d{2}-\d{2}(T.*)?$/.test(date)||!Number.isFinite(Date.parse(date)))return false;
  const calendar=new Date(date.slice(0,10)+'T00:00:00Z');
  return Number.isFinite(calendar.getTime())&&calendar.toISOString().slice(0,10)===date.slice(0,10)&&(year==null||Number(date.slice(0,4))===Number(year));
}
export function rasterSource(dataset){
  if(!dataset?.attribution || !dataset?.origin || !(dataset?.temporal_type==='annual-estimate'?Number.isInteger(dataset.reference_year):validAcquisition(dataset?.acquired_at)))return null;
  if(dataset.type==='raster'&&dataset.tiles?.length)return {type:'raster',tiles:dataset.tiles,tileSize:dataset.tile_size||256,attribution:dataset.attribution,...(Array.isArray(dataset.bounds)&&dataset.bounds.length===4&&dataset.bounds.every(Number.isFinite)?{bounds:dataset.bounds}:{})};
  if(dataset.type==='image'&&dataset.url&&dataset.coordinates?.length===4)return {type:'image',url:dataset.url,coordinates:dataset.coordinates};
  return null;
}
export function displayMetric(value,unit=''){
  return typeof value==='number'&&Number.isFinite(value)?value.toFixed(2)+(unit?' '+unit:''):'Unavailable';
}
export function validCoordinateQuery(query){
  const parts=query.trim().split(/[,\s]+/);
  if(parts.some(p=>!p))return null;
  const p=parts.map(Number);
  return p.length===2&&p.every(Number.isFinite)&&Math.abs(p[0])<=180&&Math.abs(p[1])<=90?p:null;
}

// Only explicitly visible, dated raster products participate in observed rendering.
export function observedRasterDatasets(themes,year,visibility){
  return (themes||[]).flatMap(theme=>{
    const dataset=datasetForMode(theme,year,'observed');
    return visibility[theme.id]&&rasterSource(dataset)?[{theme,dataset}]:[];
  });
}
export function layerStatus(dataset){
 if(!dataset||dataset.status==='unavailable'||dataset.status==='error'||dataset.data_kind==='synthetic-test-fixture')return 'unavailable';
 if(['observed','derived','predicted','synthetic'].includes(dataset.status))return dataset.status;
 if(dataset.data_kind==='processed-satellite-observation')return 'derived';
 return 'unavailable';
}
export function displayValue(value,unit=''){
 if(typeof value==='number')return Number.isFinite(value)?value.toFixed(2)+(unit?' '+unit:''):'Unavailable';
 return typeof value==='string'&&value.trim()?value:'Unavailable';
}
export function comparisonCompatible(a,b){
 if(!a||!b||a.type!==b.type||!a.unit||!a.crs||!a.method||(['raster','image'].includes(a.type)&&(!Array.isArray(a.resolution)||!Array.isArray(b.resolution))))return false;
 return ['unit','crs','processing_version','method'].every(k=>(a[k]||null)===(b[k]||null))&&['resolution','colors','legend'].every(k=>JSON.stringify(a[k]||null)===JSON.stringify(b[k]||null))&&layerStatus(a)===layerStatus(b)&&(a.prediction_period||a.acquired_at||a.reference_year)!==(b.prediction_period||b.acquired_at||b.reference_year)&&(JSON.stringify(a.range)===JSON.stringify(b.range)||canRescale(a)&&canRescale(b));
}
export function samplingGroup(themes,active,year){
 const target=themeDataset(active,year);if(!target)return [];
 return themes.filter(t=>{
  const d=themeDataset(t,year);if(!d?.sampleable&&!d?.sample_path)return false;
  if(t.id===active.id)return true;
  return !!target.product_id&&!!target.crs&&!!target.processing_version&&Array.isArray(target.resolution)&&!!target.study_boundary?.sha256&&layerStatus(d)===layerStatus(target)&&d.product_id===target.product_id&&d.acquired_at===target.acquired_at&&d.crs===target.crs&&JSON.stringify(d.resolution)===JSON.stringify(target.resolution)&&d.processing_version===target.processing_version&&d.study_boundary?.sha256===target.study_boundary.sha256;
 });
}
export function cameraFor(place,city){
 const fallback=CITY_CAMERAS[city]||{center:[0,20],zoom:3,pitch:0,bearing:0};
 return {...fallback,center:place?.center||fallback.center,zoom:place?.zoom||fallback.zoom};
}

export function canRescale(dataset){return dataset?.type==='raster'&&dataset.tiles?.length>0&&dataset.tiles.every(t=>t.startsWith('/api/geo/tiles/'))}
export function sharedDisplayRange(a,b){return a?.range?.length===2&&b?.range?.length===2?[Math.min(a.range[0],b.range[0]),Math.max(a.range[1],b.range[1])]:null}
export function sourceForDisplay(dataset,range){
 const source=rasterSource(dataset);if(!source||!range||!canRescale(dataset))return source;
 return {...source,tiles:source.tiles.map(t=>t+(t.includes('?')?'&':'?')+new URLSearchParams({display_min:range[0],display_max:range[1]}))};
}

// Scientific files/sample API retain their declared units. Conversion is display-only.
export function indicatorDisplay(id,value,unit){
 if(id==='lst'&&unit==='K')return {value:typeof value==='number'&&Number.isFinite(value)?value-273.15:value,unit:'°C'};
 return {value,unit};
}

export function periodLabel(dataset,fallback='Unavailable'){
 if(dataset?.status==='predicted')return dataset.prediction_period||(dataset.temporal_type==='annual-estimate'?String(dataset.reference_year)+' annual estimate':'Prediction period not declared');
 return dataset?.temporal_type==='annual-estimate'?String(dataset.reference_year)+' annual estimate':dataset?.acquired_at?.slice(0,10)||fallback;
}

export function labBounds(city){
 const [lon,lat]=city==='meknes'?[-5.554,33.895]:[-5.003,34.035],r=6378137;
 const x=r*lon*Math.PI/180,y=r*Math.log(Math.tan(Math.PI/4+lat*Math.PI/360));
 const latitude=v=>(2*Math.atan(Math.exp(v/r))-Math.PI/2)*180/Math.PI;
 return [(x-4000)/r*180/Math.PI,latitude(y-4000),(x+4000)/r*180/Math.PI,latitude(y+4000)];
}
export function validatedPrediction(d){
 return d?.status==='predicted'&&!!d.model_id&&!!d.model_version&&!!d.prediction_period&&Array.isArray(d.input_features)&&d.input_features.length>0&&d.validation?.status==='validated'&&!!d.validation?.method&&d.evaluation_metrics&&Object.values(d.evaluation_metrics).some(v=>typeof v==='number'&&Number.isFinite(v));
}
