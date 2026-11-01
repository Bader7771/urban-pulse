import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Layers,LocateFixed,Maximize2,Box,Info,Play,Pause,ArrowLeftRight,ChevronDown,Compass,Download} from 'lucide-react';
import {MapCanvas} from './MapCanvas.jsx';
import {contextQuery,createContextLoader} from './contextLoader.js';
import {DataBadge} from '../components/UI.jsx';
import {api,downloadJSON} from '../lib/api.js';
import {EMPTY,FALLBACK_THEMES,availableYears,validCoordinateQuery,layerStatus,comparisonCompatible,samplingGroup,cameraFor,sharedDisplayRange,periodLabel,datasetForMode} from './catalog.js';
import {MapLegend,MapLayerPanel,MapInspector,MapNotice} from './MapPanels.jsx';
import {MODES,LAB_DEFAULTS} from './modes.js';
import {ModeControls} from './ModeControls.jsx';
import {measurementSummary} from './measurements.js';
import './map.css';
// Preserve bounded responses and city availability across map/city remounts.
const contextCache={responses:new Map(),unavailable:new Map()};
export default function UrbanMap({city,place,catalogOverride:catalog,year:dashboardYear,weights,layer,setLayer,onViewChange,onSampleSelect,defaults,initialState}){
 const host=useRef(null),map=useRef(null),sampleRequest=useRef(null),settingsByMode=useRef(initialState?.modeSettings||{});
 const [lab,setLab]=useState(initialState?.lab||{...LAB_DEFAULTS}),[committedLab,setCommittedLab]=useState(initialState?.lab||{...LAB_DEFAULTS}),[clusters,setClusters]=useState(false),[legendVisible,setLegendVisible]=useState(true),[tool,setTool]=useState('identify'),[measurement,setMeasurement]=useState([]),[sourceAnalysis,setSourceAnalysis]=useState(null),[analysisError,setAnalysisError]=useState('');
 useEffect(()=>{const timer=setTimeout(()=>setCommittedLab(lab),280);return()=>clearTimeout(timer)},[lab]);
 const labQuery=useMemo(()=>new URLSearchParams(committedLab).toString(),[committedLab]);
 const [year,setYear]=useState(initialState?.year??dashboardYear),[mode,setMode]=useState(initialState?.mode||'context'),[basemap,setBasemap]=useState(initialState?.basemap||defaults?.basemap||'light'),[is3d,setIs3d]=useState(initialState?.is3d??defaults?.is3d??false),[context,setContext]=useState(EMPTY);
 const [layerSettings,setLayerSettings]=useState(()=>initialState?.layerSettings||Object.fromEntries(FALLBACK_THEMES.map(t=>[t.id,{visible:t.id==='lst',opacity:.72}])));
 const [visibility,setVisibility]=useState(initialState?.visibility||{buildings:true,roads:true,landcover:true,boundary:true,pois:true,analytical:true}),[managerOpen,setManagerOpen]=useState(false),[selected,setSelected]=useState(null),[busy,setBusy]=useState(false),[status,setStatus]=useState(''),[pointer,setPointer]=useState(place.center);
 const [query,setQuery]=useState(''),[results,setResults]=useState([]),[searchError,setSearchError]=useState(''),[comparison,setComparison]=useState(false),[beforeYear,setBeforeYear]=useState(2015),[split,setSplit]=useState(50),[playing,setPlaying]=useState(false),[mapInstance,setMapInstance]=useState(null);
 const [camera,setCamera]=useState(initialState?.camera||null),initialCamera=useRef(initialState?.camera||null);
 const [contextError,setContextError]=useState(null);
 const [contextOpacity,setContextOpacity]=useState(initialState?.contextOpacity||{buildings:.45,roads:.55,landcover:.32,pois:.85,boundary:.8});
 const [demoRecords,setDemoRecords]=useState({}),[demoError,setDemoError]=useState('');
 const themes=catalog?.layers||FALLBACK_THEMES,theme=themes[layer]||themes[0],dataset=['observed','predicted'].includes(mode)?datasetForMode(theme,year,mode):null,periods=availableYears(theme,mode,catalog),periodKey=periods.join(',');
 const selectionKey=[city,mode,theme.id,year,labQuery].join('|'),analysisKey=[city,mode,theme.id,year].join('|');
 const currentSelection=selected?.scope===selectionKey?selected:null,activeAnalysis=sourceAnalysis?.key===analysisKey&&sourceAnalysis.dataset===dataset?sourceAnalysis.data:null;
 const supportedDemo=!!catalog?.demo_years?.includes(year)&&MODES.demo.layers.includes(theme.id);
 const beforeDataset=['observed','predicted'].includes(mode)?datasetForMode(theme,beforeYear,mode):null;
 const demoKey=y=>[city,y,theme.id,labQuery].join('|');
 const demoDataset=demoRecords[demoKey(year)]||null,beforeDemo=demoRecords[demoKey(beforeYear)]||null;
 const compatiblePeriods=periods.filter(y=>y!==year&&(mode==='demo'?supportedDemo:['observed','predicted'].includes(mode)&&comparisonCompatible(datasetForMode(theme,y,mode),dataset)));
 const compatibleKey=compatiblePeriods.join(',');
 const canCompare=compatiblePeriods.includes(beforeYear);
 const comparisonRange=useMemo(()=>comparison?(mode==='demo'?sharedDisplayRange(beforeDemo,demoDataset):sharedDisplayRange(beforeDataset,dataset)):null,[comparison,mode,beforeDataset,dataset,beforeDemo,demoDataset]);
 const shownDataset=mode==='demo'?demoDataset:dataset;
 const legendDataset=shownDataset&&comparisonRange?{...shownDataset,range:comparisonRange,display_range_method:'Shared compatible-period display scale'}:shownDataset;
 const activeStatus=mode==='demo'?'synthetic':['observed','predicted'].includes(mode)?layerStatus(dataset):'context';
 const onPointer=useCallback(point=>setPointer(point),[]);
 useEffect(()=>{onViewChange?.({placeId:place.id,mode,year,status:activeStatus,acquiredAt:['observed','predicted'].includes(mode)?dataset?.acquired_at:null,basemap,is3d,layerSettings,visibility,contextOpacity,camera,lab,modeSettings:settingsByMode.current})},[place.id,mode,year,activeStatus,dataset?.acquired_at,basemap,is3d,layerSettings,visibility,contextOpacity,camera,lab,onViewChange]);
 useEffect(()=>{setContext(EMPTY);setSelected(null);setPointer(place.center);setResults([]);setQuery('');setStatus('');setComparison(false);setPlaying(false);if(!['meknes','fes'].includes(place.study_area_id)&&mode==='demo')setMode('context')},[place.id]);
 const contextLoader=useMemo(()=>createContextLoader({store:contextCache,request:api,onData:data=>{setContext(data);setContextError(null)},onError:error=>{setContext(EMPTY);setContextError(error)},onBusy:setBusy}),[]);
 const loadContext=useCallback(m=>{
  const center=m.getCenter(),next={center:[center.lng,center.lat],zoom:m.getZoom(),bearing:m.getBearing(),pitch:m.getPitch()};
  setCamera(previous=>previous&&previous.center[0]===next.center[0]&&previous.center[1]===next.center[1]&&previous.zoom===next.zoom&&previous.bearing===next.bearing&&previous.pitch===next.pitch?previous:next);
  if(!place.study_area_id){contextLoader.cancel();setContext(EMPTY);return}
  const bounds=m.getBounds();
  contextLoader.schedule(contextQuery(place.study_area_id,[bounds.getWest(),bounds.getSouth(),bounds.getEast(),bounds.getNorth()],m.getZoom()));
 },[place.study_area_id,contextLoader]);
 useEffect(()=>{if(map.current)loadContext(map.current);return()=>contextLoader.cancel()},[loadContext,contextLoader]);
 useEffect(()=>{if(mode==='context'){setPlaying(false);setComparison(false);return}if(periods.length&&!periods.includes(year))setYear(periods.at(-1));if(compatiblePeriods.length&&!compatiblePeriods.includes(beforeYear))setBeforeYear(compatiblePeriods[0]);if(!canCompare)setComparison(false)},[mode,periodKey,compatibleKey,year,beforeYear,canCompare]);
 useEffect(()=>{if(!playing||!periods.length)return;const id=setInterval(()=>setYear(periods[(periods.indexOf(year)+1)%periods.length]),2400);return()=>clearInterval(id)},[playing,year,periodKey]);
 useEffect(()=>{sampleRequest.current?.abort();setSelected(null)},[city,mode,theme.id,year,labQuery]);
 useEffect(()=>()=>sampleRequest.current?.abort(),[]);
 const inspect=useCallback(async(feature,lngLat)=>{
  sampleRequest.current?.abort();const controller=new AbortController();sampleRequest.current=controller;
  const p={...feature.properties};if(typeof p.tags==='string'){try{p.tags=JSON.parse(p.tags)}catch{p.tags={}}}
  const clicked=themes.find(t=>'up-data-'+t.id===feature.source)||theme,product=['observed','predicted'].includes(mode)?datasetForMode(clicked,year,mode):mode==='demo'?demoDataset:null;
  const isGeographic=feature.source==='up-context'||feature.source==='up-place';
  const item={...p,scope:selectionKey,geometryType:feature.geometry?.type,geometry:feature.geometry,id:p.id??feature.id,coordinates:[lngLat.lng,lngLat.lat],metrics:{},theme:clicked,dataset:isGeographic?null:product,loading:!isGeographic&&mode!=='context'&&!!product};
  if(feature.source==='up-place'){item.name=place.name;item.source=place.boundary_source||place.source;item.kind=place.boundary?.metadata?.boundary_type||'Mapped place boundary'}
  setSelected(item);
  if(isGeographic||p.kind==='hotspot'||p.kind==='coolspot'){setSelected({...item,loading:false,dataset:null,metrics:{} });return}
  if(mode==='demo'&&product&&MODES.demo.layers.includes(clicked.id)){
   try{const data=await api('geo/lab/sample?'+new URLSearchParams({city,theme:clicked.id,year,...committedLab,lon:lngLat.lng,lat:lngLat.lat}),{signal:controller.signal});if(!controller.signal.aborted)setSelected({...item,loading:false,metrics:{[clicked.id]:data.value},reason:data.reason})}catch(error){if(!controller.signal.aborted)setSelected({...item,loading:false,reason:error.message})}return;
  }
  if(!['observed','predicted'].includes(mode)||!product)return;
  if(product.type==='geojson'){
   const own=feature.source==='up-data-'+clicked.id;
   setSelected({...item,loading:false,metrics:own?{[clicked.id]:p[product.value_field||clicked.id]}:{}});return;
  }
  const compatible=samplingGroup(themes.filter(t=>datasetForMode(t,year,mode)),clicked,year);
  if(!compatible.length){setSelected({...item,loading:false,reason:'No scientific sampling source is connected for this product.'});return}
  const responses=await Promise.allSettled(compatible.map(t=>api('geo/sample?'+new URLSearchParams({city,theme:t.id,year,lon:lngLat.lng,lat:lngLat.lat}),{signal:controller.signal})));
  if(controller.signal.aborted)return;
  const metrics={};let reason='';responses.forEach((r,i)=>{metrics[compatible[i].id]=r.status==='fulfilled'?r.value.value:null;if(r.status==='rejected')reason=r.reason.message});
  setSelected({...item,loading:false,metrics,reason});
 },[themes,theme,year,mode,city,place,onSampleSelect,demoDataset,committedLab,selectionKey]);
 useEffect(()=>{
  setDemoError('');
  if(mode!=='demo'||!supportedDemo)return;
  const controller=new AbortController();
  const years=[...new Set([year,...(comparison?[beforeYear]:[])])];
  Promise.all(years.map(async y=>[demoKey(y),await api('geo/lab/metadata?'+new URLSearchParams({city,year:y,theme:theme.id,...committedLab}),{signal:controller.signal})])).then(records=>{if(!controller.signal.aborted)setDemoRecords(Object.fromEntries(records))}).catch(error=>{if(!controller.signal.aborted)setDemoError(error.message)});
  return()=>controller.abort();
 },[mode,city,year,beforeYear,comparison,theme.id,supportedDemo,labQuery]);
 useEffect(()=>{
  setSourceAnalysis(null);setAnalysisError('');
  if(!['observed','predicted'].includes(mode)||!dataset?.sampleable)return;
  const controller=new AbortController();
  api('geo/analysis/'+theme.id+'/'+year+'?'+new URLSearchParams({city,mode}),{signal:controller.signal}).then(result=>{if(!controller.signal.aborted)setSourceAnalysis({key:analysisKey,dataset,data:result})}).catch(error=>{if(!controller.signal.aborted)setAnalysisError({key:analysisKey,dataset,message:error.message})});
  return()=>controller.abort();
 },[city,mode,year,theme.id,dataset]);
 function locate(){
  if(!navigator.geolocation){setStatus('Geolocation is unavailable in this browser.');return}
  navigator.geolocation.getCurrentPosition(position=>map.current?.flyTo({center:[position.coords.longitude,position.coords.latitude],zoom:14,duration:700}),error=>setStatus('Location unavailable: '+error.message),{timeout:10000,maximumAge:60000});
 }
 const ready=useCallback(m=>{map.current=m;setMapInstance(m)},[]);
 async function search(event){event.preventDefault();setSearchError('');const coordinate=validCoordinateQuery(query);if(coordinate){map.current?.flyTo({center:coordinate,zoom:15,duration:matchMedia('(prefers-reduced-motion: reduce)').matches?0:900});setResults([]);return}if(!place.study_area_id){setSearchError('Use the city search in the header, or enter longitude, latitude.');return}try{const data=await api('geo/search?'+new URLSearchParams({city:place.study_area_id,q:query}));setResults(data);if(!data.length)setSearchError('No named feature in the local snapshot. Try the city search above.')}catch(e){setSearchError(e.message)}}
 function switchMode(next){
  settingsByMode.current[mode]={layerSettings,layer};
  const remembered=settingsByMode.current[next];
  setLayerSettings(remembered?.layerSettings||Object.fromEntries(FALLBACK_THEMES.map(t=>[t.id,{visible:t.id==='lst',opacity:.72}])));
  setLayer(remembered?.layer??(next==='predicted'?Math.max(0,themes.findIndex(t=>t.id==='predictions')):0));
  sampleRequest.current?.abort();setSelected(null);setClusters(false);setComparison(false);setPlaying(false);setMeasurement([]);setTool('identify');setMode(next);
 }
 function setLayerOption(id,patch){setLayerSettings(old=>({...old,[id]:{visible:false,opacity:.72,...old[id],...patch}}))}
 function activate(index){setClusters(false);if(mode==='context')switchMode(themes[index].id==='predictions'?'predicted':'observed');setLayer(index);setLayerOption(themes[index].id,{visible:true})}
 const onMeasure=useCallback(point=>setMeasurement(v=>[...v,point]),[]);
 const shared={labQuery,committedLab,clusters,tool,measurement,onMeasure,city,place,basemap,context,visibility,contextOpacity,mode,theme,catalog,weights,is3d,layerSettings,selectedId:currentSelection?.id,comparisonTheme:comparison?theme.id:null,comparisonRange,initialCamera:initialCamera.current};
 const geographicCount=context.features.length;
 return <section ref={host} className="gis-workspace" aria-label="Environmental intelligence atlas">
  <div className="gis-command">
   <div className="gis-tool-group"><button className={managerOpen?'selected':''} aria-label="Toggle map layer panel" aria-expanded={managerOpen} onClick={()=>setManagerOpen(!managerOpen)}><Layers size={15}/>Layers<ChevronDown size={12}/></button>
    <select aria-label="Map data workspace" value={mode} onChange={e=>switchMode(e.target.value)}><option value="context">Geographic explorer</option><option value="observed">Real observations</option><option value="predicted">Predictive analysis</option><option value="demo" disabled={!catalog?.demo_years?.length}>Synthetic laboratory</option></select>
    {mode!=='context'&&<select className="dataset-selector" aria-label={mode==='predicted'?'Prediction period':'Dataset and acquisition date'} value={periods.includes(year)?year:''} onChange={e=>setYear(+e.target.value)}>{!periods.length&&<option value="">No validated dataset</option>}{periods.map(y=><option key={y} value={y}>{mode==='demo'?`Synthetic · ${y}`:periodLabel(datasetForMode(theme,y,mode))+' · '+datasetForMode(theme,y,mode)?.origin}</option>)}</select>}
   </div>
   <div className="gis-tool-group"><select aria-label="Basemap" value={basemap} onChange={e=>setBasemap(e.target.value)}><option value="light">Light basemap</option><option value="dark">Dark basemap</option><option value="satellite" disabled={!catalog?.satellite?.tiles||!catalog?.satellite?.attribution}>Satellite</option><option value="terrain" disabled={!catalog?.terrain?.url}>Terrain</option></select>
    <button aria-pressed={is3d} aria-label="Toggle 3D perspective" onClick={()=>setIs3d(!is3d)}><Box size={14}/>{is3d?'3D':'2D'}</button>
    <button aria-label="Use my location" title="Use my location" onClick={locate}><Compass size={15}/></button>
    <button aria-label="Reset map camera" title="Reset camera" onClick={()=>map.current?.flyTo({...cameraFor(place,city),pitch:is3d?48:0,bearing:0,duration:700})}><LocateFixed size={15}/></button>
    <button aria-label={mode==='context'?'Export geographic context':'Export layer metadata'} title={mode==='context'?'Export loaded GeoJSON':'Export metadata and provenance'} disabled={mode==='context'?!context.features.length:!shownDataset} onClick={()=>downloadJSON(mode==='context'?context:{...shownDataset,city,layer:theme.id},mode==='context'?'urbanpulse-context.geojson':'urbanpulse-layer-metadata.json')}><Download size={15}/></button>
    <button aria-label="Fullscreen map" title="Fullscreen" onClick={()=>{if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});else host.current?.requestFullscreen?.().catch(()=>setStatus('Fullscreen is unavailable in this browser.'))}}><Maximize2 size={15}/></button>
   </div>
  </div>
  <ModeControls {...{mode,lab,setLab,themes,layer,activate,clusters,setClusters,catalog}} dataset={shownDataset} statistics={mode==='demo'?demoDataset?.statistics:activeAnalysis?.statistics} analysisError={analysisError?.key===analysisKey&&analysisError.dataset===dataset?analysisError.message:''} analysisUnit={activeAnalysis?.unit||demoDataset?.unit}/>
  <div className="gis-map-tools" aria-label="Map analysis tools"><label>Tool <select aria-label="Map tool" value={tool} onChange={e=>{setTool(e.target.value);setMeasurement([]);setSelected(null)}}><option value="identify">Identify</option><option value="distance">Distance</option><option value="area">Area</option></select></label>{tool!=='identify'&&<><span>Click vertices · {measurementSummary(measurement,tool)}</span><button onClick={()=>setMeasurement([])}>Clear measurement</button></>}<button aria-pressed={legendVisible} onClick={()=>setLegendVisible(!legendVisible)}>Legend</button><button onClick={()=>{try{
    const source=map.current.getCanvas(),canvas=document.createElement('canvas');canvas.width=source.width;canvas.height=source.height;const ctx=canvas.getContext('2d');ctx.drawImage(source,0,0);
    const label=mode==='demo'?'SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS':MODES[mode].title+' · '+(shownDataset?.origin||'No environmental dataset');
    ctx.fillStyle='#fffffff0';ctx.fillRect(0,0,canvas.width,70);ctx.fillStyle='#244454';ctx.font='13px sans-serif';ctx.fillText(label,12,22,canvas.width-24);ctx.fillText(place.name+' · '+(shownDataset?.acquired_at||shownDataset?.prediction_period||(mode==='demo'?'Laboratory '+year:'')),12,43,canvas.width-24);
    ctx.font='10px sans-serif';ctx.fillText(['light','dark'].includes(basemap)?'Basemap © OpenStreetMap contributors · © CARTO':(catalog?.satellite?.attribution||catalog?.terrain?.attribution||'Configured basemap'),12,60,canvas.width-24);
    const a=document.createElement('a');a.href=canvas.toDataURL('image/png');a.download='urbanpulse-map.png';a.click();
   }catch(e){setStatus('Map image export failed: '+e.message)}}}>Export map PNG</button></div>
  <div className={'gis-stage '+(managerOpen?'has-layer-panel ':'')+((contextError||status||demoError)?'has-notice':'')}>
   <MapCanvas {...shared} year={year} onReady={ready} onMove={loadContext} onInspect={inspect} onStatus={setStatus} onPointer={onPointer}/>
   {comparison&&mapInstance&&<div className="gis-before" style={{clipPath:`inset(0 ${100-split}% 0 0)`}}><MapCanvas {...shared} year={beforeYear} referenceMap={mapInstance}/></div>}
   <div className="map-caption"><DataBadge status={activeStatus}/><strong>{place.name}</strong><span>{mode==='demo'?'Controlled simulation':mode==='predicted'?'Model output':mode==='observed'?'Acquired products':'Geographic exploration'}</span></div>
   {managerOpen&&<MapLayerPanel {...{themes,layer,year,mode,catalog,layerSettings,setLayerOption,activate,visibility,setVisibility,contextOpacity,setContextOpacity,context,query,setQuery,search,results,searchError}} syntheticDataset={demoDataset} onClose={()=>setManagerOpen(false)} onResult={r=>{map.current?.flyTo({center:r.center,zoom:16,duration:700});setResults([])}}/>}
   {currentSelection&&!managerOpen&&<MapInspector {...{mode,context,themes,year}} selected={currentSelection} onClose={()=>{sampleRequest.current?.abort();setSelected(null)}}/>}
   {!managerOpen&&['observed','predicted'].includes(mode)&&!dataset&&<div className="map-availability"><Info size={15}/><div><strong>{mode==='predicted'?'No validated prediction':'No observation'} for this layer</strong><span>{place.name} · {theme.label}. {mode==='predicted'?'A trained and validated model with valid inputs is required.':'A sourced acquisition or derived product is required.'}</span></div><button onClick={()=>setManagerOpen(true)}>Sources</button></div>}
   {mode==='demo'&&<div className="map-synthetic-label">SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS · {year}</div>}
   {legendVisible&&!currentSelection&&!managerOpen&&mode!=='context'&&legendDataset&&<div className="gis-legend"><MapLegend theme={theme} dataset={legendDataset} synthetic={mode==='demo'}/></div>}
   {!managerOpen&&mode==='predicted'&&dataset&&<div className="map-model-note"><strong>Prediction · {dataset.model_id||dataset.model_version}</strong><span>{dataset.prediction_period||periodLabel(dataset)} · {dataset.method}</span></div>}
   {comparison&&<><div className="gis-split-line" style={{left:split+'%'}}><ArrowLeftRight size={15}/></div><span className="gis-compare-label before">{mode==='demo'?'Synthetic '+beforeYear:periodLabel(beforeDataset)}<small>{mode==='demo'?'Controlled simulation':beforeDataset?.origin}</small></span><span className="gis-compare-label after">{mode==='demo'?'Synthetic '+year:periodLabel(dataset)}<small>Shared display scale · {mode==='demo'?'simulation':dataset?.status}</small></span></>}
   {(contextError||status||demoError)&&<MapNotice error={contextError||{message:status||demoError}} additional={(contextError?[status,demoError]:status?[demoError]:[]).filter(Boolean).map(message=>({message}))} onRetry={contextError?()=>{contextLoader.reset();if(map.current)loadContext(map.current)}:undefined} onDismiss={()=>{setContextError(null);setStatus('');setDemoError('')}}/>}
  </div>
  <div className="gis-timebar"><div className="timebar-label"><span className="timeline-dot"/>{mode==='demo'?'LABORATORY YEARS':mode==='predicted'?'PREDICTION PERIODS':mode==='observed'?'ACQUISITION DATES':'GEOGRAPHIC EXPLORER'}</div>
   {periods.length>0&&mode!=='context'?<><button className="time-play" aria-label={playing?'Pause acquisition playback':'Play acquisition periods'} onClick={()=>setPlaying(!playing)}>{playing?<Pause size={13}/>:<Play size={13}/>}</button><div className="gis-periods">{periods.map(y=><button key={y} className={year===y?'current':''} onClick={()=>{setYear(y);setPlaying(false)}}>{mode==='demo'?y:periodLabel(datasetForMode(theme,y,mode))}</button>)}</div><button className={comparison?'selected':''} disabled={!canCompare} title={canCompare?'Compare compatible products on a shared scale':'Two products with compatible status, units and grids are required'} onClick={()=>{setComparison(!comparison);setPlaying(false)}}><ArrowLeftRight size={14}/>Compare</button></>:<span className="no-periods">{mode==='context'?'Explore the basemap. Local features depend on a connected OSM snapshot.':'No validated periods available for this mode.'}</span>}
  </div>
  {comparison&&<div className="gis-comparison-controls"><label>Before<select aria-label="Before acquisition year" value={beforeYear} onChange={e=>setBeforeYear(+e.target.value)}>{compatiblePeriods.map(y=><option key={y} value={y}>{mode==='demo'?y:periodLabel(datasetForMode(theme,y,mode))}</option>)}</select></label><label>Swipe<input aria-label="Before after comparison divider" type="range" min="5" max="95" value={split} onChange={e=>setSplit(+e.target.value)}/></label><span>Synchronized cameras · shared scale</span></div>}
  <div className="gis-statusbar"><span>{busy?'Loading viewport…':geographicCount?geographicCount.toLocaleString()+' local OSM features':'External basemap · local OSM '+(place.study_area_id?'unavailable':'not registered')}{context.metadata?.truncated?' · zoom for detail':''}</span><span>{pointer.map(v=>v.toFixed(4)).join(', ')} · EPSG:4326</span></div>
 </section>;
}
