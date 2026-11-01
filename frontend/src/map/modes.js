// A mode owns its controls, data contract and remembered layer settings.
export const MODES={
 context:{title:'Geographic explorer',purpose:'Explore mapped buildings, streets, parks and water. Click a feature to inspect its original OSM attributes.',layers:[],empty:'Connect a validated OpenStreetMap snapshot for local feature inspection.'},
 demo:{title:'Synthetic laboratory',purpose:'Run a reproducible spatial experiment. Adjust the environment and inspect simulated cells or threshold clusters.',layers:['lst','ndvi','ndbi','risk','population'],empty:'Choose a registered laboratory city.'},
 observed:{title:'Real observations',purpose:'Inspect acquired measurements and sourced derived products, their coverage, dates and quality.',empty:'Import Landsat Collection 2 Level-2, Sentinel-2 optical indices or a sourced population product. Sentinel-2 does not supply Landsat thermal temperature.'},
 predicted:{title:'Predictive analysis',purpose:'Inspect validated model outputs, prediction periods, inputs and evaluation.',empty:'A trained model, version, valid input features, prediction period and validation metrics are required. The dashboard’s synthetic model experiment is separate.'}
};
export const LAB_DEFAULTS={temperature:0,vegetation_deficit:.35,built_up:.55,variability:.5,hotspots:4,seed:42};
export const LAB_CONTROLS=[['temperature','Temperature offset',-5,10,.5,'°C'],['vegetation_deficit','Vegetation deficit',0,1,.05,''],['built_up','Built-up concentration',0,1,.05,''],['variability','Spatial variability',0,1,.05,''],['hotspots','Heat sources',1,8,1,'']];
