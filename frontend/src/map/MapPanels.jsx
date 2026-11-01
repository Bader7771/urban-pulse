import {Info,Layers,X,Eye,EyeOff,Search,MapPin,ArrowUpRight,ArrowUp,ArrowDown} from 'lucide-react';
import {DataBadge} from '../components/UI.jsx';
import {datasetForMode,themeDataset,displayValue,indicatorDisplay,layerStatus,ndviInterpretation,periodLabel} from './catalog.js';

export const CONTEXT_GROUPS=[
 {id:'buildings',label:'Urban buildings',kinds:['building']},
 {id:'roads',label:'Roads & streets',kinds:['road']},
 {id:'landcover',label:'Land use, green space & water',kinds:['landcover','waterway']},
 {id:'pois',label:'Points of interest',kinds:['poi']},
 {id:'boundary',label:'Mapped boundaries',kinds:['boundary']},
];

export function MapLegend({theme,dataset,synthetic=false,compact=false}){
 if(!dataset)return null;
 const limits=dataset.range||theme.range,colors=dataset.colors||theme.colors;
 const display=n=>indicatorDisplay(theme.id,n,dataset.unit||theme.unit);
 const unit=display(null).unit;
 const actual=dataset.data_range||(Number.isFinite(dataset.quality?.minimum)&&Number.isFinite(dataset.quality?.maximum)?[dataset.quality.minimum,dataset.quality.maximum]:null);
 return <div className={'layer-legend scientific-legend '+(compact?'compact':'')}>
  <div className="legend-title"><strong>{theme.label}</strong><span>{unit}</span></div>
  {dataset.legend?<div className="category-legend">{dataset.legend.map(item=><span key={item.value}><i style={{background:item.color}}/>{item.label}</span>)}</div>:<>
   <div className="legend-ramp" style={{background:`linear-gradient(90deg,${colors.join(',')})`}}/>
   <div className="legend-labels">{[0,.25,.5,.75,1].map(t=><span key={t}>{display(limits[0]+(limits[1]-limits[0])*t).value.toFixed(1)}</span>)}</div>
   <div className="legend-scale-caption"><span>Lower</span><span>Higher · {unit}</span></div>
  </>}
  {!compact&&<>
   <div className="legend-provenance"><DataBadge status={synthetic?'synthetic':layerStatus(dataset)}/><span>{synthetic?`Laboratory year ${dataset.year}`:periodLabel(dataset)}</span></div>
   <p className="legend-source">{dataset.origin}</p>
   {actual&&<p className="legend-statistics">{synthetic?'Synthetic samples':'Valid data'}: {display(actual[0]).value.toFixed(1)}–{display(actual[1]).value.toFixed(1)} {unit}</p>}
   <small>{dataset.display_range_method||'Catalog display scale; endpoints do not imply data extrema.'}</small>
   {synthetic?<strong className="scientific-warning">SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS</strong>:<small>NoData is transparent · nearest-neighbor display</small>}
  </>}
 </div>;
}

