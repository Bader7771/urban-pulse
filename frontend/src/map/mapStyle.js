// Layer specifications for the atlas. All geographic layers come from the local OSM snapshot
// served as vector tiles (/api/geo/vt/{city}/{z}/{x}/{y}.pbf); environmental layers are raster tiles
// rendered from catalogued GeoTIFFs. Nothing here invents values: building extrusion heights are
// taken from OSM tags unless the user explicitly chooses the labelled illustrative mode.

export const BASEMAPS={
 light:{label:'Light',style:'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json'},
 dark:{label:'Dark',style:'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json'},
 satellite:{label:'Satellite'},
};

export const ILLUSTRATIVE_HEIGHT_M=7;
export const LEVEL_HEIGHT_M=3;

export const LANDCOVER_COLORS={
 park:'#7cbf74',green:'#a8d08d',water:'#7fb8e0',residential:'#e6e1d6',industrial:'#d8cfe4',commercial:'#efd6cc',
 retail:'#efd6cc',construction:'#e3d6b4',military:'#d8c4c4',railway:'#d9d4cf',education:'#f0e2b6',religious:'#e9dccb',
 brownfield:'#dccfb8',other_landuse:'#e4e4dc',
};

export const OSM_GROUPS=[
 {id:'landcover',label:'Land use & green space',categories:['park','green','residential','industrial','commercial','retail','construction','military','railway','education','religious','brownfield','other_landuse'],swatch:'#7cbf74'},
 {id:'water',label:'Water',categories:['water'],swatch:'#7fb8e0'},
 {id:'roads',label:'Roads & streets',categories:['major_road','minor_road','path'],swatch:'#f2a94e'},
 {id:'buildings',label:'Buildings',categories:['building'],swatch:'#c9b49b'},
 {id:'pois',label:'Points of interest',categories:['poi'],swatch:'#4f7da1'},
 {id:'boundary',label:'Administrative boundaries',categories:['boundary'],swatch:'#6f5f90'},
];

// Mode-specific emphasis: the explorer shows geography in full colour; data modes mute it.
export const OSM_EMPHASIS={
 explorer:{landcover:1,water:1,roads:1,buildings:1,pois:1,boundary:1},
 observed:{landcover:0,water:.35,roads:.45,buildings:.25,pois:0,boundary:.7},
 predicted:{landcover:0,water:.35,roads:.45,buildings:.25,pois:0,boundary:.7},
 lab:{landcover:0,water:.3,roads:.4,buildings:.2,pois:0,boundary:.6},
};

const category=['get','category'];
const hasMappedHeight=['any',['has','height_m'],['has','levels']];
export const mappedHeight=['coalesce',['get','height_m'],['*',['get','levels'],LEVEL_HEIGHT_M]];

export function buildingExtrusionSpec(mode){
 if(mode==='illustrative')return {
  filter:['==',['geometry-type'],'Polygon'],
  height:['case',hasMappedHeight,mappedHeight,ILLUSTRATIVE_HEIGHT_M],
  color:['case',['has','height_m'],'#c4743f',['has','levels'],'#d79b62','#b7c2c9'],
 };
 return {filter:['all',['==',['geometry-type'],'Polygon'],hasMappedHeight],height:mappedHeight,color:['case',['has','height_m'],'#c4743f','#d79b62']};
}

