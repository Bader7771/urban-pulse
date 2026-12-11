import {useState} from 'react';
import {Box,Compass,Crosshair,Download,Flame,Layers,Loader2,Maximize2,Minus,Mountain,Plus,RotateCcw,Ruler,Search,Snowflake,X} from 'lucide-react';
import {DataBadge} from '../components/UI.jsx';
import {MapLegend} from './MapPanels.jsx';
import {OSM_GROUPS} from './mapStyle.js';
import {FEATURE_LABELS,LAB_CONTROLS,LAB_DEFAULTS,LAB_THEMES,LAB_YEARS,MODEL_LABELS,MODEL_THEMES,PRODUCT_GROUPS,SYNTHETIC_NOTICE,dateLabel,displayValue,fmt,periodsOf} from './atlasConfig.js';

function Section({title,children,right,open=true}){
 return <details className="atlas-section" open={open}><summary><span>{title}</span>{right}</summary><div className="atlas-section-body">{children}</div></details>;
}
function Stat({label,value,hint}){return <div className="atlas-stat"><span>{label}</span><strong>{value}</strong>{hint&&<small>{hint}</small>}</div>}

// ---------------------------------------------------------------------------
// Geographic Explorer
// ---------------------------------------------------------------------------
export function ExplorerPanel({catalog,boundary,visibility,setVisibility,stats,statsError,onSearch,results,onResult,searchError,dimOutside,setDimOutside}){
 const [query,setQuery]=useState('');
 const geography=catalog?.geography||{},store=geography.store||{};
 const counts=store.category_counts||{};
 const heights=store.building_height_sources||{};
 const buildings=geography.feature_counts?.building||0;
 const meta=boundary?.metadata;
 const byCat=stats?.by_category||{};
 const km=v=>fmt((v||0)/1000,1,'km');
 return <div className="atlas-panel-body">
  <form className="atlas-search" onSubmit={e=>{e.preventDefault();onSearch(query)}}>
   <Search size={14}/><input aria-label="Search mapped features" placeholder="Search streets, places, landmarks…" value={query} onChange={e=>setQuery(e.target.value)}/>
   <button type="submit">Find</button>
  </form>
  {searchError&&<p className="atlas-error">{searchError}</p>}
  {results?.length>0&&<ul className="atlas-results">{results.map(r=><li key={r.id}><button onClick={()=>onResult(r)}><strong>{r.name}</strong><small>{r.category.replace('_',' ')} · {r.id}</small></button></li>)}</ul>}
  <Section title="Geographic layers" right={<small>{(geography.accepted_features||0).toLocaleString()} features</small>}>
   {OSM_GROUPS.map(group=>{const count=group.categories.reduce((n,c)=>n+(counts[c]||0),0);return <label className="atlas-toggle" key={group.id}>
    <input type="checkbox" checked={visibility[group.id]!==false} onChange={()=>setVisibility(v=>({...v,[group.id]:v[group.id]===false}))}/>
    <i style={{background:group.swatch}}/><span>{group.label}</span><small>{count.toLocaleString()}</small></label>})}
   <label className="atlas-toggle"><input type="checkbox" checked={dimOutside} onChange={e=>setDimOutside(e.target.checked)}/><i style={{background:'#3f2d6b'}}/><span>Dim outside municipality</span></label>
  </Section>
  <Section title="Viewport statistics" right={stats?<small>live</small>:null}>
   {statsError?<p className="atlas-error">{statsError}</p>:!stats?<p className="atlas-muted"><Loader2 size={12} className="spin"/> Measuring viewport…</p>:<>
    <div className="atlas-stats-grid">
     <Stat label="Buildings" value={(byCat.building?.count||0).toLocaleString()} hint={fmt((byCat.building?.area_m2||0)/1e4,1,'ha footprint')}/>
     <Stat label="Building cover" value={stats.building_coverage_ratio!=null?fmt(stats.building_coverage_ratio*100,1,'%'):'—'} hint="footprint ÷ viewport area"/>
     <Stat label="Major roads" value={km(byCat.major_road?.length_m)} hint={km(byCat.minor_road?.length_m)+' minor'}/>
     <Stat label="Green space" value={fmt(((byCat.park?.area_m2||0)+(byCat.green?.area_m2||0))/1e4,1,'ha')} hint={(byCat.park?.count||0)+' parks mapped'}/>
     <Stat label="Water" value={fmt((byCat.water?.area_m2||0)/1e4,1,'ha')}/>
     <Stat label="Points of interest" value={(byCat.poi?.count||0).toLocaleString()}/>
    </div>
    <small className="atlas-muted">{stats.method}</small>
   </>}
  </Section>
  <Section title="City boundary & source" open={false}>
   {meta?<dl className="atlas-dl"><dt>Boundary</dt><dd>{meta.name} · admin level {meta.admin_level}</dd><dt>Area</dt><dd>{fmt(meta.area_km2,1,'km²')}</dd><dt>Source</dt><dd>{meta.source}</dd><dt>Licence</dt><dd>{meta.license} · {meta.attribution}</dd></dl>:<p className="atlas-muted">No boundary acquired.</p>}
   <dl className="atlas-dl"><dt>OSM data date</dt><dd>{geography.osm_base_timestamp||'—'}</dd><dt>Extract</dt><dd>{geography.extract_provider||geography.endpoint||'—'}</dd><dt>Extent</dt><dd>{geography.search_extent?.map(v=>v.toFixed(3)).join(', ')}</dd>
    <dt>Building heights</dt><dd>{(heights['OSM height tag']||0)} height tags · {(heights['OSM building:levels tag']||0)} level tags of {buildings.toLocaleString()} buildings</dd></dl>
   <small className="atlas-muted">{geography.limitations}</small>
  </Section>
 </div>;
}

