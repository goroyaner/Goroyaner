"use strict";
window.Goro = (() => {
 const config=window.GORO_CLOUD||{}, url=String(config.url||"").replace(/\/$/,""), key=String(config.key||"");
 const ready=/^https:\/\/[a-z0-9-]+\.supabase\.co$/.test(url)&&/^sb_publishable_[A-Za-z0-9_-]+$/.test(key);
 const sections={welt:"Goroyaner Welt",os:"Goroyaner OS",spiele:"Spielzimmer",zentrale:"Kommandozentrale",zeitkapsel:"Zeitkapsel",labs:"Goroyaner Labs"};
 const themes=["standard","nacht","warm"];
 let session=null;
 async function call(path,opts={}){
  if(!ready)throw Error("Der Datendienst ist noch nicht eingerichtet.");
  const {method="GET",body,auth=false,prefer,signal}=opts;
  if(auth&&(!session||session.expires<=Date.now())){session=null;throw Error("Deine Sitzung ist abgelaufen. Bitte melde dich erneut an.");}
  const headers={apikey:key,"Accept":"application/json"};
  if(auth)headers.Authorization="Bearer "+session.token;
  if(body!==undefined)headers["Content-Type"]="application/json";
  if(prefer)headers.Prefer=prefer;
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
  const externalAbort=()=>controller.abort();
  if(signal){if(signal.aborted)controller.abort();else signal.addEventListener("abort",externalAbort,{once:true});}
  try{
   const response=await fetch(url+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",signal:controller.signal});
   if(!response.ok){if(response.status===401&&auth)session=null;throw Error(response.status===401||response.status===400&&path.startsWith("/auth/")?"Anmeldung fehlgeschlagen oder Sitzung abgelaufen.":response.status===403?"Du hast dafür keine Berechtigung.":response.status===429?"Zu viele Anfragen. Bitte warte etwas.":"Der Datendienst konnte die Anfrage nicht abschließen ("+response.status+").");}
   if(response.status===204)return null;
   const raw=await response.text();return raw?JSON.parse(raw):null;
  }catch(err){if(err.name==="AbortError")throw Error("Anfrage beendet oder Zeitlimit erreicht.");if(err instanceof TypeError)throw Error("Keine Verbindung zum Datendienst. Bitte später erneut versuchen.");throw err;}finally{clearTimeout(timeout);signal?.removeEventListener("abort",externalAbort);}
 }
 async function login(email,password){
  session=null;
  const auth=await call("/auth/v1/token?grant_type=password",{method:"POST",body:{email,password}});
  if(!auth?.access_token||!auth.user?.id)throw Error("Keine gültige Anmeldung erhalten.");
  session={token:auth.access_token,id:auth.user.id,expires:Date.now()+Math.min(Number(auth.expires_in)||3600,3600)*1000};
  try{
   const rows=await call("/rest/v1/goro_members?select=role&user_id=eq."+encodeURIComponent(session.id),{auth:true});
   const role=rows?.[0]?.role;
   if(!["owner","member"].includes(role))throw Error("Dieses Konto ist nicht freigeschaltet.");
   return {id:session.id,role};
  }catch(err){await logout();throw err;}
 }
 async function logout(){try{if(session)await call("/auth/v1/logout?scope=local",{method:"POST",auth:true});}catch{}finally{session=null;}}
 async function read(table,query="",auth=false,signal){return call("/rest/v1/"+table+"?"+query,{auth,signal});}
 async function save(table,record,id){return call("/rest/v1/"+table+(id?"?id=eq."+encodeURIComponent(id):""),{method:id?"PATCH":"POST",body:record,auth:true,prefer:"return=representation"});}
 async function remove(table,id){return call("/rest/v1/"+table+"?id=eq."+encodeURIComponent(id),{method:"DELETE",auth:true,prefer:"return=representation"});}
 async function settings(record){return call("/rest/v1/goro_settings?on_conflict=section",{method:"POST",body:record,auth:true,prefer:"resolution=merge-duplicates,return=representation"});}
 function imageAllowed(x){return typeof x==="string"&&x.length<=420000&&/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(x);}
 function el(tag,txt,cls){const node=document.createElement(tag);if(txt!==undefined)node.textContent=txt;if(cls)node.className=cls;return node;}
 function renderPost(post){const a=el("article",undefined,"surface post");if(imageAllowed(post.image_data)){const img=el("img");img.src=post.image_data;img.alt="Bild zum Beitrag "+String(post.title||"");img.loading="lazy";a.append(img);}const date=new Date(post.updated_at);if(!Number.isNaN(date.valueOf()))a.append(el("time",date.toLocaleDateString("de-DE")));a.append(el("h3",post.title),el("p",post.body));return a;}
 return {ready,sections,themes,login,logout,read,save,remove,settings,imageAllowed,el,renderPost,sessionValid:()=>!!session&&session.expires>Date.now()};
})();
