/* EPSG:3857 and XYZ tiles. Pixel position at integer zoom uses 256px tiles.
   Viewport coordinates are normalized consistently for overlay and basemap. */
const GoroMap=(()=>{
const HALF=20037508.342789244,TILE=256;
function project(lat,lon,z){const n=TILE*2**z,rad=Math.max(-85.05112878,Math.min(85.05112878,lat))*Math.PI/180;return [(lon+180)/360*n,(1-Math.asinh(Math.tan(rad))/Math.PI)/2*n];}
function unproject(x,y,z){const n=TILE*2**z;return [Math.atan(Math.sinh(Math.PI*(1-2*y/n)))*180/Math.PI,x/n*360-180];}
function bounds(lat,lon,z,w,h){const n=TILE*2**z,c=project(lat,lon,z),cx=Math.max(w/2,Math.min(n-w/2,c[0])),cy=Math.max(h/2,Math.min(n-h/2,c[1])),left=cx-w/2,top=cy-h/2,right=left+w,bottom=top+h,unit=2*HALF/n;return {left,top,right,bottom,z,w,h,bbox:[-HALF+left*unit,HALF-bottom*unit,-HALF+right*unit,HALF-top*unit],cx,cy};}
function tiles(b){const list=[],n=2**b.z;for(let y=Math.floor(b.top/TILE);y<=Math.ceil(b.bottom/TILE)-1;y++){for(let x=Math.floor(b.left/TILE);x<=Math.ceil(b.right/TILE)-1;x++){if(x<0||y<0||x>=n||y>=n)continue;list.push({x,y,left:x*TILE-b.left,top:y*TILE-b.top,z:b.z});}}return list;}
function shifted(b,dx,dy){return unproject(b.cx-dx,b.cy-dy,b.z);}
function scale(b){const [lat]=unproject(b.cx,b.cy,b.z);const metrePerPx=2*HALF/(256*2**b.z)*Math.cos(lat*Math.PI/180);const aim=90*metrePerPx,base=10**Math.floor(Math.log10(aim)),ratio=aim/base,metres=(ratio>=5?5:ratio>=2?2:1)*base;return {px:metres/metrePerPx,label:metres>=1000?(metres/1000)+' km':metres+' m'};}
return {project,unproject,bounds,tiles,shifted,scale};})();
