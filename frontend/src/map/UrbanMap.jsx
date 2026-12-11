import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeftRight,Brain,Compass as ExplorerIcon,FlaskConical,Info,Pause,Play,Satellite} from 'lucide-react';
import {AtlasMap,MapErrorBoundary} from './AtlasMap.jsx';
import {AtlasLegend,ExplorerPanel,Inspector,LabPanel,ObservationPanel,PredictionPanel,ToolBar,ViewControls} from './AtlasPanels.jsx';
import {MapNotice} from './MapPanels.jsx';
import {BASEMAPS,boundsOf} from './mapStyle.js';
import {LAB_DEFAULTS,LAB_THEMES,MODES,PRODUCT_GROUPS,SYNTHETIC_NOTICE,dateLabel,fmt,kelvinToC,periodsOf} from './atlasConfig.js';
import {measurementSummary} from './measurements.js';
import {cameraFor} from './catalog.js';
import {DataBadge} from '../components/UI.jsx';
import {api} from '../lib/api.js';
import './map.css';
import './atlas.css';

const SUPPORTED=['meknes','fes'];
const MODE_ICONS={explorer:ExplorerIcon,observed:Satellite,predicted:Brain,lab:FlaskConical};
const LEGACY_MODES={context:'explorer',demo:'lab'};

