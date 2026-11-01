// Map load, resize and camera events can describe the same viewport repeatedly.
export function contextQuery(city, bounds, zoom) {
 if(!city || !Array.isArray(bounds) || bounds.length!==4 || !bounds.every(Number.isFinite) || !Number.isFinite(zoom))return null;
 const [west,south,east,north]=bounds.map((value,i)=>Number(Math.max(i%2?-90:-180,Math.min(i%2?90:180,value)).toFixed(6)));
 if(west>=east || south>=north || zoom<0 || zoom>24)return null;
 return 'geo/context?'+new URLSearchParams({city,bbox:[west,south,east,north].join(','),zoom:zoom.toFixed(1),limit:2500});
}

export function createContextLoader({request,onData,onError,onBusy,delay=240,repeatDelay=30000,unavailableDelay=60000,cacheSize=12,store={responses:new Map(),unavailable:new Map()}}) {
 let timer=null,controller=null,pendingKey=null,lastKey=null,lastAt=0;
 const cache=store.responses,unavailable=store.unavailable;
 function cancel() {
  clearTimeout(timer);timer=null;
  if(controller){controller.abort();controller=null;onBusy(false)}
  pendingKey=null;
 }
 function schedule(query) {
  if(!query){cancel();return;}
  const city=new URLSearchParams(query.split('?')[1]).get('city');
  const missing=unavailable.get(city);
  // Missing snapshots are a city-wide condition, not a viewport condition.
  // Keep the error visible; an explicit retry bypasses this cooldown.
  if(missing&&Date.now()<missing.until){cancel();onError(missing.error);return;}
  unavailable.delete(city);
  // Keep identical scheduled/in-flight work. Do not poll an unchanged viewport
  // after an error; keep its error visible and allow retry after the cooldown.
  if(query===pendingKey)return;
  if(query===lastKey && Date.now()-lastAt<repeatDelay){cancel();return;}
  const saved=cache.get(query);
  if(saved&&Date.now()-saved.at<repeatDelay){cancel();cache.delete(query);cache.set(query,saved);lastKey=query;lastAt=saved.at;onData(saved.data);return;}
  cancel();pendingKey=query;
  timer=setTimeout(async()=>{
   timer=null;
   const active=new AbortController();controller=active;
   onBusy(true);
   try {
    const data=await request(query,{signal:active.signal});
    if(!active.signal.aborted){
     lastKey=query;lastAt=Date.now();cache.delete(query);cache.set(query,{data,at:lastAt});
     while(cache.size>cacheSize)cache.delete(cache.keys().next().value);
     onData(data);
    }
   }catch(error){
    if(!active.signal.aborted){
     lastKey=query;lastAt=Date.now();
     if(error.status===503&&error.data?.metadata?.reason==='snapshot_missing'&&error.data.metadata.city===city){
      unavailable.set(city,{error,until:Date.now()+unavailableDelay});
      while(unavailable.size>24)unavailable.delete(unavailable.keys().next().value);
     }
     onError(error);
    }
   }finally{
    if(controller===active){controller=null;pendingKey=null;onBusy(false)}
   }
  },delay);
 }
 function reset(){cancel();cache.clear();unavailable.clear();lastKey=null;lastAt=0}
 return {schedule,cancel,reset};
}