export function MapLayerPanel({themes,layer,year,mode,catalog,syntheticDataset,layerSettings,setLayerOption,activate,onClose,visibility,setVisibility,contextOpacity,setContextOpacity,context,query,setQuery,search,results,onResult,searchError}){
 const counts=catalog?.geography?.feature_counts||context.features.reduce((a,f)=>{a[f.properties.kind]=(a[f.properties.kind]||0)+1;return a},{});
 return <aside className="gis-manager" aria-label="Map layers">
  <div className="gis-panel-heading"><span><Layers size={16}/>Layers & sources</span><button aria-label="Close layers" onClick={onClose}><X size={15}/></button></div>
  <div className="gis-manager-content">{mode!=='context'&&<><div className="gis-label">ENVIRONMENTAL PRODUCTS <span>{mode==='demo'?'LABORATORY':mode==='predicted'?'PREDICTIVE':'OBSERVATIONS'}</span></div>
   {themes.map((t,index)=>{
    if(mode==='demo'&&!['lst','ndvi','ndbi','risk','population'].includes(t.id))return null;
    if(mode==='predicted'&&t.id!=='predictions'&&!Object.values(t.dataset?.periods||{}).some(d=>d.declared_status==='predicted'||d.status==='predicted'))return null;
    const synthetic=mode==='demo'&&['lst','ndvi','ndbi','risk','population'].includes(t.id)&&!!catalog?.demo_years?.length;
    const d=synthetic?(index===layer?syntheticDataset:null):datasetForMode(t,year,mode==='context'?'observed':mode);
    const available=synthetic||!!d,active=index===layer,state=layerSettings[t.id]||{visible:false,opacity:.65};
    return <div className={'gis-layer '+(active?'active':'')} key={t.id}>
     <div className="gis-layer-row"><button className="gis-layer-name" onClick={()=>activate(index)}><i className="layer-swatch" style={{background:(d?.colors||t.colors).at(-2)}}/><span>{t.label}<small>{synthetic?'Synthetic laboratory':d?`${periodLabel(d)} · ${d.origin}`:'Unavailable in this mode / period'}</small></span></button>
      <button aria-label={`${state.visible?'Hide':'Show'} ${t.label}`} aria-pressed={state.visible&&available} disabled={!available||mode==='context'} onClick={()=>setLayerOption(t.id,{visible:!state.visible})}>{state.visible&&available?<Eye size={14}/>:<EyeOff size={14}/>}</button></div>
     {active&&<div className="gis-layer-details"><DataBadge status={synthetic?'synthetic':layerStatus(d)}/>{available&&<label>Opacity <output>{Math.round(state.opacity*100)}%</output><input aria-label={t.label+' opacity'} type="range" min="0" max="1" step=".05" value={state.opacity} onChange={e=>setLayerOption(t.id,{opacity:+e.target.value})}/></label>}
      {available&&mode!=='demo'&&<div className="layer-order"><span>Stack level {state.order??0}</span><button aria-label={'Raise '+t.label} onClick={()=>setLayerOption(t.id,{order:(state.order??0)+1})}><ArrowUp size={12}/></button><button aria-label={'Lower '+t.label} onClick={()=>setLayerOption(t.id,{order:(state.order??0)-1})}><ArrowDown size={12}/></button></div>}<MapLegend theme={t} dataset={d} synthetic={synthetic} compact/>
      <details><summary>Source & method</summary><p>{d?.origin||'No validated product connected for this mode and period.'}</p><p>{d?.method}</p>{d?.errors?.length>0&&<p>{d.errors.join(' · ')}</p>}{d&&<dl><dt>Units</dt><dd>{indicatorDisplay(t.id,null,d.unit).unit}</dd><dt>Grid</dt><dd>{d.resolution?d.resolution.join(' × ')+' '+(d.resolution_unit||'grid units'):'No sensor grid'}</dd><dt>Attribution</dt><dd>{d.attribution||'Synthetic generating process'}</dd></dl>}</details>
     </div>}
    </div>;
   })}
   </>}<div className="gis-label">GEOGRAPHIC CONTEXT</div>
   {CONTEXT_GROUPS.map(group=>{const count=group.kinds.reduce((n,kind)=>n+(counts[kind]||0),0),available=count>0;return <div className="context-layer" key={group.id}>
    <label className="gis-context-toggle"><input type="checkbox" checked={visibility[group.id]!==false&&available} disabled={!available} onChange={()=>setVisibility(v=>({...v,[group.id]:v[group.id]===false}))}/><span>{group.label}<small>{available?`${count.toLocaleString()} mapped features`:'No features loaded'}</small></span></label>
    {available&&<label className="context-opacity">Opacity <input aria-label={group.label+' opacity'} type="range" min="0" max="1" step=".05" value={contextOpacity[group.id]??.65} onChange={e=>setContextOpacity(v=>({...v,[group.id]:+e.target.value}))}/><output>{Math.round((contextOpacity[group.id]??.65)*100)}%</output></label>}
   </div>})}
   <p className="gis-context-note">OpenStreetMap contributors · mapped attributes only. Heights are never inferred.</p>
   <form className="gis-feature-search" onSubmit={search}><input aria-label="Find a mapped feature or coordinates" placeholder="Feature name or lon, lat" value={query} onChange={e=>setQuery(e.target.value)}/><button type="submit" aria-label="Search local geographic features"><Search size={14}/></button></form>
   {searchError&&<p className="gis-context-note" role="status">{searchError}</p>}{results.map(r=><button className="gis-local-result" key={r.id} onClick={()=>onResult(r)}><MapPin size={12}/>{r.name}</button>)}
  </div>
 </aside>;
}

