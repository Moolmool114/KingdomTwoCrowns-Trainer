// Crownwatch's own low-resolution landscape. Paint the horizon, keep and
// forest once. The moving plate only updates pennants, stars and lake rows.
const H = 288
const shore = 209
const sin = Math.sin
const round = Math.round
type Pen = CanvasRenderingContext2D

function makeCanvas(w:number,h:number) {
  const el=document.createElement("canvas")
  el.width=w
  el.height=h
  const ctx=el.getContext("2d",{alpha:false})!
  ctx.imageSmoothingEnabled=false
  return ctx
}

function seed(value:number) {
  return () => {
    value=(Math.imul(value,1664525)+1013904223)>>>0
    return value/4294967296
  }
}

function light(ctx:Pen,x:number,y:number,r:number,tint:string) {
  const g=ctx.createRadialGradient(x,y,0,x,y,r)
  g.addColorStop(0,tint)
  g.addColorStop(1,tint.slice(0,7)+"00")
  ctx.fillStyle=g
  ctx.fillRect(x-r,y-r,r*2,r*2)
}

function fill(ctx:Pen,x:number,y:number,w:number,h:number,color:string) {
  ctx.fillStyle=color
  ctx.fillRect(round(x),round(y),round(w),round(h))
}

function pine(ctx:Pen,x:number,y:number,height:number,ink:string,rand:()=>number) {
  const top=y-height
  fill(ctx,x,top,1,height,ink)
  for(let j=3;j<height*.9;j++) {
    const span=(j*.16+.65)*(1-(j%6)*.07)
    const l=round(span*(.65+rand()*.62))
    const r=round(span*(.65+rand()*.62))
    fill(ctx,x-l,top+j,l+r+1,1,ink)
    if(j%4===1)fill(ctx,x-l-1,top+j+1,l*2+2,1,ink)
  }
}

function ridge(ctx:Pen,points:number[],ink:string,sun:string,rand:()=>number) {
  const w=ctx.canvas.width
  let detail=0
  for(let x=0;x<w;x++) {
    const dx=x*(points.length-1)/w
    const i=Math.floor(dx)
    const rise=points[i+1]-points[i]
    detail=detail*.85+(rand()-.5)*3
    const y=round(points[i]+rise*(dx-i)+detail+2*sin(x*.22))
    fill(ctx,x,y,1,shore-y,ink)
    if(rise<0) {
      const streak=2+4*sin(x*.17)+7*sin(x*.055)+2*rand()
      if(streak>0)fill(ctx,x,y,1,streak,sun)
    }
  }
}

type Flag={x:number;y:number;length:number}
function castle(ctx:Pen,x:number,flags:Flag[],rand:()=>number) {
  const slate="#15273e", shadow="#0a162b", stone="#254360", cap="#355c77"
  function windowAt(cx:number,cy:number,h:number) {
    fill(ctx,cx-1,cy,3,h+1,shadow)
    fill(ctx,cx,cy,1,h,rand()<.82?"#ffcb7b":"#6297aa")
    light(ctx,cx,cy+1,5,"#ff99374d")
  }
  function tower(cx:number,foot:number,w:number,height:number,roof:number,banner=false) {
    const l=cx-(w>>1), y=foot-height
    fill(ctx,l,y,w,height,slate)
    fill(ctx,l,y,round(w*.3),height,stone)
    fill(ctx,l+w-3,y,3,height,shadow)
    for(let j=y+5;j<foot;j+=9) fill(ctx,l+(j%3),j,2,1,cap)
    fill(ctx,l-1,y-2,w+2,4,shadow)
    fill(ctx,l-1,y-2,w+2,1,cap)
    if(roof) {
      for(let i=0;i<roof;i++){
        const a=Math.floor((w*.5+2)*Math.pow(i/roof,1.35))
        fill(ctx,cx-a,y-roof-2+i,a*2+1,1,shadow)
        fill(ctx,cx-a,y-roof-2+i,a*.68+1,1,stone)
      }
      fill(ctx,cx-1,y-roof-3,3,2,"#f3b568")
    } else {
      for(let j=l-1;j<l+w;j+=4)fill(ctx,j,y-5,2,3,slate)
    }
    if(banner) {
      fill(ctx,cx,y-roof-15,1,12,"#071c30")
      flags.push({x:cx+1,y:y-roof-15,length:w+2})
    }
    windowAt(cx-2,y+5,4)
    if(w>10)windowAt(cx+2,y+5,4)
  }
  const base=177
  // Rear turrets and a lantern-lit gallery.
  tower(x+12,base,11,49,19)
  tower(x-10,base,9,39,12)
  tower(x,base,15,61,24,true)
  fill(ctx,x-22,base-24,44,25,slate)
  for(let i=-20;i<21;i+=4)fill(ctx,x+i,base-27,2,3,slate)
  fill(ctx,x-22,base-22,44,1,cap)
  for(let i=-16;i<=16;i+=6)windowAt(x+i,base-19,3)
  tower(x-22,base+1,9,27,11,true)
  tower(x+23,base+1,10,33,14)
  tower(x+3,base+2,14,15,0)
  fill(ctx,x+1,base-6,5,8,shadow)
  fill(ctx,x+2,base-7,3,1,shadow)
  light(ctx,x+3,base,10,"#ffb75963")
  for(const dx of [-5,10])windowAt(x+dx,base-4,2)
}