export function osmLayers(selectedId=''){
 const src='up-osm';
 return [
  {id:'up-osm-landcover',type:'fill',source:src,'source-layer':'landcover',filter:['!=',category,'water'],
   paint:{'fill-color':['match',category,...Object.entries(LANDCOVER_COLORS).flat(),'#e4e4dc'],'fill-opacity':.55,'fill-outline-color':'#ffffff00'},group:'landcover'},
  {id:'up-osm-water',type:'fill',source:src,'source-layer':'landcover',filter:['==',category,'water'],paint:{'fill-color':'#7fb8e0','fill-opacity':.75},group:'water'},
  {id:'up-osm-waterway',type:'line',source:src,'source-layer':'waterway',paint:{'line-color':'#6aa6d6','line-width':['interpolate',['linear'],['zoom'],11,.8,16,3],'line-opacity':.75},group:'water'},
  {id:'up-osm-road-casing',type:'line',source:src,'source-layer':'road',filter:['!=',category,'path'],layout:{'line-cap':'round','line-join':'round'},
   paint:{'line-color':'#b9b2a6','line-width':['interpolate',['exponential',1.6],['zoom'],11,['match',category,'major_road',1.6,.4],17,['match',category,'major_road',16,9]],'line-opacity':1},group:'roads'},
  {id:'up-osm-road',type:'line',source:src,'source-layer':'road',filter:['!=',category,'path'],layout:{'line-cap':'round','line-join':'round'},
   paint:{'line-color':['match',category,'major_road','#f6b860','#ffffff'],'line-width':['interpolate',['exponential',1.6],['zoom'],11,['match',category,'major_road',1,.2],17,['match',category,'major_road',13,7]],'line-opacity':1},group:'roads'},
  {id:'up-osm-path',type:'line',source:src,'source-layer':'road',filter:['==',category,'path'],minzoom:14,paint:{'line-color':'#a1907a','line-width':1,'line-dasharray':[2,1.5],'line-opacity':1},group:'roads'},
  {id:'up-osm-building',type:'fill',source:src,'source-layer':'building',paint:{'fill-color':'#d3c3b0','fill-outline-color':'#a8977f','fill-opacity':.85},group:'buildings'},
  {id:'up-osm-poi-area',type:'fill',source:src,'source-layer':'poi',filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':'#f0e2b6','fill-opacity':.5,'fill-outline-color':'#c9a95e'},group:'pois'},
  {id:'up-osm-poi',type:'circle',source:src,'source-layer':'poi',filter:['==',['geometry-type'],'Point'],minzoom:14,
   paint:{'circle-color':'#4f7da1','circle-radius':['interpolate',['linear'],['zoom'],14,2.5,18,5],'circle-stroke-color':'#ffffff','circle-stroke-width':1,'circle-opacity':1,'circle-stroke-opacity':1},group:'pois'},
  {id:'up-osm-boundary',type:'line',source:src,'source-layer':'boundary',paint:{'line-color':'#6f5f90','line-width':1,'line-dasharray':[3,2],'line-opacity':.9},group:'boundary'},
  {id:'up-osm-selected',type:'line',source:src,'source-layer':'building',filter:['==',['get','id'],selectedId],paint:{'line-color':'#1f6feb','line-width':3}},
  {id:'up-osm-selected-area',type:'line',source:src,'source-layer':'landcover',filter:['==',['get','id'],selectedId],paint:{'line-color':'#1f6feb','line-width':3}},
  {id:'up-osm-selected-road',type:'line',source:src,'source-layer':'road',filter:['==',['get','id'],selectedId],paint:{'line-color':'#1f6feb','line-width':5,'line-opacity':.7}},
 ];
}

export const OPACITY_PROPERTY={fill:'fill-opacity',line:'line-opacity',circle:'circle-opacity','fill-extrusion':'fill-extrusion-opacity'};

// A world polygon with the municipality cut out: dims everything outside the study area.
export function outsideMask(boundary){
 const feature=boundary?.features?.[0];if(!feature)return {type:'FeatureCollection',features:[]};
 const polygons=feature.geometry.type==='Polygon'?[feature.geometry.coordinates]:feature.geometry.coordinates;
 const world=[[-180,-85],[180,-85],[180,85],[-180,85],[-180,-85]];
 return {type:'FeatureCollection',features:[{type:'Feature',properties:{},geometry:{type:'Polygon',coordinates:[world,...polygons.map(p=>p[0])]}}]};
}

export function absolute(url){
 if(typeof window==='undefined'||/^https?:/.test(url))return url;
 return window.location.origin+url;
}

export function satelliteStyle(satellite){
 return {version:8,glyphs:'https://basemaps.cartocdn.com/fonts/{fontstack}/{range}.pbf',sources:{satellite:{type:'raster',tiles:[satellite.tiles],tileSize:256,maxzoom:satellite.maxzoom||15,attribution:satellite.attribution}},
  layers:[{id:'background',type:'background',paint:{'background-color':'#1d2329'}},{id:'satellite',type:'raster',source:'satellite'}]};
}

export function boundsOf(geojson){
 let w=180,s=90,e=-180,n=-90;
 const visit=c=>{if(typeof c[0]==='number'){w=Math.min(w,c[0]);e=Math.max(e,c[0]);s=Math.min(s,c[1]);n=Math.max(n,c[1])}else c.forEach(visit)};
 for(const f of geojson?.features||[])visit(f.geometry.coordinates);
 return w<e?[[w,s],[e,n]]:null;
}