// ---------------------------------------------------------------------------
// Real Observations
// ---------------------------------------------------------------------------
export function ObservationPanel({themes,themeId,setThemeId,year,setYear,dataset,analysis,analysisError,display,setDisplay,hotspot,setHotspot,hotspotData,hotspotError}){
 const byId=Object.fromEntries(themes.map(t=>[t.id,t]));
 const theme=byId[themeId];
 const periods=periodsOf(theme);
 const stats=analysis?.statistics;
 const unit=dataset?.unit==='K'?'°C':analysis?.unit==='dimensionless'?'':analysis?.unit||'';
 const counts=hotspotData?.features?.reduce((a,f)=>{a[f.properties.kind]=(a[f.properties.kind]||0)+1;return a},{})||{};
 return <div className="atlas-panel-body">
  <Section title="Products">
   {PRODUCT_GROUPS.map(group=><div className="atlas-product-group" key={group.id}><div className="atlas-group-label">{group.label}<small>{group.note}</small></div>
    {group.themes.map(id=>{const t=byId[id];const ps=periodsOf(t);const active=id===themeId;return <button key={id} className={'atlas-product'+(active?' active':'')} disabled={!ps.length} onClick={()=>setThemeId(id)}>
     <i style={{background:`linear-gradient(90deg,${(t?.colors||['#ccc','#999']).join(',')})`}}/><span>{t?.label||id}<small>{ps.length?ps.map(p=>dateLabel(p.dataset)).join(' · '):'Unavailable'}</small></span></button>})}
   </div>)}
  </Section>
  {!dataset?<div className="atlas-unavailable"><strong>No observation available</strong><span>{theme?.label} has no validated acquisition for this period.</span></div>:<>
   <Section title="Acquisition">
    {periods.length>1&&<label className="atlas-field">Date<select value={year} onChange={e=>setYear(+e.target.value)}>{periods.map(p=><option key={p.year} value={p.year}>{dateLabel(p.dataset)} · {p.dataset.satellite||p.dataset.origin}</option>)}</select></label>}
    <dl className="atlas-dl">
     <dt>Status</dt><dd><DataBadge status={dataset.status}/></dd>
     <dt>Acquired</dt><dd>{dataset.temporal_type==='annual-estimate'?`${dataset.reference_year} (annual estimate)`:dataset.acquired_at?.replace('T',' ').slice(0,19)+' UTC'}</dd>
     <dt>Product</dt><dd className="mono">{dataset.product_id||dataset.origin}</dd>
     {dataset.satellite&&<><dt>Platform</dt><dd>{dataset.satellite}</dd></>}
     <dt>Grid</dt><dd>{dataset.resolution?.map(v=>v<1?v.toFixed(5):v).join(' × ')} {dataset.resolution_unit} · {dataset.crs}</dd>
     <dt>Valid pixels</dt><dd>{fmt(dataset.quality?.valid_percent,1,'%')} of municipality</dd>
     <dt>Attribution</dt><dd>{dataset.attribution}</dd>
    </dl>
    <details className="atlas-method"><summary>Processing method</summary><p>{dataset.method}</p></details>
   </Section>
   <Section title="Spatial statistics" right={<small>municipal pixels</small>}>
    {analysisError?<p className="atlas-error">{analysisError}</p>:!stats?<p className="atlas-muted"><Loader2 size={12} className="spin"/> Computing…</p>:<div className="atlas-stats-grid">
     <Stat label="Mean" value={fmt(stats.mean,2,unit)}/><Stat label="Median" value={fmt(stats.median,2,unit)}/>
     <Stat label="Minimum" value={fmt(stats.minimum,2,unit)}/><Stat label="Maximum" value={fmt(stats.maximum,2,unit)}/>
     <Stat label="Std. dev." value={fmt(stats.standard_deviation,2,unit)}/><Stat label="Valid area" value={fmt(stats.area_m2/1e6,1,'km²')}/>
    </div>}
   </Section>
   {themeId==='lst'&&<Section title="Hotspot analysis" right={<label className="atlas-switch"><input type="checkbox" checked={hotspot.enabled} onChange={e=>setHotspot(h=>({...h,enabled:e.target.checked}))}/>On</label>}>
    <div className="atlas-row">
     <label className="atlas-field">Algorithm<select value={hotspot.method} onChange={e=>setHotspot(h=>({...h,method:e.target.value}))}><option value="gistar">Getis-Ord Gi*</option><option value="threshold">Mean ± 1.5σ threshold</option></select></label>
     {hotspot.method==='gistar'&&<label className="atlas-field">Radius<select value={hotspot.radius} onChange={e=>setHotspot(h=>({...h,radius:+e.target.value}))}>{[90,150,300,500].map(r=><option key={r} value={r}>{r} m</option>)}</select></label>}
     {hotspot.method==='gistar'&&<label className="atlas-field">Confidence<select value={hotspot.z} onChange={e=>setHotspot(h=>({...h,z:+e.target.value}))}><option value={1.645}>90 %</option><option value={1.96}>95 %</option><option value={2.576}>99 %</option></select></label>}
    </div>
    {hotspot.enabled&&(hotspotError?<p className="atlas-error">{hotspotError}</p>:!hotspotData?<p className="atlas-muted"><Loader2 size={12} className="spin"/> Running analysis…</p>:<>
     <div className="atlas-chip-row"><span className="chip hot"><Flame size={12}/>{counts.hotspot||0} hot clusters</span><span className="chip cool"><Snowflake size={12}/>{counts.coolspot||0} cool clusters</span></div>
     <small className="atlas-muted">{hotspotData.metadata?.method}</small>
    </>)}
   </Section>}
   <Section title="Display" open={false}>
    <label className="atlas-field">Opacity <output>{Math.round(display.opacity*100)}%</output><input type="range" min="0" max="1" step=".05" value={display.opacity} onChange={e=>setDisplay(d=>({...d,opacity:+e.target.value}))}/></label>
    <label className="atlas-toggle"><input type="checkbox" checked={display.smooth} disabled={!!dataset.legend} onChange={e=>setDisplay(d=>({...d,smooth:e.target.checked}))}/><span>Smooth display (bilinear)</span></label>
    <small className="atlas-muted">Default nearest-neighbour shows the original pixels. Smoothing is display-only; inspection always reads the source pixel. {dataset.display_range_method}</small>
   </Section>
  </>}
 </div>;
}

