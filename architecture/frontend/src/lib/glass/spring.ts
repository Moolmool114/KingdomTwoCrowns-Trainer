// One frame owner per control. Keep velocity through interruptions and stop
// scheduling entirely once all coordinates have settled.
function axis() { return { x:0, v:0, goal:0 } }
type Axis = ReturnType<typeof axis>
function step(a:Axis, dt:number, frequency:number) {
  // Exact damped harmonic oscillator, damping ratio 0.72. Unlike a per-frame
  // lerp it behaves the same at 60/120 Hz or after a missed frame.
  const decay=.72*frequency, w=Math.sqrt(frequency*frequency-decay*decay)
  const c=Math.cos(w*dt), s=Math.sin(w*dt)/w, e=Math.exp(-decay*dt)
  const x=a.x-a.goal
  a.x=a.goal+e*(x*c+(a.v+decay*x)*s)
  a.v=e*(a.v*c-(a.v*decay+frequency*frequency*x)*s)
  if(Math.abs(a.x-a.goal)<.001 && Math.abs(a.v)<.035) {
    a.x=a.goal
    a.v=0
    return false
  }
  return true
}
const clamp=(v:number)=>Math.max(0,Math.min(1,v))

export function water(root:HTMLElement, vertical:boolean, moving:boolean, fill?:HTMLElement) {
  const idle=root.children[0] as HTMLElement, wet=root.children[1] as HTMLElement
  const location=axis(), breadth=axis(), pressure=axis()
  let frame=0, last=0, height=1, width=1, cross=0, extent=0
  let animate=moving, grabbing=false, disposed=false
  function paint() {
    const p=clamp(pressure.x)
    const elongation=animate ? .1*Math.min(1,Math.abs(location.v)/1050)*p : 0
    const zoom=1+(animate ? .15*pressure.x : .12*p)
    const along=breadth.x*zoom*(1+elongation)
    const across=zoom*(1-elongation*.86)
    const x=(vertical ? cross : location.x)-width/2
    const y=(vertical ? location.x : cross)-height/2-(animate ? p*1.25 : 0)
    const place='translate3d('+x+'px,'+y+'px,0) scale('+(vertical?across:along)+','+(vertical?along:across)+')'
    idle.style.transform=wet.style.transform=place
    idle.style.opacity=String(1-p)
    wet.style.opacity=String(p)
    if(fill)fill.style.transform='scaleX('+clamp((location.x-width/2)/Math.max(1,extent))+')'
  }
  function tick(now:number) {
    frame=0
    if(disposed)return
    const dt=Math.min(.05,Math.max(.001,(now-last)/1000))
    last=now
    const move=step(location,dt,grabbing?67:34)
    const shape=step(breadth,dt,42)
    const press=step(pressure,dt,grabbing?48:32)
    paint()
    if(move||shape||press) frame=requestAnimationFrame(tick)
  }
  function request(immediate=false) {
    if(disposed)return
    if(!animate||immediate){
      cancelAnimationFrame(frame)
      frame=0
      for(const a of [location,breadth,pressure]){a.x=a.goal;a.v=0}
      paint()
    }else if(!frame){
      last=performance.now()
      frame=requestAnimationFrame(tick)
    }
  }
  return {
    size(w:number,h:number,centre:number,length=0) {
      cross=centre
      extent=length
      if(width===w&&height===h)return
      width=w; height=h
      root.style.setProperty('--bead-w',w+'px')
      root.style.setProperty('--bead-h',h+'px')
    },
    seek(centre:number,scale=1,immediate=false) {
      location.goal=centre
      breadth.goal=scale
      request(immediate)
    },
    hold(flag:boolean) {
      if(flag===grabbing)return
      grabbing=flag
      pressure.goal=flag?1:0
      // Give an immediate highlight even when the press is shorter than a frame.
      if(flag && animate){pressure.x=Math.max(pressure.x,.28);paint()}
      request()
    },
    motion(on:boolean) {
      if(animate!==on){animate=on;request(!on)}
    },
    stop(){disposed=true;cancelAnimationFrame(frame)}
  }
}
