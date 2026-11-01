import {memo,useEffect,useMemo,useRef,useState} from 'react';
import maplibregl from 'maplibre-gl';
import {EMPTY,BASEMAPS,labBounds,cameraFor,datasetForMode,sourceForDisplay} from './catalog.js';
import {measurementGeoJSON} from './measurements.js';
import {api} from '../lib/api.js';
const contextLayers=['up-landcover','up-waterways','up-roads','up-poi-areas','up-pois','up-buildings','up-buildings-3d','up-boundary','up-selection'];
const reduced=()=>typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches;
function styleFor(basemap,catalog){
 if(basemap==='satellite'&&catalog?.satellite?.tiles)return {version:8,sources:{satellite:{type:'raster',tiles:[catalog.satellite.tiles],tileSize:256,attribution:catalog.satellite.attribution}},layers:[{id:'satellite',type:'raster',source:'satellite'}]};
 return basemap==='dark'?(import.meta.env.VITE_MAP_STYLE_URL||BASEMAPS.dark):BASEMAPS.light;
}
function removeSource(map,id){for(const layer of [...(map.getStyle()?.layers||[])].reverse())if(layer.source===id)map.removeLayer(layer.id);if(map.getSource(id))map.removeSource(id)}
function ramp(theme,dataset){
 const field=dataset.value_field||theme.id;
 if(dataset.legend?.length){const entries=dataset.legend.flatMap(item=>[item.value,item.color]);return ['match',['get',field],...entries,'#acb6b0']}
 const colors=dataset.colors||theme.colors,limits=dataset.range||theme.range;
 return ['case',['==',['typeof',['get',field]],'number'],['interpolate',['linear'],['get',field],...colors.flatMap((c,i)=>[limits[0]+(limits[1]-limits[0])*i/(colors.length-1),c])],'#acb6b0'];
}
export const MapCanvas=memo(function MapCanvas(props){
 const {city,place,basemap,context,visibility,contextOpacity={},mode,theme,year,catalog,weights,is3d,layerSettings,selectedId,referenceMap,comparisonTheme,comparisonRange,labQuery,clusters,tool,measurement}=props;
 const container=useRef(null),instance=useRef(null),latest=useRef(props),descriptors=useRef(new Map()),[epoch,setEpoch]=useState(0),styleKey=useRef('');latest.current=props;
 const rasterDefinitions=useMemo(()=>{
  if(mode==='demo'&&catalog?.demo_years?.includes(year)&&['lst','ndvi','ndbi','risk','population'].includes(theme.id))return [{id:'up-data-'+theme.id,theme,dataset:{},source:{type:'raster',tiles:['/api/geo/lab/tiles/'+theme.id+'/'+year+'/{z}/{x}/{y}.png?'+new URLSearchParams({city,...Object.fromEntries(new URLSearchParams(labQuery)),...(comparisonRange?{display_min:comparisonRange[0],display_max:comparisonRange[1]}:{})})],tileSize:256,bounds:labBounds(city),attribution:'Synthetic laboratory · not observations',maxzoom:17}}];
  if(!['observed','predicted'].includes(mode))return [];
  return (catalog?.layers||[]).filter(t=>!comparisonTheme||t.id===comparisonTheme).flatMap(t=>{const d=datasetForMode(t,year,mode),source=sourceForDisplay(d,comparisonRange);return source?[{id:'up-data-'+t.id,theme:t,dataset:d,source}]:[]});
 },[mode,theme,city,year,weights,catalog,comparisonTheme,comparisonRange,labQuery]);
 const vectorDefinitions=useMemo(()=>{
  if(mode==='demo'&&clusters&&catalog?.demo_years?.includes(year))return [{id:'up-data-lab-clusters',theme:{...theme,id:'lab-clusters'},dataset:{value_field:'lst',range:[20,45],colors:theme.colors},url:'/api/geo/lab/clusters?'+new URLSearchParams({city,year,...Object.fromEntries(new URLSearchParams(labQuery))})}];

  if(!['observed','predicted'].includes(mode))return [];
  const definitions=(catalog?.layers||[]).filter(t=>!comparisonTheme||t.id===comparisonTheme).flatMap(t=>{const original=datasetForMode(t,year,mode),d=original&&comparisonRange?{...original,range:comparisonRange}:original;return d?.type==='geojson'?[{id:'up-data-'+t.id,theme:t,dataset:d}]:[]});
  if(clusters&&['lst','predictions'].includes(theme.id)&&datasetForMode(theme,year,mode)?.sampleable&&['K','°C'].includes(datasetForMode(theme,year,mode)?.unit))definitions.push({id:'up-data-source-clusters',theme:{...theme,id:'source-clusters'},dataset:{},url:'/api/geo/analysis/'+theme.id+'/'+year+'?'+new URLSearchParams({city,mode,clusters:true})});
  return definitions;
 },[mode,theme,city,year,catalog,comparisonTheme,comparisonRange,clusters,labQuery]);
 useEffect(()=>{
  let map;
  try{
   styleKey.current=JSON.stringify([basemap,catalog?.satellite]);
   map=new maplibregl.Map({container:container.current,style:styleFor(basemap,catalog),...cameraFor(place,city),pitch:is3d?48:0,bearing:0,...props.initialCamera,maxPitch:75,preserveDrawingBuffer:true,attributionControl:{compact:true},renderWorldCopies:false});instance.current=map;
   map.addControl(new maplibregl.ScaleControl({maxWidth:100,unit:'metric'}),'bottom-left');
   if(!referenceMap)map.addControl(new maplibregl.NavigationControl({visualizePitch:true}),'top-right');
   map.on('style.load',()=>{descriptors.current.clear();setEpoch(v=>v+1)});
   map.on('load',()=>{latest.current.onReady?.(map);latest.current.onMove?.(map)});
   map.on('moveend',()=>latest.current.onMove?.(map));
   let lastPointer=0;
   map.on('mousemove',e=>{if(performance.now()-lastPointer>120){lastPointer=performance.now();latest.current.onPointer?.([e.lngLat.lng,e.lngLat.lat])}});
   map.on('click',e=>{if(latest.current.tool!=='identify'){latest.current.onMeasure?.([e.lngLat.lng,e.lngLat.lat]);return}const layers=(map.getStyle()?.layers||[]).filter(l=>l.id.startsWith('up-')&&!l.id.startsWith('up-measure')&&l.type!=='raster').map(l=>l.id);const features=map.queryRenderedFeatures(e.point,{layers});const active='up-data-'+latest.current.theme.id;const feature=features.find(f=>f.source===active)||features[0]||{properties:{kind:'map-location',source:'Map location'}};latest.current.onInspect?.(feature,e.lngLat)});
   map.on('error',event=>latest.current.onStatus?.('Map resource failed'+(event.sourceId?' ('+event.sourceId+')':'')+': '+(event.error?.message||'Check provider access or choose another basemap.')));
  }catch(e){latest.current.onStatus?.('The map could not start: '+e.message)}
  return()=>{instance.current=null;map?.remove()};
 },[]);
 useEffect(()=>{const map=instance.current;if(!map)return;const key=JSON.stringify([basemap,catalog?.satellite]);if(styleKey.current===key)return;styleKey.current=key;map.setStyle(styleFor(basemap,catalog))},[basemap,catalog?.satellite]);
 const previous3d=useRef(is3d);
 useEffect(()=>{if(previous3d.current===is3d)return;previous3d.current=is3d;instance.current?.easeTo({pitch:is3d?48:0,bearing:is3d?-15:0,duration:reduced()?0:650})},[is3d]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;
  if(!map.getSource('up-context')){
   map.addSource('up-context',{type:'geojson',data:context||EMPTY,tolerance:.35,attribution:'© OpenStreetMap contributors'});
   const add=(id,type,filter,paint)=>map.addLayer({id,type,source:'up-context',filter,paint});const kind=k=>['==',['get','kind'],k];
   add('up-landcover','fill',kind('landcover'),{'fill-color':['match',['coalesce',['get','natural',['get','tags']],['get','landuse',['get','tags']],['get','leisure',['get','tags']],'other'],'water','#85afc8','forest','#9ab59b','wood','#9ab59b','park','#a5bda1','garden','#a5bda1','residential','#c3c6bd','industrial','#bab0bf','#bdc5a8'],'fill-opacity':.28});
   add('up-waterways','line',kind('waterway'),{'line-color':'#79a7c2','line-opacity':.75,'line-width':['interpolate',['linear'],['zoom'],11,.6,16,2.3]});
   add('up-roads','line',kind('road'),{'line-color':'#84938a','line-opacity':.35,'line-width':['interpolate',['linear'],['zoom'],11,.3,16,1.4]});
   add('up-pois','circle',kind('poi'),{'circle-color':'#668c9b','circle-radius':['interpolate',['linear'],['zoom'],11,2,16,4],'circle-stroke-width':1,'circle-stroke-color':'#ffffff'});
   add('up-poi-areas','fill',kind('poi'),{'fill-color':'#a5bda1','fill-outline-color':'#668c9b','fill-opacity':.3});
   add('up-buildings','fill',kind('building'),{'fill-color':'#aab9b7','fill-outline-color':'#8e9e9c','fill-opacity':.45});
   add('up-buildings-3d','fill-extrusion',['all',kind('building'),['>', ['coalesce',['get','height_m'],0],0]],{'fill-extrusion-color':'#b1c2c1','fill-extrusion-height':['get','height_m'],'fill-extrusion-opacity':.9,'fill-extrusion-vertical-gradient':true});
   add('up-boundary','line',kind('boundary'),{'line-color':'#668c9b','line-width':1.5,'line-dasharray':[3,2]});
   add('up-selection','line',['==',['get','id'],''],{'line-color':'#3c6e84','line-width':3});
  }else map.getSource('up-context').setData(context||EMPTY);
 },[context,epoch]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;
  const geometry=place?.boundary||EMPTY;
  if(!map.getSource('up-place')){map.addSource('up-place',{type:'geojson',data:geometry});map.addLayer({id:'up-place-line',type:'line',source:'up-place',paint:{'line-color':'#789ba9','line-width':2,'line-dasharray':[4,2]}})}else map.getSource('up-place').setData(geometry);
 },[place?.boundary,epoch]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;
  const definitions=[...rasterDefinitions,...vectorDefinitions];const keep=new Set(definitions.map(d=>d.id));
  for(const id of descriptors.current.keys())if(!keep.has(id)){removeSource(map,id);descriptors.current.delete(id)}
  for(const d of definitions){
   const signature=JSON.stringify(d);if(descriptors.current.get(d.id)===signature)continue;
   removeSource(map,d.id);descriptors.current.set(d.id,signature);
   if(d.source){map.addSource(d.id,d.source);map.addLayer({id:d.id,type:'raster',source:d.id,paint:{'raster-opacity':layerSettings[d.theme.id]?.opacity??.7,'raster-resampling':'nearest','raster-fade-duration':0}},map.getLayer('up-roads')?'up-roads':undefined)}
   else{
    map.addSource(d.id,{type:'geojson',data:EMPTY,attribution:d.dataset.attribution||'Synthetic demonstration'});const color=d.id.endsWith('-clusters')?['match',['get','kind'],'hotspot','#ae3e47','#367eae']:mode==='demo'?'#d49176':ramp(d.theme,d.dataset);
    map.addLayer({id:d.id+'-fill',type:'fill',source:d.id,filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':color,'fill-opacity':layerSettings[d.theme.id]?.opacity??.7,'fill-outline-color':'#849a91'}},map.getLayer('up-roads')?'up-roads':undefined);
    map.addLayer({id:d.id+'-line',type:'line',source:d.id,filter:['==',['geometry-type'],'LineString'],paint:{'line-color':color,'line-width':2.5,'line-opacity':layerSettings[d.theme.id]?.opacity??.7}});
    map.addLayer({id:d.id+'-point',type:'circle',source:d.id,filter:['==',['geometry-type'],'Point'],paint:{'circle-color':color,'circle-radius':6,'circle-opacity':layerSettings[d.theme.id]?.opacity??.7,'circle-stroke-width':1.5,'circle-stroke-color':'#fff'}});
   }
  }
 },[rasterDefinitions,vectorDefinitions,epoch]);
 const vectorVisibilityKey=vectorDefinitions.map(d=>layerSettings[d.theme.id]?.visible?d.id:'').join(',');
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;let timer;const controllers=new Map(),loadedStatic=new Set();
  const load=()=>{clearTimeout(timer);timer=setTimeout(()=>{for(const d of vectorDefinitions){
   const visible=visibility.analytical&&(d.id.endsWith('-clusters')||layerSettings[d.theme.id]?.visible);if(!visible||d.url&&(loadedStatic.has(d.id)||controllers.has(d.id)))continue;
   controllers.get(d.id)?.abort();const controller=new AbortController();controllers.set(d.id,controller);const b=map.getBounds();
   const url=d.url||'/api/geo/features?'+new URLSearchParams({city,theme:d.theme.id,year,bbox:[b.getWest(),b.getSouth(),b.getEast(),b.getNorth()].join(',')});
   api(url.replace(/^\/api\//,''),{signal:controller.signal}).then(data=>{if(!controller.signal.aborted){map.getSource(d.id)?.setData(data);if(d.url)loadedStatic.add(d.id)}}).catch(e=>{if(e.name!=='AbortError')latest.current.onStatus?.(e.message)});
  }},180)};
  load();map.on('moveend',load);return()=>{clearTimeout(timer);controllers.forEach(c=>c.abort());map.off('moveend',load)};
 },[vectorDefinitions,vectorVisibilityKey,visibility.analytical,epoch,mode,city,year]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;
  for(const [id,key] of [['up-landcover','landcover'],['up-waterways','landcover'],['up-roads','roads'],['up-pois','pois'],['up-poi-areas','pois'],['up-buildings','buildings'],['up-boundary','boundary'],['up-place-line','boundary']])if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visibility[key]===false?'none':'visible');
  if(map.getLayer('up-buildings-3d'))map.setLayoutProperty('up-buildings-3d','visibility',visibility.buildings&&is3d?'visible':'none');
  for(const [id,key,paint] of [['up-landcover','landcover','fill-opacity'],['up-waterways','landcover','line-opacity'],['up-roads','roads','line-opacity'],['up-buildings','buildings','fill-opacity'],['up-buildings-3d','buildings','fill-extrusion-opacity'],['up-pois','pois','circle-opacity'],['up-poi-areas','pois','fill-opacity'],['up-boundary','boundary','line-opacity']])if(map.getLayer(id)&&Number.isFinite(contextOpacity[key]))map.setPaintProperty(id,paint,contextOpacity[key]);
  if(map.getLayer('up-selection'))map.setFilter('up-selection',['==',['get','id'],selectedId??'']);
  for(const d of [...rasterDefinitions,...vectorDefinitions]){
   const state=layerSettings[d.theme.id]||{visible:d.id.endsWith('-clusters'),opacity:.45},show=visibility.analytical&&state.visible;
   for(const [id,paint] of [[d.id,'raster-opacity'],[d.id+'-fill','fill-opacity'],[d.id+'-point','circle-opacity'],[d.id+'-line','line-opacity']])if(map.getLayer(id)){map.setLayoutProperty(id,'visibility',show?'visible':'none');map.setPaintProperty(id,paint,state.opacity)}
  }
  const ordered=[...rasterDefinitions,...vectorDefinitions].sort((a,b)=>(layerSettings[a.theme.id]?.order??0)-(layerSettings[b.theme.id]?.order??0));
  for(const d of ordered)for(const id of [d.id,d.id+'-fill',d.id+'-line',d.id+'-point'])if(map.getLayer(id))map.moveLayer(id,map.getLayer('up-roads')?'up-roads':undefined);
 },[layerSettings,visibility,contextOpacity,is3d,selectedId,rasterDefinitions,vectorDefinitions,epoch,mode]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;const dem=catalog?.terrain;
  if((is3d||basemap==='terrain')&&dem?.url){if(!map.getSource('up-dem'))map.addSource('up-dem',{type:'raster-dem',url:dem.url,encoding:dem.encoding||'mapbox',tileSize:256,attribution:dem.attribution});map.setTerrain({source:'up-dem',exaggeration:1})}else if(map.getTerrain())map.setTerrain(null);
 },[is3d,basemap,catalog?.terrain,epoch]);
 useEffect(()=>{const map=instance.current;if(!map||!referenceMap)return;const sync=()=>map.jumpTo({center:referenceMap.getCenter(),zoom:referenceMap.getZoom(),pitch:referenceMap.getPitch(),bearing:referenceMap.getBearing()});referenceMap.on('move',sync);sync();return()=>referenceMap.off('move',sync)},[referenceMap]);
 useEffect(()=>{
  const map=instance.current;if(!map||!epoch)return;
  const data=measurementGeoJSON(measurement||[],tool);
  if(!map.getSource('up-measure')){map.addSource('up-measure',{type:'geojson',data});map.addLayer({id:'up-measure-area',type:'fill',source:'up-measure',filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':'#447e96','fill-opacity':.15}});map.addLayer({id:'up-measure-line',type:'line',source:'up-measure',paint:{'line-color':'#285b79','line-width':2}});map.addLayer({id:'up-measure-points',type:'circle',source:'up-measure',filter:['==',['geometry-type'],'Point'],paint:{'circle-color':'#ffffff','circle-stroke-color':'#285b79','circle-stroke-width':2,'circle-radius':4}})}else map.getSource('up-measure').setData(data);
 },[measurement,tool,epoch]);
 useEffect(()=>{const observer=new ResizeObserver(()=>instance.current?.resize());observer.observe(container.current);return()=>observer.disconnect()},[]);
 return <div ref={container} className="gis-canvas" aria-label="Interactive environmental intelligence map"/>;
});
