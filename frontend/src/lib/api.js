export class ApiError extends Error {
 constructor(message,{url,status=null,data=null,headers={},elapsedMs=0}={}){
  super(message);this.name='ApiError';Object.assign(this,{url,status,data,headers,elapsedMs});
 }
}
function validGeography(path,data){
 const record=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
 const city=new URLSearchParams(path.split('?')[1]).get('city')||'meknes';
 if(path.split('?')[0]==='geo/catalog')return data&&Array.isArray(data.layers)&&data.layers.length>0&&(data.study_area===null||record(data.study_area)&&data.study_area.study_area_id===city)&&record(data.geography)&&data.layers.every(layer=>record(layer)&&typeof layer.id==='string'&&typeof layer.label==='string'&&Array.isArray(layer.colors)&&layer.colors.length>=2&&Array.isArray(layer.range)&&layer.range.length===2&&['connected','unavailable'].includes(layer.status)&&(layer.dataset===null||record(layer.dataset)&&record(layer.dataset.periods)));
 if(path.split('?')[0]==='geo/context')return data?.type==='FeatureCollection'&&Array.isArray(data.features)&&data.metadata?.status==='available'&&data.metadata.city===city&&data.features.every(feature=>feature?.type==='Feature'&&record(feature.geometry)&&record(feature.properties));
 return true;
}
export async function api(path,{body,signal,...options}={}){
 const url='/api/'+path,started=performance.now();let response;
 try{response=await fetch(url,{...options,signal,...(body!==undefined?{method:'POST',headers:{...options.headers,'Content-Type':'application/json'},body:JSON.stringify(body)}:{})})}
 catch(error){if(error.name==='AbortError')throw error;throw new ApiError(`${body!==undefined?'POST':options.method||'GET'} ${url}: connection failed (${error.message}).`,{url,elapsedMs:performance.now()-started})}
 const text=await response.text();let data;
 try{data=JSON.parse(text)}catch{data=null}
 const details={url:response.url||url,status:response.status,data:data??text.slice(0,4096),headers:Object.fromEntries(response.headers.entries()),elapsedMs:performance.now()-started};
 const prefix=`${body!==undefined?'POST':options.method||'GET'} ${url} — HTTP ${response.status}: `;
 if(response.status===404&&path.startsWith('geo/')&&data?.detail==='Not Found')throw new ApiError(prefix+'Geographic API route not found on the configured backend. The responding backend may be outdated. Restart it from this checkout and run scripts/check_api.py to compare direct and proxied routes.',details);
 if(!response.ok)throw new ApiError(prefix+(typeof data?.detail==='string'?data.detail:data?.detail?JSON.stringify(data.detail):text.slice(0,240)||'The request could not be completed.'),details);
 if(data===null)throw new ApiError(prefix+'Expected a JSON response; inspect the configured API proxy.',details);
 if(!validGeography(path,data))throw new ApiError(prefix+'Invalid geographic response structure; inspect the backend version and API contract.',details);
 return data;
}
export function downloadJSON(value,name='urbanpulse-analysis.json'){
 const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
 const link=document.createElement('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export const INITIAL_PLACES=[
 {id:'study:meknes',name:'Meknes',country:'Morocco',center:[-5.554,33.895],study_area_id:'meknes',zoom:13.2,source:'Registered study area'},
 {id:'study:fes',name:'Fes',country:'Morocco',center:[-5.003,34.035],study_area_id:'fes',zoom:13,source:'Registered study area'},
];
export const YEARS=[2015,2018,2020,2022,2025];