// ---------------------------------------------------------------------------
// Predictive Analysis
// ---------------------------------------------------------------------------
export function PredictionPanel({model,modelError,onTrain,training,layerId,setLayerId,display,setDisplay,themes}){
 const report=model?.report;
 const job=model?.job;
 if(!model&&!modelError)return <div className="atlas-panel-body"><p className="atlas-muted"><Loader2 size={12} className="spin"/> Loading model registry…</p></div>;
 const trainButton=<button className="primary" disabled={training||job?.status==='running'} onClick={onTrain}>{training||job?.status==='running'?<><Loader2 size={13} className="spin"/>Training & validating…</>:report?'Retrain & validate':'Train & validate models'}</button>;
 return <div className="atlas-panel-body">
  {modelError&&<p className="atlas-error">{modelError}</p>}
  {job?.status==='running'&&<pre className="atlas-log">{(job.log||[]).join('\n')||'Preparing feature stacks…'}</pre>}
  {job?.status==='failed'&&<p className="atlas-error">Training failed: {job.error}</p>}
  {!report?<div className="atlas-unavailable"><strong>No validated model yet</strong><span>Predictions stay hidden until three models (linear regression, random forest, XGBoost) are trained on real Landsat, DEM and WorldPop inputs and validated with spatial-block cross-validation and a temporal holdout scene.</span>{trainButton}</div>:<>
   <Section title="Model target & validation">
    <dl className="atlas-dl"><dt>Target</dt><dd>{report.target}</dd><dt>Training scene</dt><dd className="mono">{report.train.product_id}<br/>{report.train.acquired_at.slice(0,10)} · {report.train.pixels.toLocaleString()} px</dd>
     <dt>Holdout scene</dt><dd className="mono">{report.test.product_id}<br/>{report.test.acquired_at.slice(0,10)} · {report.test.pixels.toLocaleString()} px</dd>
     <dt>Prediction period</dt><dd>{report.test.acquired_at.slice(0,10)} acquisition conditions (temporal holdout — not a forecast)</dd>
     <dt>Inputs</dt><dd>{report.features.map(f=>FEATURE_LABELS[f]||f).join(', ')}</dd>
     <dt>Selection</dt><dd>{report.validation.model_selection}</dd></dl>
   </Section>
   <Section title="Model comparison" right={<small>°C</small>}>
    <table className="atlas-table"><thead><tr><th>Model</th><th>CV RMSE</th><th>CV R²</th><th>Holdout MAE</th><th>Holdout RMSE</th><th>Holdout R²</th></tr></thead>
     <tbody>{Object.entries(report.results).map(([name,r])=><tr key={name} className={name===report.selected_model?'selected':''}><td>{MODEL_LABELS[name]||name}{name===report.selected_model&&<small>selected</small>}</td><td>{fmt(r.spatial_cv.rmse)}</td><td>{fmt(r.spatial_cv.r2)}</td><td>{fmt(r.temporal_holdout.mae)}</td><td>{fmt(r.temporal_holdout.rmse)}</td><td>{fmt(r.temporal_holdout.r2)}</td></tr>)}</tbody></table>
    <small className="atlas-muted">{report.validation.spatial_cv}. {report.validation.temporal_holdout}. 90 % prediction interval ±{fmt(report.prediction_interval_90_c,2)} °C (spatial-CV residual quantile).</small>
   </Section>
   <Section title="Explainability (SHAP)" right={<small>{MODEL_LABELS[report.shap.model]}</small>}>
    <div className="atlas-bars">{Object.entries(report.shap.mean_abs_shap_c).sort((a,b)=>b[1]-a[1]).map(([f,v],_,all)=><div key={f} className="atlas-bar"><span>{FEATURE_LABELS[f]||f}</span><div><i style={{width:(100*v/all[0][1])+'%'}} className={report.shap.direction_correlation[f]>0?'warm':'cool'}/></div><output>{fmt(v,2)}</output></div>)}</div>
    <small className="atlas-muted">Mean |SHAP| in °C over {report.shap.sample_size.toLocaleString()} training pixels. Warm bar: higher feature values tend to raise the predicted anomaly; cool: lower it. Click the map for a local explanation.</small>
   </Section>
   <Section title="Map layer">
    {MODEL_THEMES.map(m=>{const available=themes.find(t=>t.id===m.id)?.status==='connected';return <label className="atlas-toggle" key={m.id}><input type="radio" name="model-layer" checked={layerId===m.id} disabled={!available} onChange={()=>setLayerId(m.id)}/><span>{m.label}</span></label>})}
    <label className="atlas-field">Opacity <output>{Math.round(display.opacity*100)}%</output><input type="range" min="0" max="1" step=".05" value={display.opacity} onChange={e=>setDisplay(d=>({...d,opacity:+e.target.value}))}/></label>
   </Section>
   <details className="atlas-method"><summary>Limitations</summary><ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul></details>
   <div className="atlas-actions">{trainButton}<small>Trained {report.trained_at.slice(0,16).replace('T',' ')} UTC · {report.model_version}</small></div>
  </>}
 </div>;
}