export default function UrbanMap({city,place,catalogOverride:catalog,onViewChange,defaults,initialState,onRefreshCatalog}){
 const supported=SUPPORTED.includes(city);
 const host=useRef(null),inspectRequest=useRef(null);
 const initialMode=LEGACY_MODES[initialState?.mode]||initialState?.mode;
 const [mode,setMode]=useState(MODES.some(m=>m.id===initialMode)?initialMode:'explorer');
 const [basemap,setBasemap]=useState(defaults?.basemap||'light');
 const [view3d,setView3d]=useState({enabled:!!defaults?.is3d,terrain:true,exaggeration:1.5,hillshade:false,buildings:'mapped'});
 const [map,setMap]=useState(null),[camera,setCamera]=useState(()=>({...cameraFor(place,city),pitch:defaults?.is3d?55:0,bearing:0}));
 const initialCamera=useRef(camera);
 const [osmVisibility,setOsmVisibility]=useState({landcover:true,water:true,roads:true,buildings:true,pois:true,boundary:true});
 const [dimOutside,setDimOutside]=useState(true),[boundary,setBoundary]=useState(null);
 const [stats,setStats]=useState(null),[statsError,setStatsError]=useState(''),[results,setResults]=useState([]),[searchError,setSearchError]=useState('');
 const [obsTheme,setObsTheme]=useState('lst'),[obsYear,setObsYear]=useState(null),[display,setDisplay]=useState({opacity:.82,smooth:false});
 const [analysis,setAnalysis]=useState(null),[analysisError,setAnalysisError]=useState('');
 const [hotspot,setHotspot]=useState({enabled:false,method:'gistar',radius:150,z:1.96}),[hotspotData,setHotspotData]=useState(null),[hotspotError,setHotspotError]=useState('');
 const [compare,setCompare]=useState({enabled:false,year:null,split:50}),[playing,setPlaying]=useState(false);
 const [model,setModel]=useState(null),[modelError,setModelError]=useState(''),[training,setTraining]=useState(false),[modelLayer,setModelLayer]=useState('predictions'),[modelDisplay,setModelDisplay]=useState({opacity:.85});
 const [lab,setLab]=useState(LAB_DEFAULTS),[committedLab,setCommittedLab]=useState(LAB_DEFAULTS),[labTheme,setLabTheme]=useState('lst'),[labYear,setLabYear]=useState(2025),[labClusters,setLabClusters]=useState(false);
 const [labMeta,setLabMeta]=useState(null),[labError,setLabError]=useState(''),[labClusterData,setLabClusterData]=useState(null);
 const [tool,setTool]=useState('identify'),[measurement,setMeasurement]=useState([]),[legend,setLegend]=useState(true);
 const [selection,setSelection]=useState(null),[pointer,setPointer]=useState(null),[notices,setNotices]=useState([]);
 const notify=useCallback(message=>setNotices(list=>list.includes(message)?list:[...list.slice(-2),message]),[]);

 const themes=catalog?.layers||[];
 const themeById=useMemo(()=>Object.fromEntries(themes.map(t=>[t.id,t])),[themes]);
 const obsPeriods=periodsOf(themeById[obsTheme]);
 const year=obsPeriods.some(p=>p.year===obsYear)?obsYear:obsPeriods.at(-1)?.year;
 const obsDataset=obsPeriods.find(p=>p.year===year)?.dataset||null;
 const modelPeriods=periodsOf(themeById[modelLayer]);
 const modelDataset=model?.trained?modelPeriods.at(-1)?.dataset||null:null;
 const labQuery=useMemo(()=>new URLSearchParams(committedLab).toString(),[committedLab]);
 useEffect(()=>{const t=setTimeout(()=>setCommittedLab(lab),300);return()=>clearTimeout(t)},[lab]);

 // Report state to the application header.
 const status=mode==='lab'?'synthetic':mode==='predicted'?(modelDataset?'predicted':'unavailable'):mode==='observed'?(obsDataset?.status||'unavailable'):'context';
 useEffect(()=>{onViewChange?.({placeId:place.id,mode,status,acquiredAt:mode==='observed'?obsDataset?.acquired_at:null,basemap,is3d:view3d.enabled})},[place.id,mode,status,obsDataset?.acquired_at,basemap,view3d.enabled,onViewChange]);

 // Municipal boundary.
 useEffect(()=>{if(!supported){setBoundary(null);return}const c=new AbortController();api('geo/boundary?city='+city,{signal:c.signal}).then(setBoundary).catch(e=>{if(e.name!=='AbortError')notify('Boundary: '+e.message)});return()=>c.abort()},[city,supported,notify]);

 // Explorer viewport statistics (debounced on camera changes).
 const bbox=useMemo(()=>{if(!map)return null;const b=map.getBounds();return [b.getWest(),b.getSouth(),b.getEast(),b.getNorth()].map(v=>v.toFixed(5)).join(',')},[map,camera]);
 useEffect(()=>{
  if(mode!=='explorer'||!supported||!bbox)return;
  const c=new AbortController();const t=setTimeout(()=>api('geo/stats?'+new URLSearchParams({city,bbox}),{signal:c.signal}).then(s=>{setStats(s);setStatsError('')}).catch(e=>{if(e.name!=='AbortError')setStatsError(e.message)}),350);
  return()=>{clearTimeout(t);c.abort()};
 },[mode,city,bbox,supported]);

 // Observation statistics + hotspot analysis.
 useEffect(()=>{
  setAnalysis(null);setAnalysisError('');
  if(mode!=='observed'||!obsDataset||obsDataset.legend)return;
  const c=new AbortController();
  api(`geo/analysis/${obsTheme}/${year}?`+new URLSearchParams({city,mode:'observed'}),{signal:c.signal}).then(setAnalysis).catch(e=>{if(e.name!=='AbortError')setAnalysisError(e.message)});
  return()=>c.abort();
 },[mode,obsTheme,year,city,obsDataset]);
 useEffect(()=>{
  setHotspotData(null);setHotspotError('');
  if(mode!=='observed'||obsTheme!=='lst'||!hotspot.enabled||!obsDataset)return;
  const c=new AbortController();
  api(`geo/analysis/lst/${year}?`+new URLSearchParams({city,mode:'observed',clusters:true,method:hotspot.method,radius_m:hotspot.radius,z:hotspot.z}),{signal:c.signal}).then(setHotspotData).catch(e=>{if(e.name!=='AbortError')setHotspotError(e.message)});
  return()=>c.abort();
 },[mode,obsTheme,year,city,hotspot,obsDataset]);

 // Timeline playback through acquisitions.
 useEffect(()=>{if(!playing||obsPeriods.length<2)return;const id=setInterval(()=>setObsYear(y=>{const i=obsPeriods.findIndex(p=>p.year===(y??year));return obsPeriods[(i+1)%obsPeriods.length].year}),2200);return()=>clearInterval(id)},[playing,obsPeriods,year]);

 // Model registry (Predictive Analysis).
 const loadModel=useCallback(signal=>api('models/lst?city='+city,{signal}).then(m=>{setModel(m);setModelError('');return m}).catch(e=>{if(e.name!=='AbortError')setModelError(e.message)}),[city]);
 useEffect(()=>{if(mode!=='predicted'||!supported)return;const c=new AbortController();loadModel(c.signal);return()=>c.abort()},[mode,supported,loadModel]);
 useEffect(()=>{
  if(model?.job?.status!=='running')return;
  const id=setInterval(async()=>{const m=await loadModel();if(m?.job?.status!=='running'){clearInterval(id);setTraining(false);onRefreshCatalog?.()}},2500);
  return()=>clearInterval(id);
 },[model?.job?.status,loadModel,onRefreshCatalog]);
 async function train(){setTraining(true);setModelError('');try{await api('models/lst/train?city='+city,{method:'POST'});await loadModel()}catch(e){setModelError(e.message);setTraining(false)}}

 // Synthetic laboratory.
 useEffect(()=>{
  setLabError('');if(mode!=='lab'||!supported)return;
  const c=new AbortController();
  api('geo/lab/metadata?'+new URLSearchParams({city,year:labYear,theme:labTheme,...committedLab}),{signal:c.signal}).then(m=>setLabMeta({...m,theme:labTheme})).catch(e=>{if(e.name!=='AbortError')setLabError(e.message)});
  return()=>c.abort();
 },[mode,city,labYear,labTheme,committedLab,supported]);
 useEffect(()=>{
  setLabClusterData(null);if(mode!=='lab'||!labClusters||!supported)return;
  const c=new AbortController();
  api('geo/lab/clusters?'+new URLSearchParams({city,year:labYear,...committedLab}),{signal:c.signal}).then(setLabClusterData).catch(e=>{if(e.name!=='AbortError')setLabError(e.message)});
  return()=>c.abort();
 },[mode,city,labYear,committedLab,labClusters,supported]);

 // What the map draws in each mode.
 const rasters=useMemo(()=>{
  if(mode==='observed'&&obsDataset?.tiles)return [{id:'obs',tiles:obsDataset.tiles,bounds:obsDataset.bounds,opacity:display.opacity,smooth:display.smooth&&!obsDataset.legend,attribution:obsDataset.attribution,maxzoom:obsTheme==='s2_ndvi'||obsTheme==='landcover'?16:15}];
  if(mode==='predicted'&&modelDataset?.tiles)return [{id:'model',tiles:modelDataset.tiles,bounds:modelDataset.bounds,opacity:modelDisplay.opacity,attribution:'Model estimate (UrbanPulse)',maxzoom:15}];
  if(mode==='lab'&&labMeta)return [{id:'lab',tiles:['/api/geo/lab/tiles/'+labTheme+'/'+labYear+'/{z}/{x}/{y}.png?'+new URLSearchParams({city,...committedLab})],bounds:labMeta.bounds,opacity:.82,attribution:'Synthetic laboratory · not observations',maxzoom:17}];
  return [];
 },[mode,obsDataset,obsTheme,display,modelDataset,modelDisplay,labMeta,labTheme,labYear,committedLab,city]);
 const beforePeriods=obsPeriods.filter(p=>p.year!==year);
 const beforeYear=beforePeriods.some(p=>p.year===compare.year)?compare.year:beforePeriods[0]?.year;
 const beforeDataset=obsPeriods.find(p=>p.year===beforeYear)?.dataset;
 const comparing=mode==='observed'&&compare.enabled&&!!beforeDataset;
 const shared=comparing&&!obsDataset?.legend?[Math.min(obsDataset.range[0],beforeDataset.range[0]),Math.max(obsDataset.range[1],beforeDataset.range[1])]:null;
 const withRange=(tiles,range)=>range?tiles.map(t=>t+(t.includes('?')?'&':'?')+`display_min=${range[0]}&display_max=${range[1]}`):tiles;
 const shownRasters=comparing?rasters.map(r=>({...r,tiles:withRange(r.tiles,shared)})):rasters;
 const beforeRasters=comparing?[{id:'obs',tiles:withRange(beforeDataset.tiles,shared),bounds:beforeDataset.bounds,opacity:display.opacity,smooth:display.smooth,attribution:beforeDataset.attribution}]:[];
 // Clusters belong to one acquisition, so they are hidden while two dates are swiped.
 const hotspots=mode==='observed'&&hotspot.enabled&&!comparing?hotspotData:mode==='lab'&&labClusters?labClusterData:null;

 // Camera / 3D.
 const previous3d=useRef(view3d.enabled);
 useEffect(()=>{if(!map||previous3d.current===view3d.enabled)return;previous3d.current=view3d.enabled;map.easeTo({pitch:view3d.enabled?58:0,bearing:view3d.enabled?-18:0,duration:900})},[map,view3d.enabled]);
 const fitCity=useCallback(()=>{const b=boundsOf(boundary);if(map&&b)map.fitBounds(b,{padding:60,pitch:view3d.enabled?58:0,bearing:view3d.enabled?-18:0,duration:1000});else map?.flyTo({...cameraFor(place,city),duration:900})},[map,boundary,view3d.enabled,place,city]);
 const fitted=useRef(false);
 useEffect(()=>{if(map&&boundary&&!fitted.current&&!initialState?.camera){fitted.current=true;const b=boundsOf(boundary);if(b)map.fitBounds(b,{padding:50,duration:0,pitch:view3d.enabled?58:0})}},[map,boundary]);
 const onMove=useCallback(m=>{const c=m.getCenter();setCamera({center:[c.lng,c.lat],zoom:m.getZoom(),pitch:m.getPitch(),bearing:m.getBearing()})},[]);

 function switchMode(next){setMode(next);setSelection(null);setTool('identify');setMeasurement([]);setCompare(c=>({...c,enabled:false}));setPlaying(false);inspectRequest.current?.abort()}

 // Inspection.
 const inspect=useCallback(async({features,lngLat})=>{
  inspectRequest.current?.abort();const controller=new AbortController();inspectRequest.current=controller;const signal=controller.signal;
  const lon=lngLat.lng,lat=lngLat.lat;
  const hot=features.find(f=>f.source==='up-hotspots');
  const rank={building:0,poi:1,road:2,waterway:3,landcover:4,boundary:5};
  const osm=features.filter(f=>f.source==='up-osm'&&f.properties?.id).sort((a,b)=>(rank[a.sourceLayer]??9)-(rank[b.sourceLayer]??9))[0];
  const base={lngLat,loading:true,title:mode==='explorer'?'Feature inspection':mode==='observed'?'Pixel inspection':mode==='predicted'?'Model inspection':'Synthetic cell',selectedId:osm?.properties?.id};
  setSelection(base);
  const tasks=[];
  if(supported)tasks.push(api('geo/terrain/sample?'+new URLSearchParams({lon,lat}),{signal}).then(r=>({elevation:r.elevation_m})).catch(()=>({})));
  if(hot)tasks.push(Promise.resolve({hotspot:hot.properties,title:'Cluster inspection'}));
  if(osm&&(mode==='explorer'||!hot))tasks.push(api('geo/feature?'+new URLSearchParams({city,id:osm.properties.id}),{signal}).then(f=>({feature:f})).catch(e=>({error:e.message})));
  if(mode==='observed'&&supported){
   const wanted=PRODUCT_GROUPS.flatMap(g=>g.themes).map(id=>{const ps=periodsOf(themeById[id]);const p=ps.find(x=>x.year===year)||ps.at(-1);return p&&{id,year:p.year,dataset:p.dataset}}).filter(Boolean);
   tasks.push(Promise.all(wanted.map(w=>api('geo/sample?'+new URLSearchParams({city,theme:w.id,year:w.year,lon,lat}),{signal}).then(r=>({...w,r})).catch(e=>({...w,error:e.message})))).then(list=>({pixels:list.map(({id,year:y,dataset,r,error})=>({id,label:themeById[id]?.label||id,date:dateLabel(dataset),
    value:error?'error':r.value==null?(r.reason||'no data'):id==='lst'?fmt(kelvinToC(r.value),1,'°C'):id==='landcover'?(r.class_label||r.value):id==='population'?`${fmt(r.value,0,'people/km²')} · ${fmt(r.people_in_cell,1)} people in cell`:fmt(r.value,3)}))})));
  }
  if(mode==='predicted'&&model?.trained){
   tasks.push(api('models/lst/sample?'+new URLSearchParams({city,lon,lat}),{signal}).then(r=>({prediction:r})).catch(e=>({error:e.message})));
   tasks.push(api('models/lst/explain?'+new URLSearchParams({city,lon,lat}),{signal}).then(r=>({explanation:r})).catch(e=>({error:e.message})));
  }
  if(mode==='lab'&&supported){
   tasks.push(Promise.all(LAB_THEMES.map(([id,label])=>api('geo/lab/sample?'+new URLSearchParams({city,theme:id,year:labYear,...committedLab,lon,lat}),{signal}).then(r=>({id,label,date:'synthetic '+labYear,value:r.value==null?r.reason:fmt(r.value,2,r.unit)})))).then(pixels=>({pixels})));
  }
  const parts=await Promise.all(tasks);
  if(signal.aborted)return;
  setSelection(Object.assign({...base,loading:false},...parts));
 },[mode,city,supported,themeById,year,model?.trained,labYear,committedLab]);

 async function search(query){
  setSearchError('');setResults([]);
  if(query.trim().length<2){setSearchError('Type at least two characters.');return}
  try{const r=await api('geo/search?'+new URLSearchParams({city,q:query}));setResults(r);if(!r.length)setSearchError('No named feature matches in the local OSM snapshot.')}catch(e){setSearchError(e.message)}
 }
 function goToResult(r){
  const [w,s,e,n]=r.bbox;
  if(e-w>1e-5||n-s>1e-5)map?.fitBounds([[w,s],[e,n]],{padding:120,maxZoom:17.5,duration:900});else map?.flyTo({center:r.center,zoom:17,duration:900});
  setResults([]);inspect({features:[{source:'up-osm',properties:{id:r.id}}],lngLat:{lng:r.center[0],lat:r.center[1]}});
 }
 function exportPng(){
  try{
   const source=map.getCanvas(),canvas=document.createElement('canvas');canvas.width=source.width;canvas.height=source.height+64;
   const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,64);ctx.drawImage(source,0,64);
   const m=MODES.find(x=>x.id===mode);const label=mode==='lab'?SYNTHETIC_NOTICE:m.title+' · '+(mode==='observed'?(themeById[obsTheme]?.label+' · '+dateLabel(obsDataset)):mode==='predicted'?(modelDataset?.origin||'no model'):'OpenStreetMap snapshot');
   ctx.fillStyle='#1d2a33';ctx.font='600 15px sans-serif';ctx.fillText(place.name+' — '+label,14,26,canvas.width-28);
   ctx.font='11px sans-serif';ctx.fillStyle='#55626b';ctx.fillText((mode==='observed'?obsDataset?.attribution:mode==='predicted'?'Model estimate; not an observation':'© OpenStreetMap contributors')+' · Basemap © CARTO / OpenStreetMap',14,48,canvas.width-28);
   const a=document.createElement('a');a.href=canvas.toDataURL('image/png');a.download=`urbanpulse-${city}-${mode}.png`;a.click();
  }catch(e){notify('Map export failed: '+e.message)}
 }

 const modeInfo=MODES.find(m=>m.id===mode);
 const legendTheme=mode==='observed'?themeById[obsTheme]:themeById[modelLayer];
 const legendDataset=mode==='observed'?(shared?{...obsDataset,range:shared,display_range_method:'Shared scale of the compared acquisitions'}:obsDataset):modelDataset;
 const terrainAvailable=catalog?.terrain?.status==='available';
 const satellite=catalog?.satellite;

 return <section ref={host} className={'atlas mode-'+mode} aria-label="UrbanPulse environmental atlas">
  <nav className="atlas-modes" aria-label="Map modes">
   {MODES.map(m=>{const Icon=MODE_ICONS[m.id];return <button key={m.id} className={mode===m.id?'active':''} aria-pressed={mode===m.id} disabled={!supported&&m.id!=='explorer'} onClick={()=>switchMode(m.id)}><Icon size={15}/><span>{m.title}</span></button>})}
   <div className="atlas-basemap"><select aria-label="Basemap" value={basemap} onChange={e=>setBasemap(e.target.value)}>{Object.entries(BASEMAPS).map(([id,b])=><option key={id} value={id} disabled={id==='satellite'&&!satellite?.tiles}>{b.label} basemap</option>)}</select></div>
  </nav>
  <div className="atlas-stage">
   <MapErrorBoundary><AtlasMap city={supported?city:null} camera={initialCamera.current} basemap={basemap} satellite={satellite} terrain={catalog?.terrain} view3d={view3d} mode={mode}
    osmVisibility={osmVisibility} boundary={boundary} dimOutside={dimOutside&&mode!=='lab'} rasters={shownRasters} hotspots={hotspots} selectedId={selection?.selectedId}
    measurement={measurement} tool={tool} onReady={setMap} onMove={onMove} onInspect={inspect} onPointer={setPointer} onMeasure={p=>setMeasurement(v=>[...v,p])} onError={notify}/></MapErrorBoundary>
   {comparing&&map&&<div className="atlas-before" style={{clipPath:`inset(0 ${100-compare.split}% 0 0)`}}>
    <AtlasMap city={city} camera={initialCamera.current} basemap={basemap} satellite={satellite} terrain={catalog?.terrain} view3d={view3d} mode={mode} osmVisibility={osmVisibility} boundary={boundary} dimOutside={dimOutside} rasters={beforeRasters} referenceMap={map} interactive={false} onError={notify}/>
   </div>}
   {comparing&&<><div className="atlas-split" style={{left:compare.split+'%'}}><ArrowLeftRight size={14}/></div>
    <span className="atlas-compare-label before">{dateLabel(beforeDataset)}<small>{beforeDataset.satellite||beforeDataset.origin}</small></span><span className="atlas-compare-label after">{dateLabel(obsDataset)}<small>{obsDataset.satellite||obsDataset.origin}</small></span></>}

   <aside className="atlas-panel" aria-label={modeInfo.title}>
    <header><div><strong>{modeInfo.title}</strong><DataBadge status={status}/></div><p>{modeInfo.purpose}</p></header>
    {!supported?<div className="atlas-panel-body"><div className="atlas-unavailable"><strong>No local datasets for {place.name}</strong><span>Only the external basemap is available here. Genuine OSM, Landsat, Sentinel-2, DEM and population data have been acquired for Meknes and Fes.</span></div></div>:
     mode==='explorer'?<ExplorerPanel catalog={catalog} boundary={boundary} visibility={osmVisibility} setVisibility={setOsmVisibility} stats={stats} statsError={statsError} onSearch={search} results={results} onResult={goToResult} searchError={searchError} dimOutside={dimOutside} setDimOutside={setDimOutside}/>:
     mode==='observed'?<ObservationPanel themes={themes} themeId={obsTheme} setThemeId={id=>{setObsTheme(id);setObsYear(null);setCompare(c=>({...c,enabled:false}));setSelection(null)}} year={year} setYear={setObsYear} dataset={obsDataset} analysis={analysis} analysisError={analysisError} display={display} setDisplay={setDisplay} hotspot={hotspot} setHotspot={setHotspot} hotspotData={hotspotData} hotspotError={hotspotError}/>:
     mode==='predicted'?<PredictionPanel model={model} modelError={modelError} onTrain={train} training={training} layerId={modelLayer} setLayerId={setModelLayer} display={modelDisplay} setDisplay={setModelDisplay} themes={themes}/>:
     <LabPanel lab={lab} setLab={setLab} themeId={labTheme} setThemeId={setLabTheme} year={labYear} setYear={setLabYear} clusters={labClusters} setClusters={setLabClusters} metadata={labMeta} error={labError}/>}
   </aside>

   <Inspector selection={selection} mode={mode} onClose={()=>{inspectRequest.current?.abort();setSelection(null)}}/>
   <ViewControls map={map} view3d={view3d} setView3d={setView3d} terrainAvailable={terrainAvailable} camera={camera} onReset={fitCity} showCard={!selection} onFullscreen={()=>{if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});else host.current?.requestFullscreen?.().catch(()=>notify('Fullscreen is unavailable in this browser.'))}}/>
   <ToolBar tool={tool} setTool={t=>{setTool(t);setMeasurement([])}} measurementText={measurementSummary(measurement,tool)} onClear={()=>setMeasurement([])} onExport={exportPng} legend={legend} setLegend={setLegend}/>
   {legend&&!selection&&<AtlasLegend mode={mode} theme={legendTheme} dataset={legendDataset} labMetadata={labMeta} view3d={view3d}/>}
   {mode==='lab'&&<div className="atlas-synthetic-banner">{SYNTHETIC_NOTICE} · {labYear}</div>}
   {mode==='predicted'&&modelDataset&&<div className="atlas-model-banner">MODEL ESTIMATE — {modelDataset.prediction_period} · not an observation</div>}
   {mode==='observed'&&!obsDataset&&supported&&<div className="atlas-floating-note"><Info size={14}/>No validated acquisition for this product.</div>}
   {view3d.enabled&&view3d.terrain&&!terrainAvailable&&<div className="atlas-floating-note"><Info size={14}/>Terrain elevation unavailable — showing the flat map.</div>}
   {notices.length>0&&<MapNotice error={{message:notices.at(-1)}} additional={notices.slice(0,-1).map(message=>({message}))} onDismiss={()=>setNotices([])}/>}
  </div>

  {mode==='observed'&&obsPeriods.length>0&&<div className="atlas-timeline">
   <span className="atlas-timeline-label">ACQUISITIONS</span>
   <button aria-label={playing?'Pause':'Play acquisitions'} disabled={obsPeriods.length<2} onClick={()=>setPlaying(!playing)}>{playing?<Pause size={13}/>:<Play size={13}/>}</button>
   <div className="atlas-periods">{obsPeriods.map(p=><button key={p.year} className={p.year===year?'current':''} onClick={()=>{setObsYear(p.year);setPlaying(false)}}>{dateLabel(p.dataset)}<small>{p.dataset.satellite?.replace('LANDSAT_','Landsat ')||p.dataset.origin?.split(' ')[0]}</small></button>)}</div>
   <button className={comparing?'on':''} disabled={beforePeriods.length===0} onClick={()=>{setCompare(c=>({...c,enabled:!c.enabled}));setPlaying(false)}}><ArrowLeftRight size={13}/>Compare</button>
   {comparing&&<><select aria-label="Before acquisition" value={beforeYear} onChange={e=>setCompare(c=>({...c,year:+e.target.value}))}>{beforePeriods.map(p=><option key={p.year} value={p.year}>{dateLabel(p.dataset)}</option>)}</select>
    <input aria-label="Swipe position" type="range" min="5" max="95" value={compare.split} onChange={e=>setCompare(c=>({...c,split:+e.target.value}))}/></>}
  </div>}
  <div className="atlas-statusbar">
   <span>{pointer?`${pointer.lat.toFixed(5)}, ${pointer.lng.toFixed(5)}`:'—'} · EPSG:4326{pointer?.elevation!=null?` · ${Math.round(pointer.elevation)} m (DEM)`:''}</span>
   <span>z {camera.zoom?.toFixed(1)} · pitch {Math.round(camera.pitch||0)}° · bearing {Math.round(camera.bearing||0)}°{view3d.enabled&&view3d.terrain&&terrainAvailable?` · terrain ×${view3d.exaggeration}`:''}</span>
  </div>
 </section>;
}
