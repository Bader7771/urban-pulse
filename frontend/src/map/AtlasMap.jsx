import {Component,memo,useEffect,useRef,useState} from 'react';
import maplibregl from 'maplibre-gl';
import {BASEMAPS,OSM_EMPHASIS,OPACITY_PROPERTY,absolute,buildingExtrusionSpec,osmLayers,outsideMask,satelliteStyle} from './mapStyle.js';
import {measurementGeoJSON} from './measurements.js';

const EMPTY={type:'FeatureCollection',features:[]};
const reducedMotion=()=>typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches;

function styleFor(basemap,satellite){
 if(basemap==='satellite'&&satellite?.tiles)return satelliteStyle(satellite);
 return (BASEMAPS[basemap]||BASEMAPS.light).style;
}
function firstSymbol(map){return (map.getStyle()?.layers||[]).find(l=>l.type==='symbol')?.id}
function removeLayers(map,prefix){for(const l of [...(map.getStyle()?.layers||[])].reverse())if(l.id.startsWith(prefix))map.removeLayer(l.id)}
function removeSource(map,id){for(const l of [...(map.getStyle()?.layers||[])].reverse())if(l.source===id)map.removeLayer(l.id);if(map.getSource(id))map.removeSource(id)}

/**
 * Imperative MapLibre wrapper. Each effect owns one concern and is re-applied after a basemap
 * style switch (epoch). Interaction results are reported upward; no data is fetched here except tiles.
 */