export class KingdomNight {
  private readonly land=makeCanvas(1,shore)
  private readonly ctx=makeCanvas(1,H)
  readonly canvas=this.ctx.canvas
  private flags:Flag[]=[]
  private stars:{x:number;y:number;phase:number}[]=[]
  private ripples:{x:number;y:number;width:number;phase:number}[]=[]
  private boatLights:number[]=[]
  private width=0

  fit(width:number,height:number) {
    // Keep the moon and towers clear of the centred welcome copy, even in
    // a narrow window. Rebuild only at the next aspect-ratio bucket.
    const w=Math.max(300,Math.min(800,round(width/height*H/16)*16))
    if(this.width===w) return false
    this.width=w
    this.canvas.width=this.land.canvas.width=w
    this.ctx.imageSmoothingEnabled=this.land.imageSmoothingEnabled=false
    const ctx=this.land, rand=seed(2701)
    const moonX=round(w*.162), keepX=round(w*.855)
    const sky=ctx.createLinearGradient(0,0,0,shore)
    sky.addColorStop(0,"#07132d")
    sky.addColorStop(.33,"#173967")
    sky.addColorStop(.58,"#426f98")
    sky.addColorStop(.83,"#eea188")
    sky.addColorStop(1,"#ffca81")
    ctx.fillStyle=sky
    ctx.fillRect(0,0,w,shore)
    light(ctx,keepX-10,161,80,"#ffbb754f")
    light(ctx,moonX,68,90,"#408cd785")
    light(ctx,moonX,68,45,"#64cfe16e")
    light(ctx,moonX,68,24,"#fff2b36b")
    for(let j=0;j<round(w*.6);j++) {
      const x=rand()*w, y=rand()*117
      fill(ctx,x,y,1,1,rand()>.45?"#d4faff77":"#70bafd55")
    }
    this.stars=Array.from({length:round(w*.11)},()=>({x:rand()*w,y:rand()*107,phase:rand()*7}))
    // Cut a crescent directly on the pixel grid, without covering the sky
    // with a solid disc on the shaded side.
    for(let y=-14;y<=14;y++) for(let x=-14;x<=14;x++){
      if(x*x+y*y<=190 && (x-6)**2+(y+5)**2>150)
        fill(ctx,moonX+x,68+y,1,1,y>10?"#ffda93":"#fff5cb")
    }
    // Thin banks of twilight, broken into horizontal steps.
    for(let i=0;i<17;i++){
      const x=rand()*w, y=86+rand()*76
      for(let k=0;k<6;k++) {
        const a=round(rand()*24)
        fill(ctx,x+a,y-2*k,rand()*54+8,1+rand()*2,k<1?"#ffdaa563":"#afbed834")
      }
    }
    ridge(ctx,[93,124,111,143,133,145,104,139,132,98,141,125,122],"#455a85","#7885a2",rand)
    ridge(ctx,[146,129,145,154,165,153,132,166,153,142,160,126],"#284666","#456988",rand)
    for(let i=0;i<w*.9;i++) {
      const x=rand()*w, y=178+sin(x*.041)*4
      pine(ctx,x,y,rand()*20+6,"#274764",rand)
    }
    fill(ctx,0,173,w,36,"#284961")
    const haze=ctx.createLinearGradient(0,148,0,196)
    haze.addColorStop(0,"#bcdee500")
    haze.addColorStop(1,"#9bc6ce77")
    ctx.fillStyle=haze
    ctx.fillRect(0,148,w,48)
    this.flags=[]
    castle(ctx,keepX,this.flags,rand)
    this.boatLights=[]
    for(let x=0;x<w;x++) {
      const hill=Math.min(32,Math.max(0,56-Math.abs(x-keepX)*.73))
      const shoreY=round(202-hill+sin(x*.11)*1.6+rand()*2)
      const coast=absDistance(x,w)
      const treeH=rand()*14+4+coast**4*37
      if(Math.abs(x-keepX)>27 && rand()>.34)
        pine(ctx,x,shoreY+4,treeH,"#102e44",rand)
      fill(ctx,x,shoreY,1,shore-shoreY,"#0c1f33")
      if(hill>7 && rand()>.47)fill(ctx,x,shoreY+1,1,rand()*hill*.7,"#142e44")
    }
    for(const sign of [-1,1]){
      for(let j=0;j<20;j++){
        const x=sign>0?w-j*1.45:j*1.9
        pine(ctx,x,shore,rand()*54+38-j*1.3,"#08182b",rand)
      }
    }
    for(let i=0;i<15;i++) {
      const x=round(rand()*(w-76))+38
      const y=round(201+rand()*4)
      light(ctx,x,y,6,"#ffb95c66")
      fill(ctx,x,y,2,1,"#ffcb70")
      this.boatLights.push(x)
    }
    this.ripples=Array.from({length:round(w*.7)},(_,i)=>({
      x:i%5===0?moonX+rand()*33-16:rand()*w,
      y:shore+rand()*(H-shore),width:rand()*9+1,phase:rand()*8,
    }))
    return true
  }

