// Mode definitions and product grouping for the four atlas modes.
export const MODES=[
 {id:'explorer',title:'Geographic Explorer',short:'Explorer',purpose:'Mapped geography from the local OpenStreetMap snapshot: buildings, streets, green space, water, land use and points of interest.'},
 {id:'observed',title:'Real Observations',short:'Observations',purpose:'Acquired satellite and population products with their acquisition dates, quality and provenance. No simulated values.'},
 {id:'predicted',title:'Predictive Analysis',short:'Prediction',purpose:'Validated models of Landsat surface-temperature anomalies. Model estimates are labelled and kept separate from observations.'},
 {id:'lab',title:'Synthetic Laboratory',short:'Laboratory',purpose:'Controlled, deterministic spatial experiments. Values are simulated, never observed.'},
];
export const SYNTHETIC_NOTICE='SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS';

export const PRODUCT_GROUPS=[
 {id:'landsat',label:'Landsat 8/9 · Collection 2 Level-2',note:'30 m delivered grid; thermal band native 100 m',themes:['lst','ndvi','ndbi']},
 {id:'sentinel2',label:'Sentinel-2 L2A',note:'Optical only — no thermal band, no LST',themes:['s2_ndvi','s2_ndbi']},
 {id:'worldcover',label:'ESA WorldCover',note:'10 m land-cover classification',themes:['landcover']},
 {id:'worldpop',label:'WorldPop',note:'Modelled population estimate, 100 m',themes:['population']},
];
export const MODEL_THEMES=[
 {id:'predictions',label:'Predicted LST anomaly'},
 {id:'prediction_uncertainty',label:'Uncertainty (model disagreement)'},
 {id:'prediction_residual',label:'Validation residual (observed − predicted)'},
];
export const LAB_THEMES=[['lst','Surface temperature (synthetic)'],['ndvi','Vegetation index (synthetic)'],['ndbi','Built-up index (synthetic)'],['population','Population indicator (synthetic)'],['risk','Vulnerability index (synthetic)']];
export const LAB_DEFAULTS={temperature:0,vegetation_deficit:.35,built_up:.55,variability:.5,hotspots:4,seed:42};
export const LAB_CONTROLS=[['temperature','Temperature offset',-5,10,.5,'°C'],['vegetation_deficit','Vegetation deficit',0,1,.05,''],['built_up','Built-up intensity',0,1,.05,''],['variability','Spatial variability',0,1,.05,''],['hotspots','Heat sources',1,8,1,'']];
export const LAB_YEARS=[2015,2018,2020,2022,2025];

export const FEATURE_LABELS={ndvi:'NDVI',ndbi:'NDBI',elevation_m:'Elevation (m)',slope_deg:'Slope (°)',population_density:'Population density (people/km²)'};
export const MODEL_LABELS={linear_regression:'Linear regression',random_forest:'Random forest',xgboost:'XGBoost'};

export function fmt(value,digits=2,unit=''){
 if(typeof value!=='number'||!Number.isFinite(value))return '—';
 const text=Math.abs(value)>=1000?Math.round(value).toLocaleString():value.toFixed(digits);
 return unit?text+' '+unit:text;
}
export function kelvinToC(value){return typeof value==='number'&&Number.isFinite(value)?value-273.15:null}
export function displayValue(themeId,dataset,value){
 if(dataset?.unit==='K')return {value:kelvinToC(value),unit:'°C'};
 return {value,unit:dataset?.unit==='dimensionless'?'':dataset?.unit||''};
}
export function periodsOf(theme){
 return Object.entries(theme?.dataset?.periods||{}).filter(([,d])=>['derived','observed','predicted'].includes(d.status)).map(([y,d])=>({year:Number(y),dataset:d})).sort((a,b)=>a.year-b.year);
}
export function dateLabel(dataset){
 if(!dataset)return '—';
 if(dataset.temporal_type==='annual-estimate')return dataset.reference_year+' annual';
 return dataset.acquired_at?dataset.acquired_at.slice(0,10):'—';
}