export const AtlasMap=memo(function AtlasMap(props){
 const {city,camera,basemap,satellite,terrain,view3d,mode,osmVisibility,boundary,dimOutside,rasters,hotspots,selectedId,measurement,tool,referenceMap,interactive=true}=props;
 const container=useRef(null),mapRef=useRef(null),latest=useRef(props),[epoch,setEpoch]=useState(0),styleKey=useRef(''),ready=useRef(false);
 latest.current=props;

 // Create once.
 useEffect(()=>{
  let map;
  try{
   styleKey.current=JSON.stringify([basemap,satellite?.tiles]);
   map=new maplibregl.Map({container:container.current,style:styleFor(basemap,satellite),center:camera.center,zoom:camera.zoom,pitch:camera.pitch||0,bearing:camera.bearing||0,
    maxPitch:85,preserveDrawingBuffer:true,attributionControl:{compact:true},renderWorldCopies:false,interactive,fadeDuration:0,maxTileCacheSize:256});
   mapRef.current=map;
   map.addControl(new maplibregl.ScaleControl({maxWidth:110,unit:'metric'}),'bottom-left');
   // Custom layers may only be touched between 'style.load' and the next setStyle().
   map.on('style.load',()=>{ready.current=true;setEpoch(v=>v+1)});
   map.on('load',()=>{if(import.meta.env?.DEV&&interactive)window.__urbanpulseMap=map;latest.current.onReady?.(map)});
   map.on('moveend',()=>latest.current.onMove?.(map));
   let last=0;
   map.on('mousemove',e=>{const now=performance.now();if(now-last<80)return;last=now;
    // queryTerrainElevation returns the rendered (exaggerated) height; divide to report the DEM value.
    const terrain=map.getTerrain(),elevation=terrain?map.queryTerrainElevation(e.lngLat)/(terrain.exaggeration||1):null;
    latest.current.onPointer?.({lng:e.lngLat.lng,lat:e.lngLat.lat,elevation:Number.isFinite(elevation)?elevation:null})});
   map.on('click',e=>{
    if(latest.current.tool&&latest.current.tool!=='identify'){latest.current.onMeasure?.([e.lngLat.lng,e.lngLat.lat]);return}
    const layers=(map.getStyle()?.layers||[]).filter(l=>l.id.startsWith('up-')&&l.type!=='raster'&&l.type!=='hillshade'&&!l.id.startsWith('up-measure')&&!l.id.startsWith('up-mask')&&!l.id.includes('selected')).map(l=>l.id);
    const features=map.queryRenderedFeatures(e.point,{layers});
    latest.current.onInspect?.({features,lngLat:e.lngLat});
   });
   map.on('error',event=>{const message=event.error?.message||'';if(/aborted|AbortError/i.test(message))return;latest.current.onError?.('Map resource failed'+(event.sourceId?' ('+event.sourceId+')':'')+': '+(message||'unknown error'))});
  }catch(error){latest.current.onError?.('The map could not start: '+error.message)}
  return()=>{mapRef.current=null;map?.remove()};
 },[]);

 // Basemap switch: setStyle drops custom sources; the epoch effect re-adds them.
 useEffect(()=>{const map=mapRef.current;if(!map)return;const key=JSON.stringify([basemap,satellite?.tiles]);if(key===styleKey.current)return;styleKey.current=key;ready.current=false;if(map.getTerrain())map.setTerrain(null);map.setStyle(styleFor(basemap,satellite),{diff:false})},[basemap,satellite?.tiles]);

 // Terrain, hillshade and sky from the local Copernicus DEM.
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch)return;
  const available=terrain?.status==='available'&&terrain.tiles;
  if(available&&!map.getSource('up-dem')){
   const spec={type:'raster-dem',tiles:terrain.tiles.map(absolute),encoding:terrain.encoding||'terrarium',tileSize:terrain.tileSize||256,maxzoom:terrain.maxzoom||14,bounds:terrain.bounds,attribution:terrain.attribution};
   map.addSource('up-dem',spec);map.addSource('up-dem-shade',{...spec});
  }
  if(available&&view3d.hillshade&&!map.getLayer('up-hillshade'))map.addLayer({id:'up-hillshade',type:'hillshade',source:'up-dem-shade',paint:{'hillshade-exaggeration':.45,'hillshade-shadow-color':'#3d4a52','hillshade-highlight-color':'#ffffff','hillshade-accent-color':'#5d6c62'}},map.getLayer('up-osm-landcover')?'up-osm-landcover':firstSymbol(map));
  if(map.getLayer('up-hillshade'))map.setLayoutProperty('up-hillshade','visibility',available&&view3d.hillshade?'visible':'none');
  if(available&&view3d.enabled&&view3d.terrain)map.setTerrain({source:'up-dem',exaggeration:view3d.exaggeration});
  else if(map.getTerrain())map.setTerrain(null);
  try{
   if(view3d.enabled&&typeof map.setSky==='function')map.setSky({'sky-color':basemap==='dark'?'#0d1622':'#a9c8e6','horizon-color':basemap==='dark'?'#1d2b3a':'#e8eff5','fog-color':basemap==='dark'?'#1d2b3a':'#eef2f5','sky-horizon-blend':.6,'horizon-fog-blend':.7,'fog-ground-blend':.25,'atmosphere-blend':['interpolate',['linear'],['zoom'],0,1,12,0]});
  }catch{/* sky is cosmetic */}
 },[epoch,terrain?.status,view3d.enabled,view3d.terrain,view3d.exaggeration,view3d.hillshade,basemap]);

 // Municipal boundary + optional dimming outside the study area.
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch)return;
  const data=boundary||EMPTY;
  if(!map.getSource('up-city')){
   map.addSource('up-city',{type:'geojson',data});map.addSource('up-mask',{type:'geojson',data:outsideMask(data)});
   map.addLayer({id:'up-mask-fill',type:'fill',source:'up-mask',paint:{'fill-color':basemap==='dark'?'#05080c':'#ffffff','fill-opacity':0}},firstSymbol(map));
   map.addLayer({id:'up-city-line',type:'line',source:'up-city',paint:{'line-color':'#3f2d6b','line-width':['interpolate',['linear'],['zoom'],10,1.5,16,3],'line-opacity':.85,'line-dasharray':[4,2]}});
  }else{map.getSource('up-city').setData(data);map.getSource('up-mask').setData(outsideMask(data))}
  map.setPaintProperty('up-mask-fill','fill-opacity',dimOutside?(basemap==='satellite'?.45:.55):0);
  map.setLayoutProperty('up-city-line','visibility',osmVisibility.boundary===false?'none':'visible');
 },[epoch,boundary,dimOutside,basemap,osmVisibility.boundary]);

 // OSM vector tiles (all geographic layers + 3D buildings).
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch||!city)return;
  const url=absolute('/api/geo/vt/'+city+'/{z}/{x}/{y}.pbf');
  if(map.getSource('up-osm')&&map.getSource('up-osm').tiles?.[0]!==url)removeSource(map,'up-osm');
  if(!map.getSource('up-osm')){
   map.addSource('up-osm',{type:'vector',tiles:[url],minzoom:10,maxzoom:16,attribution:'© OpenStreetMap contributors (ODbL) · local snapshot'});
   const before=firstSymbol(map);
   for(const {group,...layer} of osmLayers(''))map.addLayer({...layer,metadata:{group}},before);
   map.addLayer({id:'up-osm-building-3d',type:'fill-extrusion',source:'up-osm','source-layer':'building',minzoom:13,paint:{'fill-extrusion-color':'#d79b62','fill-extrusion-height':0,'fill-extrusion-base':0,'fill-extrusion-opacity':.92,'fill-extrusion-vertical-gradient':true},metadata:{group:'buildings'}});
  }
 },[epoch,city]);

 // OSM emphasis per mode + user visibility + 3D building mode + selection.
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch||!map.getSource('up-osm'))return;
  const emphasis=OSM_EMPHASIS[mode]||OSM_EMPHASIS.explorer;
  for(const layer of map.getStyle().layers.filter(l=>l.source==='up-osm'&&!l.id.includes('selected')&&l.id!=='up-osm-building-3d')){
   const group=layer.metadata?.group,weight=emphasis[group]??0,visible=osmVisibility[group]!==false&&weight>0;
   map.setLayoutProperty(layer.id,'visibility',visible?'visible':'none');
   const property=OPACITY_PROPERTY[layer.type];
   if(property&&visible){
    const base=layer.id==='up-osm-landcover'?.55:layer.id==='up-osm-water'||layer.id==='up-osm-waterway'?.75:layer.id==='up-osm-poi-area'?.5:layer.id==='up-osm-building'?.85:1;
    map.setPaintProperty(layer.id,property,base*weight);
   }
  }
  const extrude=view3d.enabled&&view3d.buildings!=='flat'&&osmVisibility.buildings!==false;
  const spec=buildingExtrusionSpec(view3d.buildings);
  map.setLayoutProperty('up-osm-building-3d','visibility',extrude?'visible':'none');
  if(extrude){
   map.setFilter('up-osm-building-3d',spec.filter);
   map.setPaintProperty('up-osm-building-3d','fill-extrusion-height',spec.height);
   map.setPaintProperty('up-osm-building-3d','fill-extrusion-color',['case',['==',['get','id'],selectedId||''],'#1f6feb',spec.color]);
   map.setPaintProperty('up-osm-building-3d','fill-extrusion-opacity',mode==='explorer'?.92:.75);
  }
  for(const id of ['up-osm-selected','up-osm-selected-area','up-osm-selected-road'])if(map.getLayer(id))map.setFilter(id,['==',['get','id'],selectedId||'']);
 },[epoch,mode,osmVisibility,view3d.enabled,view3d.buildings,selectedId]);

 // Environmental raster layers (catalogued GeoTIFF tiles), drawn beneath roads, buildings and labels.
 const rasterKey=JSON.stringify((rasters||[]).map(r=>[r.id,r.tiles,r.bounds,r.maxzoom,r.smooth]));
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch)return;
  const wanted=new Set((rasters||[]).map(r=>'up-raster-'+r.id));
  for(const l of [...map.getStyle().layers])if(l.id.startsWith('up-raster-')&&!wanted.has(l.id))removeSource(map,l.id);
  const before=map.getLayer('up-osm-road-casing')?'up-osm-road-casing':firstSymbol(map);
  for(const r of rasters||[]){
   const id='up-raster-'+r.id,tiles=r.tiles.map(t=>absolute(t+(r.smooth?(t.includes('?')?'&':'?')+'smooth=true':'')));
   const signature=JSON.stringify(tiles);
   if(map.getSource(id)&&map.getSource(id).__signature===signature)continue;
   removeSource(map,id);
   map.addSource(id,{type:'raster',tiles,tileSize:256,maxzoom:r.maxzoom||15,...(r.bounds?{bounds:r.bounds}:{}),attribution:r.attribution});
   map.getSource(id).__signature=signature;
   map.addLayer({id,type:'raster',source:id,paint:{'raster-opacity':r.opacity??.8,'raster-resampling':r.smooth?'linear':'nearest','raster-fade-duration':0}},before);
  }
 },[epoch,rasterKey]);
 const opacityKey=JSON.stringify((rasters||[]).map(r=>[r.id,r.opacity,r.visible!==false]));
 useEffect(()=>{const map=ready.current?mapRef.current:null;if(!map||!epoch)return;for(const r of rasters||[]){const id='up-raster-'+r.id;if(map.getLayer(id)){map.setPaintProperty(id,'raster-opacity',r.opacity??.8);map.setLayoutProperty(id,'visibility',r.visible===false?'none':'visible')}}},[epoch,opacityKey,rasterKey]);

 // Hotspot / coolspot polygons (Gi* or threshold clusters) — clickable.
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch)return;
  const data=hotspots||EMPTY;
  if(!map.getSource('up-hotspots')){
   map.addSource('up-hotspots',{type:'geojson',data});
   map.addLayer({id:'up-hotspots-fill',type:'fill',source:'up-hotspots',paint:{'fill-color':['match',['get','kind'],'hotspot','#d7301f','#2166ac'],'fill-opacity':.22}},firstSymbol(map));
   map.addLayer({id:'up-hotspots-line',type:'line',source:'up-hotspots',paint:{'line-color':['match',['get','kind'],'hotspot','#a50026','#08306b'],'line-width':2}},firstSymbol(map));
  }else map.getSource('up-hotspots').setData(data);
 },[epoch,hotspots]);

 // Measurement sketch.
 useEffect(()=>{
  const map=ready.current?mapRef.current:null;if(!map||!epoch)return;
  const data=measurementGeoJSON(measurement||[],tool);
  if(!map.getSource('up-measure')){
   map.addSource('up-measure',{type:'geojson',data});
   map.addLayer({id:'up-measure-area',type:'fill',source:'up-measure',filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':'#1f6feb','fill-opacity':.12}});
   map.addLayer({id:'up-measure-line',type:'line',source:'up-measure',paint:{'line-color':'#1f6feb','line-width':2.5,'line-dasharray':[2,1]}});
   map.addLayer({id:'up-measure-points',type:'circle',source:'up-measure',filter:['==',['geometry-type'],'Point'],paint:{'circle-color':'#ffffff','circle-stroke-color':'#1f6feb','circle-stroke-width':2,'circle-radius':4}});
  }else map.getSource('up-measure').setData(data);
  map.getCanvas().style.cursor=tool&&tool!=='identify'?'crosshair':'';
 },[epoch,measurement,tool]);

 // Swipe comparison: mirror the reference camera.
 useEffect(()=>{const map=mapRef.current;if(!map||!referenceMap)return;const sync=()=>map.jumpTo({center:referenceMap.getCenter(),zoom:referenceMap.getZoom(),pitch:referenceMap.getPitch(),bearing:referenceMap.getBearing()});referenceMap.on('move',sync);sync();return()=>referenceMap.off('move',sync)},[referenceMap]);

 useEffect(()=>{const observer=new ResizeObserver(()=>mapRef.current?.resize());observer.observe(container.current);return()=>observer.disconnect()},[]);
 return <div ref={container} className="atlas-canvas" aria-label="Interactive 3D environmental map"/>;
});

export function flyToPitch(map,{enabled,pitch,bearing}){
 if(!map)return;
 map.easeTo({pitch:enabled?pitch:0,bearing:enabled?bearing:0,duration:reducedMotion()?0:900});
}

/** Shows a map failure in place (with the message) instead of unmounting the whole workspace. */
export class MapErrorBoundary extends Component{
 constructor(props){super(props);this.state={error:null,attempt:0}}
 static getDerivedStateFromError(error){return {error}}
 componentDidCatch(error){console.error('Map rendering failed:',error)}
 render(){
  if(!this.state.error)return <div key={this.state.attempt} className="atlas-canvas">{this.props.children}</div>;
  return <div className="atlas-canvas atlas-map-failed" role="alert"><strong>The map stopped rendering</strong><code>{String(this.state.error.message||this.state.error)}</code>
   <button onClick={()=>this.setState(s=>({error:null,attempt:s.attempt+1}))}>Reload map</button></div>;
 }
}