// ---------------------------------------------------------------------------
// Synthetic Laboratory
// ---------------------------------------------------------------------------
export function LabPanel({lab,setLab,themeId,setThemeId,year,setYear,clusters,setClusters,metadata,error}){
 const s=metadata?.statistics;
 return <div className="atlas-panel-body">
  <div className="atlas-synthetic">{SYNTHETIC_NOTICE}</div>
  <Section title="Experiment">
   <div className="atlas-row">
    <label className="atlas-field">Indicator<select value={themeId} onChange={e=>setThemeId(e.target.value)}>{LAB_THEMES.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
    <label className="atlas-field">Year<select value={year} onChange={e=>setYear(+e.target.value)}>{LAB_YEARS.map(y=><option key={y}>{y}</option>)}</select></label>
   </div>
  </Section>
  <Section title={'Scenario parameters · seed '+lab.seed}>
   {LAB_CONTROLS.map(([id,label,min,max,step,unit])=><label className="atlas-field" key={id}>{label}<output>{lab[id]} {unit}</output><input aria-label={label} type="range" min={min} max={max} step={step} value={lab[id]} onChange={e=>setLab(v=>({...v,[id]:+e.target.value}))}/></label>)}
   <div className="atlas-row"><label className="atlas-field">Seed<input aria-label="Simulation seed" type="number" min="0" max="9999" value={lab.seed} onChange={e=>setLab(v=>({...v,seed:Math.max(0,Math.min(9999,Math.trunc(+e.target.value||0)))}))}/></label>
    <button onClick={()=>setLab({...LAB_DEFAULTS})}><RotateCcw size={13}/>Reset simulation</button></div>
   <label className="atlas-toggle"><input type="checkbox" checked={clusters} onChange={e=>setClusters(e.target.checked)}/><span>Hot / cool clusters (mean ± 1.5σ, 8-connected, ≥ 9 cells)</span></label>
  </Section>
  {error&&<p className="atlas-error">{error}</p>}
  {s&&<Section title="Simulated statistics" right={<small>{metadata.unit}</small>}>
   <div className="atlas-stats-grid"><Stat label="Mean" value={fmt(s.mean)}/><Stat label="Median" value={fmt(s.median)}/><Stat label="Min" value={fmt(s.minimum)}/><Stat label="Max" value={fmt(s.maximum)}/><Stat label="Hot / cool" value={`${s.hotspot_count} / ${s.coolspot_count}`}/><Stat label="Support area" value={fmt(s.area_m2/1e6,1,'km²')}/></div>
  </Section>}
  <details className="atlas-method"><summary>Simulation method</summary><p>{metadata?.method}</p><p>{metadata?.coverage_label}</p><p>Structure: {metadata?.structure_source}</p></details>
 </div>;
}

// ---------------------------------------------------------------------------
// Inspector (right)
// ---------------------------------------------------------------------------
export function Inspector({selection,onClose,mode}){
 if(!selection)return null;
 const {lngLat,loading,error}=selection;
 return <aside className="atlas-inspector" aria-label="Inspector">
  <header><span><Crosshair size={14}/>{selection.title||'Location'}</span><button aria-label="Close inspector" onClick={onClose}><X size={14}/></button></header>
  <div className="atlas-inspector-body">
   <p className="atlas-coords">{lngLat.lat.toFixed(5)}° N, {Math.abs(lngLat.lng).toFixed(5)}° {lngLat.lng<0?'W':'E'}{selection.elevation!=null&&` · ${fmt(selection.elevation,0,'m')} (DEM)`}</p>
   {mode==='lab'&&<div className="atlas-synthetic small">{SYNTHETIC_NOTICE}</div>}
   {loading&&<p className="atlas-muted"><Loader2 size={12} className="spin"/> Reading data…</p>}
   {error&&<p className="atlas-error">{error}</p>}
   {selection.feature&&<FeatureDetails feature={selection.feature}/>}
   {selection.hotspot&&<HotspotDetails p={selection.hotspot}/>}
   {selection.pixels&&<PixelTable rows={selection.pixels}/>}
   {selection.prediction&&<PredictionDetails data={selection.prediction}/>}
   {selection.explanation&&<ShapLocal data={selection.explanation}/>}
  </div>
 </aside>;
}

function FeatureDetails({feature}){
 const p=feature.properties||{};const tags=p.tags||{};
 const height=p.height_m!=null?`${fmt(p.height_m,1,'m')} (OSM height tag)`:p.levels!=null?`${p.levels} levels (OSM tag; ≈ ${fmt(p.levels*3,0,'m')} at 3 m/level)`:'Not mapped';
 return <div className="atlas-block">
  <div className="atlas-kicker">{(p.category||p.kind||'feature').replace('_',' ')} · OpenStreetMap</div>
  <h3>{p.name||tags.name||'Unnamed '+(p.kind||'feature')}</h3>
  <dl className="atlas-dl">
   {p.area_m2!=null&&<><dt>Area</dt><dd>{p.area_m2>=1e4?fmt(p.area_m2/1e4,2,'ha'):fmt(p.area_m2,0,'m²')}</dd></>}
   {p.length_m!=null&&<><dt>Length</dt><dd>{p.length_m>=1000?fmt(p.length_m/1000,2,'km'):fmt(p.length_m,0,'m')}</dd></>}
   {p.kind==='building'&&<><dt>Height</dt><dd>{height}</dd></>}
   <dt>OSM id</dt><dd className="mono"><a href={'https://www.openstreetmap.org/'+p.id} target="_blank" rel="noreferrer">{p.id}</a></dd>
  </dl>
  {Object.keys(tags).length>0&&<details className="atlas-method" open><summary>All mapped attributes ({Object.keys(tags).length})</summary><dl className="atlas-dl tags">{Object.entries(tags).flatMap(([k,v])=>[<dt key={k+'-k'}>{k}</dt>,<dd key={k+'-v'}>{v}</dd>])}</dl></details>}
 </div>;
}
function HotspotDetails({p}){
 return <div className="atlas-block"><div className="atlas-kicker">{p.kind==='hotspot'?'Hot spot cluster':'Cool spot cluster'} · {p.status}</div>
  <h3>{fmt(p.lst,1,'°C')} mean</h3>
  <dl className="atlas-dl"><dt>Deviation</dt><dd>{fmt(p.deviation,2,'°C')} vs domain mean</dd><dt>Range</dt><dd>{fmt(p.minimum,1)}–{fmt(p.maximum,1)} °C</dd>{p.mean_z!=null&&<><dt>Mean Gi* z</dt><dd>{fmt(p.mean_z,2)}</dd></>}<dt>Area</dt><dd>{fmt(p.area_m2/1e4,2,'ha')} · {p.cell_count} cells</dd></dl>
  <small className="atlas-muted">{p.method}</small></div>;
}
function PixelTable({rows}){
 return <div className="atlas-block"><div className="atlas-kicker">Source pixels at this location</div>
  <table className="atlas-table compact"><tbody>{rows.map(r=><tr key={r.id}><td>{r.label}<small>{r.date}</small></td><td className="num">{r.value}</td></tr>)}</tbody></table>
  <small className="atlas-muted">Nearest source pixel (no interpolation). LST is surface temperature, not air temperature.</small></div>;
}
function PredictionDetails({data}){
 return <div className="atlas-block"><div className="atlas-kicker">Model output · {MODEL_LABELS[data.selected_model]||data.selected_model} · {data.model_version}</div>
  <dl className="atlas-dl"><dt>Predicted anomaly</dt><dd>{fmt(data.prediction,2,'°C')} ± {fmt(data.prediction_interval_90_c,1)} (90 %)</dd><dt>Model disagreement</dt><dd>{fmt(data.uncertainty,2,'°C')}</dd><dt>Holdout residual</dt><dd>{fmt(data.residual,2,'°C')}</dd></dl></div>;
}
function ShapLocal({data}){
 if(!data.available)return <p className="atlas-muted">{data.reason}</p>;
 const max=Math.max(...data.contributions_c.map(Math.abs),.01);
 return <div className="atlas-block"><div className="atlas-kicker">Local explanation (SHAP · {MODEL_LABELS[data.model]})</div>
  <dl className="atlas-dl"><dt>Observed LST</dt><dd>{fmt(data.observed_lst_c,1,'°C')} ({data.acquired_at.slice(0,10)})</dd><dt>Observed anomaly</dt><dd>{fmt(data.observed_anomaly_c,2,'°C')}</dd><dt>Model baseline</dt><dd>{fmt(data.base_value_c,2,'°C')}</dd><dt>Explained prediction</dt><dd>{fmt(data.explained_model_prediction_c,2,'°C')}</dd></dl>
  <div className="atlas-waterfall">{data.features.map((f,i)=><div key={f} className="atlas-bar"><span>{FEATURE_LABELS[f]||f}<small>{fmt(data.values[i],f.startsWith('nd')?3:0)}</small></span><div className="centered"><i className={data.contributions_c[i]>0?'warm':'cool'} style={{width:(50*Math.abs(data.contributions_c[i])/max)+'%',[data.contributions_c[i]>0?'left':'right']:'50%'}}/></div><output>{data.contributions_c[i]>0?'+':''}{fmt(data.contributions_c[i],2)}</output></div>)}</div>
 </div>;
}

// ---------------------------------------------------------------------------
// 3D / camera controls
// ---------------------------------------------------------------------------
export function ViewControls({map,view3d,setView3d,terrainAvailable,camera,onReset,onFullscreen,showCard=true}){
 const ease=options=>map?.easeTo({duration:700,...options});
 return <>
  <div className="atlas-control-column" aria-label="Camera controls">
   <button aria-label="Zoom in" title="Zoom in" onClick={()=>map?.zoomIn()}><Plus size={16}/></button>
   <button aria-label="Zoom out" title="Zoom out" onClick={()=>map?.zoomOut()}><Minus size={16}/></button>
   <button aria-label="Reset north" title="Compass: reset north" onClick={()=>ease({bearing:0})}><Compass size={16} style={{transform:`rotate(${-(camera?.bearing||0)}deg)`}}/></button>
   <button aria-label="Reset camera" title="Fit the city" onClick={onReset}><RotateCcw size={16}/></button>
   <button aria-label="Fullscreen" title="Fullscreen" onClick={onFullscreen}><Maximize2 size={16}/></button>
   <span className="atlas-column-rule"/>
   <button className={'atlas-3d '+(view3d.enabled?'on':'')} aria-pressed={view3d.enabled} title="Toggle 2D / 3D" onClick={()=>setView3d(v=>({...v,enabled:!v.enabled}))}><Box size={16}/><span>{view3d.enabled?'3D':'2D'}</span></button>
   <button className={view3d.hillshade?'on':''} aria-pressed={view3d.hillshade} disabled={!terrainAvailable} title={terrainAvailable?'Hillshade (Copernicus DEM)':'Hillshade unavailable: no DEM'} onClick={()=>setView3d(v=>({...v,hillshade:!v.hillshade}))}><Mountain size={16}/></button>
  </div>
  {view3d.enabled&&showCard&&<div className="atlas-3d-card" aria-label="3D settings">
   <strong>3D view</strong>
   <label className="atlas-toggle tight"><input type="checkbox" checked={view3d.terrain&&terrainAvailable} disabled={!terrainAvailable} onChange={e=>setView3d(v=>({...v,terrain:e.target.checked}))}/><span>Terrain (Copernicus DEM)</span></label>
   {!terrainAvailable&&<small className="atlas-muted">Terrain elevation unavailable: no DEM connected.</small>}
   <label className="atlas-field tight">Exaggeration<output>{view3d.exaggeration.toFixed(1)}×</output><input type="range" min="1" max="4" step=".5" value={view3d.exaggeration} disabled={!view3d.terrain||!terrainAvailable} onChange={e=>setView3d(v=>({...v,exaggeration:+e.target.value}))}/></label>
   <label className="atlas-field tight">Pitch<output>{Math.round(camera?.pitch||0)}°</output><input type="range" min="0" max="80" step="1" value={Math.round(camera?.pitch||0)} onChange={e=>map?.easeTo({pitch:+e.target.value,duration:200})}/></label>
   <label className="atlas-field tight">Bearing<output>{Math.round(camera?.bearing||0)}°</output><input type="range" min="-180" max="180" step="1" value={Math.round(camera?.bearing||0)} onChange={e=>map?.easeTo({bearing:+e.target.value,duration:200})}/></label>
   <label className="atlas-field tight">Buildings<select value={view3d.buildings} onChange={e=>setView3d(v=>({...v,buildings:e.target.value}))}><option value="mapped">Mapped heights only</option><option value="illustrative">Illustrative extrusion</option><option value="flat">Flat footprints</option></select></label>
   {view3d.buildings==='illustrative'&&<small className="atlas-warning">Illustrative: buildings without mapped heights are drawn at a uniform 7 m. Not measured data.</small>}
  </div>}
 </>;
}

export function ToolBar({tool,setTool,measurementText,onClear,onExport,legend,setLegend}){
 return <div className="atlas-toolbar">
  {[['identify',Crosshair,'Identify'],['distance',Ruler,'Distance'],['area',Layers,'Area']].map(([id,Icon,label])=><button key={id} className={tool===id?'on':''} aria-pressed={tool===id} onClick={()=>setTool(id)}><Icon size={13}/>{label}</button>)}
  {tool!=='identify'&&<span className="atlas-measure">{measurementText}<button onClick={onClear}>Clear</button></span>}
  <button className={legend?'on':''} aria-pressed={legend} onClick={()=>setLegend(!legend)}>Legend</button>
  <button onClick={onExport}><Download size={13}/>Export PNG</button>
 </div>;
}

export function AtlasLegend({mode,theme,dataset,labMetadata,view3d}){
 return <div className="atlas-legend">
  {mode==='explorer'&&<div className="layer-legend"><div className="legend-title"><strong>OpenStreetMap</strong><span>mapped features</span></div>
   <div className="category-legend">{OSM_GROUPS.map(g=><span key={g.id}><i style={{background:g.swatch}}/>{g.label}</span>)}</div></div>}
  {mode==='lab'&&labMetadata&&<MapLegend theme={{id:labMetadata.theme||'lst',label:'Synthetic '+(labMetadata.unit==='°C'?'temperature':'indicator'),range:labMetadata.range,colors:labMetadata.colors,unit:labMetadata.unit}} dataset={{...labMetadata,year:labMetadata.year}} synthetic/>}
  {(mode==='observed'||mode==='predicted')&&dataset&&<MapLegend theme={theme} dataset={dataset}/>}
  {view3d.enabled&&view3d.buildings!=='flat'&&<div className="atlas-height-legend"><strong>Building extrusion</strong>
   <span><i style={{background:'#c4743f'}}/>OSM height tag</span><span><i style={{background:'#d79b62'}}/>OSM levels × 3 m</span>
   {view3d.buildings==='illustrative'?<span className="warn"><i style={{background:'#b7c2c9'}}/>ILLUSTRATIVE 7 m — height not measured</span>:<span className="muted">Buildings without height tags stay flat</span>}</div>}
 </div>;
}
export {displayValue};