export function MapInspector({selected,mode,context,themes,year,onClose}){
 const d=selected.dataset,active=selected.theme,raw=selected.metrics[active?.id],display=indicatorDisplay(active?.id,raw,d?.unit||active?.unit);
 const rows=[['Source',d?.origin||selected.source],['Satellite / sensor',[d?.satellite,d?.sensor].filter(Boolean).join(' · ')||null],['Acquisition',d?.acquired_at],['Reference period',d?.reference_year],['Prediction period',d?.prediction_period],['Model',d?.model_id||d?.model_version],['Pixel grid',d?.resolution?d.resolution.join(' × ')+' '+(d.resolution_unit||'grid units'):null],['Coordinates',selected.coordinates.map(v=>v.toFixed(5)).join(', ')],['CRS',d?.crs||'EPSG:4326 (map)'],['Geometry',selected.geometryType],['Feature ID',selected.id],['OSM snapshot',selected.kind!=='map-location'?context.metadata?.osm_base_timestamp:null]];
 return <aside className="gis-inspector" aria-label="Location inspection"><div className="gis-panel-heading"><span><MapPin size={15}/>Location insight</span><button aria-label="Close location inspector" onClick={onClose}><X size={15}/></button></div>
  <div className="gis-inspector-body"><div className="inspector-kicker">{selected.kind||'Geographic feature'}</div><h3>{selected.name||selected.tags?.['name:en']||'Selected location'}</h3><p className="inspector-coordinates">{selected.coordinates.map(v=>v.toFixed(5)).join(', ')} · WGS84</p>
   <DataBadge status={mode==='demo'?'synthetic':d?layerStatus(d):'context'}/>
   {d&&<div className="pixel-reading"><span>{active.label}</span><strong>{selected.loading?'Reading…':displayValue(display.value,display.unit)}</strong><small>{mode==='demo'?'Synthetic display-grid cell':selected.reason||(d.type==='geojson'?'Source feature value':'Source pixel · masked values stay unavailable')}</small>{active.id==='ndvi'&&Number.isFinite(raw)&&<p>{ndviInterpretation(raw)}</p>}</div>}
   {selected.loading&&<p role="status">Reading compatible source pixels…</p>}
   {Object.keys(selected.metrics).length>1&&<div className="inspector-group"><h4>COMPATIBLE PRODUCT VALUES</h4><dl>{Object.entries(selected.metrics).map(([id,value])=>{const t=themes.find(t=>t.id===id),meta=mode==='demo'?t:themeDataset(t,year),metric=indicatorDisplay(id,value,meta?.unit);return <div key={id}><dt>{t?.label||id}</dt><dd>{displayValue(metric.value,metric.unit)}</dd></div>})}</dl></div>}
   {['hotspot','coolspot'].includes(selected.kind)&&<div className="cluster-statistics"><strong>{selected.kind} · {selected.id}</strong><p>Mean {selected.lst?.toFixed(2)} °C · Min {selected.minimum?.toFixed(2)} · Max {selected.maximum?.toFixed(2)}</p><p>Deviation {selected.deviation?.toFixed(2)} °C · {selected.cell_count} connected cells · {(selected.area_m2/1e6).toFixed(3)} km²</p><p>{selected.method}</p></div>}
   {selected.kind==='building'&&<div className="inspector-group"><h4>MAPPED BUILDING</h4><dl>{[['Building type',selected.tags?.building],['Mapped height',Number.isFinite(selected.height_m)?selected.height_m+' m':null],['Height source',selected.height_source],['Levels',selected.tags?.['building:levels']]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value??'Unavailable'}</dd></div>)}</dl></div>}
   <div className="inspector-group"><h4>SOURCE & PROVENANCE</h4><dl>{rows.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value??'Unavailable'}</dd></div>)}</dl><p>{d?.method}</p>{selected.reason&&<p>{selected.reason}</p>}</div>
   {d?.quality&&<details><summary>Source data quality</summary><pre>{JSON.stringify(d.quality,null,2)}</pre></details>}
   {d?.input_features&&<details><summary>Model inputs & validation</summary><p>{d.input_features.join(', ')}</p><pre>{JSON.stringify(d.validation,null,2)}</pre></details>}
   {d?.evaluation_metrics&&<details><summary>Model evaluation</summary><pre>{JSON.stringify(d.evaluation_metrics,null,2)}</pre></details>}
   {selected.tags&&<details><summary>Original OSM attributes</summary><dl className="source-tags">{Object.entries(selected.tags).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl></details>}
   {mode==='demo'&&<p className="scientific-warning">SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS</p>}
  </div>
 </aside>;
}

export function MapNotice({error,additional=[],onRetry,onDismiss}){
 const missing=error?.data?.metadata?.reason==='snapshot_missing';
 return <div className="map-provider-message compact-notice" role="status"><Info size={15}/><div><strong>{missing?'Local geographic features unavailable':'Map resource needs attention'}</strong><p>{missing?'No OpenStreetMap snapshot is connected for this city. The basemap remains available.':error?.message||String(error)}</p><details><summary>Request details{additional.length?' · '+additional.length+' additional issue(s)':''} <ArrowUpRight size={10}/></summary>{[error,...additional].map((item,index)=><p key={index}>{item?.message||String(item)}</p>)}</details></div><div className="notice-actions">{onRetry&&<button onClick={onRetry}>Retry</button>}<button aria-label="Dismiss map notification" onClick={onDismiss}><X size={13}/></button></div></div>;
}