  draw(time:number) {
    const w=this.width, c=this.ctx
    c.drawImage(this.land.canvas,0,0)
    for(const {x,y,phase} of this.stars){
      const glow=sin(phase+time*.95)
      fill(c,x,y,1,1,glow>.65?"#ffedb3":"#b4ecff83")
      if(glow>.965) {
        fill(c,x-1,y,3,1,"#fff2bf9b")
        fill(c,x,y-1,1,3,"#fff2bf9b")
      }
    }
    for(const {x,y,length} of this.flags){
      for(let j=0;j<length;j++){
        const dy=sin(j*.52-time*3)*j/length*1.6
        fill(c,x+j,y+dy,1,6-4*j/length,j%7<4?"#ffd37b":"#dc8947")
      }
    }
    // Sample progressively higher rows of the same shoreline. The offset
    // increases towards the viewer, while reflections stay attached at shore.
    for(let j=0;j<H-shore;j++){
      const dx=round((.38+j*.04)*(sin(1.17*j-time*1.45)+.72*sin(j*.31+time*1.9)))
      c.drawImage(this.land.canvas,0,shore-1-round(j*1.22),w,1,dx-5,shore+j,w+10,1)
    }
    const water=c.createLinearGradient(0,shore,0,H)
    water.addColorStop(0,"#24537a43")
    water.addColorStop(.46,"#10416592")
    water.addColorStop(1,"#06132ae8")
    c.fillStyle=water
    c.fillRect(0,shore,w,H-shore)
    for(const x of this.boatLights) {
      for(let j=0;j<14;j+=2) {
        const slide=sin(x+j+time*1.8)
        fill(c,x-1+slide*j*.21,shore+j,2+slide,1,j<6?"#feb960aa":"#edab5754")
      }
    }
    for(const {x,y,width,phase} of this.ripples){
      const t=sin(time*1.4+phase)
      if(t>-.25)fill(c,x+t*1.7,y,width*(t+.5),1,t>.9?"#91ddff62":"#65a8ce36")
    }
    return this.canvas
  }
}

function absDistance(x:number,width:number){return Math.abs(2*x/width-1)}
