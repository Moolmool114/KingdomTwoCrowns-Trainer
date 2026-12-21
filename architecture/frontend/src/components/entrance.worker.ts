import {
  defaultStyle, duration, makeParticles, newFront, PALETTES, particleAt,
  rimLumps, waveFront, WaveRenderer, type Point, type Rect,
} from 'distortion-waves'

export type WaveInput =
 | {type:'init'; canvas:OffscreenCanvas; width:number; height:number; scale:number}
 | {type:'content'; image:ImageBitmap}
 | {type:'press'; source:Rect; focus:Point|null}
 | {type:'reveal'; image:ImageBitmap}

// The same optical renderer as DistortionWave, on a dedicated canvas. Driver
// compilation, texture uploads and animation no longer run on the UI thread.
const style={...defaultStyle('vertical'),palette:PALETTES.colorful,cornerRadius:0,
  anticipation:.49,travel:1.52,linger:-.10,rimFade:1.06,hairlineLinger:.08,
  hairlineFade:.90,particleLife:.83,particleCount:52}
const front=newFront()
const spot={x:0,y:0,a:0}
const dots={data:new Float32Array(style.particleCount*3),count:0}
const total=duration(style)
let particles:ReturnType<typeof makeParticles>
let renderer:WaveRenderer
let width=0,height=0,source:Rect,focus:Point|null
let previous=-1,cleared=-1,time=0
let revealed=false,covered=false
let queued=false
function schedule(){
  if(!queued){queued=true;requestAnimationFrame(paint)}
}
function paint(now:number) {
  queued=false
  if(renderer.lost){postMessage('stop');return}
  const dt=previous<0?0:Math.min(.032,Math.max(0,now-previous)/1000)
  previous=now
  // Ease into the gather while the host starts. Keep moving until the
  // actual home arrives, without jumping through the crest after a late frame.
  const remaining=style.anticipation-time
  time+=revealed?dt:Math.min(dt,remaining*(1-Math.exp(-dt/.135)))
  if(time>=total){postMessage('done');return}
  waveFront(time/total,source,width,height,style,focus,front)
  if(front.hasCleared&&cleared<0){cleared=now;postMessage('clear')}
  dots.count=0
  for(const particle of particles){
    particleAt(particle,front,source,style,spot)
    if(spot.a<=.002)continue
    const i=3*dots.count++
    dots.data[i]=spot.x
    dots.data[i+1]=spot.y
    dots.data[i+2]=Math.floor(particle.size*10)+Math.min(spot.a,.999)
  }
  const lumps=rimLumps(time,width,height,0,style.rimPulse)
  const floor=!front.launched?0:cleared<0?1:Math.min(1,Math.max(0,(cleared+220-now)/150))
  renderer.render(front,style,lumps,dots,{floor,same:!revealed,round:true})
  if(front.launched&&!covered){covered=true;postMessage('covered')}
  if(remaining>.001||revealed)schedule()
}

self.onmessage=({data}:MessageEvent<WaveInput>)=>{
  if(data.type==='init'){
    width=data.width
    height=data.height
    style.hairlineWidth/=Math.sqrt(data.scale)
    style.particleSize/=Math.sqrt(data.scale)
    particles=makeParticles(style)
    // v0.1 types name the DOM canvas. The renderer uses only its WebGL2
    // context and pixel dimensions, both implemented by OffscreenCanvas.
    renderer=new WaveRenderer(data.canvas as OffscreenCanvas & HTMLCanvasElement,{alpha:true})
    if(!renderer.ok){postMessage('stop');return}
    data.canvas.addEventListener('webglcontextlost',()=>postMessage('stop'))
    renderer.setSize(width,height)
    const blank=new OffscreenCanvas(data.canvas.width,data.canvas.height)
    renderer.setScreen(blank,width,height,style.blur,'content')
    renderer.setScreen(blank,width,height,style.blur,'revealed')
    const area={x:width/2-15,y:height-60,w:30,h:30}
    dots.count=1
    for(const time of [.15,.63,1.12]){
      waveFront(time/total,area,width,height,style,null,front)
      renderer.render(front,style,rimLumps(time,width,height,0,style.rimPulse),dots,
        {floor:front.launched?1:0,same:!front.launched,round:true})
    }
    renderer.clear()
    return
  }
  if(data.type==='press'){
    source=data.source
    focus=data.focus
    schedule()
    return
  }
  try{
    renderer.setScreen(data.image,width,height,style.blur,data.type==='content'?'content':'revealed')
  }finally{data.image.close()}
  if(data.type==='content')return
  revealed=true
  schedule()
}
