import { useEffect, useRef } from "react"
import { KingdomNight } from "@/lib/glass/kingdom"
import { LiquidGlass } from "@/lib/glass/liquid-glass"
import "./glass.css"

// Backdrop filtering and the directional rim belong to each CSS surface.
// The shared WebGL pass only bends the pixels beneath those surfaces.
const pixelLimit = 1_048_576
// The three shell capsules use their own SVG bevels. Never refract them twice.
const surfaces = ".glass-surface:not(.cw-lens-base), [data-glass-lens], [data-welcome] .backdrop-blur-xl"
const bounds = surfaces + ", .cw-lens-base, [data-columns] > li, .cw-heading, .cw-live-dialog-body"
type Box = {left:number; top:number; right:number; bottom:number}
type Lens = {rect:DOMRect; clip:Box; radius:number}
type Pair = [number,number]

function intersect(a:Box,b:Box) {
  return {left:Math.max(a.left,b.left), top:Math.max(a.top,b.top),
          right:Math.min(a.right,b.right), bottom:Math.min(a.bottom,b.bottom)}
}

function measure(scope:HTMLElement, frame:DOMRect, targets:HTMLElement[]) {
  const result:Lens[] = []
  const clips = new Map<Element,Box>()
  function visible(parent:Element|null):Box {
    if (!parent || parent === scope) return frame
    const old = clips.get(parent)
    if (old) return old
    const outside = visible(parent.parentElement)
    const style = getComputedStyle(parent)
    const clip = style.overflowX === "visible" && style.overflowY === "visible"
      ? outside : intersect(outside, parent.getBoundingClientRect())
    clips.set(parent,clip)
    return clip
  }
  for (const el of targets) {
    const rect=el.getBoundingClientRect()
    if (rect.width < 8 || rect.height < 8 || rect.top>=frame.bottom || rect.bottom<=frame.top) continue
    if (el.closest("dialog:not([open])")) continue
    const clip=intersect(visible(el.parentElement),rect)
    if (clip.right<=clip.left || clip.bottom<=clip.top) continue
    const style=getComputedStyle(el)
    const radius=parseFloat(style.borderTopLeftRadius) * (rect.width / Math.max(1,el.offsetWidth))
    result.push({rect,clip,radius:radius||0})
  }
  return result
}

function paint(glass:LiquidGlass, image:HTMLCanvasElement, frame:DOMRect, lenses:Lens[], drift:Pair) {
  const gl=glass.gl
  const w=frame.width, h=frame.height
  const fit = Math.min(window.devicePixelRatio || 1, Math.sqrt(pixelLimit/(w*h)))
  const width=Math.max(1,Math.floor(w*fit)),height=Math.max(1,Math.floor(h*fit))
  if (gl.canvas.width!==width) gl.canvas.width=width
  if (gl.canvas.height!==height) gl.canvas.height=height
  const ratio=(w/h)/(image.width/image.height)
  const viewScale:Pair=[Math.min(1,ratio)*.96,Math.min(1,1/ratio)*.96]
  const shared = {size:[w,h] as Pair, viewScale, viewOffset:drift}
  gl.disable(gl.SCISSOR_TEST)
  // Paint the undistorted landscape before the individual lenses.
  glass.draw({...shared,center:[-w,-h],halfSize:[1,1],radius:0})
  gl.enable(gl.SCISSOR_TEST)
  gl.enable(gl.BLEND)
  gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA)
  // Leave all blur and reflections to CSS. A second rim would look like
  // a uniform white outline, particularly at the bottom of the card.
  for(const {rect,clip,radius} of lenses){
    const x=Math.max(0,Math.floor((clip.left-frame.left)*width/w))
    const y=Math.max(0,Math.floor((frame.bottom-clip.bottom)*height/h))
    const right=Math.min(width,Math.ceil((clip.right-frame.left)*width/w))
    const top=Math.min(height,Math.ceil((frame.bottom-clip.top)*height/h))
    gl.scissor(x,y,right-x,top-y)
    glass.draw({
      ...shared, center:[rect.left-frame.left+rect.width/2,rect.top-frame.top+rect.height/2],
      halfSize:[rect.width/2,rect.height/2], radius, layered:true,
    })
  }
  gl.disable(gl.SCISSOR_TEST)
  gl.disable(gl.BLEND)
}

export function GlassScene({motion,preview=false}:{motion:boolean;preview?:boolean}) {
  const ref = useRef<HTMLDivElement>(null)
  const animate = useRef(motion)
  const changeMotion = useRef<()=>void>(()=>{})
  useEffect(()=>{animate.current=motion; changeMotion.current()},[motion])
  useEffect(()=>{
    const layer=ref.current!
    const root=layer.parentElement!
    const welcome=root.matches("[data-welcome]")
    const scene=new KingdomNight()
    scene.canvas.className="cw-night"
    const canvas=document.createElement("canvas")
    canvas.className="cw-optics"
    layer.append(scene.canvas,canvas)
    const overlay=document.createElement("div")
    overlay.className="cw-glass-scene"
    overlay.setAttribute("aria-hidden","true")
    let scope=root
    let renderer:LiquidGlass|undefined
    let stopped=false, pending=0, dirty=true, lastPaint=0
    let frame:DOMRect, lenses:Lens[]=[]
    let targets:HTMLElement[]=[]
    let settle=0, refreshTargets=true
    let wake=0, elapsed=0, lastTick=0, uploaded=false
    let focused=document.hasFocus()
    const foreground=()=>focused && !document.hidden && animate.current && scope===root &&
      !root.matches("[data-welcome='4'],[data-welcome='5']")
    const drift:Pair=[0,0], goal:Pair=[0,0]

    function request() {
      if (stopped || pending || document.hidden) return
      pending=requestAnimationFrame(update)
    }
    function layout() {
      dirty=true
      request()
    }
    // A modal lives in the browser top layer. Move just the drawing surface
    // there, leaving the dimmed landscape behind. No second GPU context, no
    // reparenting interactive controls and no change to the dialog scroll box.
    function syncSurface() {
      const modal=renderer && root.querySelector<HTMLDialogElement>("dialog:modal")
      const active=modal?.querySelector<HTMLElement>(".v5-drawer") ?? modal ?? root
      if (active!==scope) {
        scope=active
        refreshTargets=true
        if(modal) {
          modal.append(overlay)
          overlay.append(canvas)
        } else {
          layer.append(canvas)
          overlay.remove()
        }
      }
      if(refreshTargets) {
        refreshTargets=false
        sizes.disconnect()
        sizes.observe(canvas)
        if(modal) sizes.observe(scope)
        targets=[]
        for(const box of scope.querySelectorAll<HTMLElement>(bounds)){
          sizes.observe(box)
          if(box.matches(surfaces)) targets.push(box)
        }
      }
    }
    function change() {
      clearTimeout(wake)
      lastTick=0
      if(!foreground()) goal[0]=goal[1]=0
      layout()
    }
    const focus=()=>{focused=true; change()}
    const blur=()=>{focused=false; change()}
    changeMotion.current=change
    function update(now:number) {
      pending=0
      if (document.hidden || stopped) return
      if (dirty) {
        dirty=false
        syncSurface()
        frame=canvas.getBoundingClientRect()
        if(!frame.width || !frame.height) return
        if (scene.fit(frame.width,frame.height)) uploaded=false
        lenses=renderer ? measure(scope,frame,targets) : []
        if(scope!==root) {
          const rect=scope.getBoundingClientRect()
          const radius=parseFloat(getComputedStyle(scope).borderTopLeftRadius)||0
          const crop=[rect.top,frame.width-rect.right,frame.height-rect.bottom,rect.left]
          overlay.style.clipPath="inset("+crop.join("px ")+"px round "+radius+"px)"
        }
      } else if (now-lastPaint<30) {
        request()
        return
      }
      if(!frame.width || !frame.height) return
      // Keep ambient work independent of pointer/scroll refresh. Once the
      // player returns to the game there is no landscape timer in this window.
      const running=renderer && foreground()
      clearTimeout(wake)
      if (!uploaded || (running && now-lastTick>=95)) {
        if (lastTick && running) elapsed+=Math.min(140,now-lastTick)
        lastTick=now
        const plate=scene.draw(elapsed/1000)
        renderer?.source(plate)
        uploaded=true
      }
      if(!renderer) return
      if(running) wake=window.setTimeout(request,Math.max(5,100-(now-lastTick)))
      const amount=animate.current ? 1-Math.exp(-Math.min(45,now-lastPaint)/68) : 1
      lastPaint=now
      let moving=false
      for(const i of [0,1]) {
        const delta=goal[i]-drift[i]
        if(Math.abs(delta)>.0003 && animate.current) {
          drift[i]+=delta*amount
          moving=true
        } else drift[i]=goal[i]
      }
      paint(renderer,scene.canvas,frame,lenses,drift)
      if(canvas.parentElement!.dataset.render!=="webgl2") canvas.parentElement!.dataset.render="webgl2"
      if(moving) request()
    }
    function pointer(e:PointerEvent) {
      if(!renderer || !foreground() || e.buttons || e.pointerType!=="mouse") return
      goal[0]=(e.clientX/window.innerWidth-.5)*.024
      goal[1]=(e.clientY/window.innerHeight-.5)*.024
      request()
    }
    function start() {
      if(stopped) return
      try {
        renderer=new LiquidGlass(canvas)
        // Keep the source landscape pixel sharp, including at fractional DPI.
        const gl=renderer.gl
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST)
      } catch {
        layer.dataset.render="fallback"
      }
      uploaded=false
      layout()
    }
    function lost(e:Event) {
      e.preventDefault()
      renderer=undefined
      canvas.parentElement!.dataset.render="fallback"
      layer.dataset.render="fallback"
      change()
    }
    const sizes=new ResizeObserver(layout)
    sizes.observe(canvas)
    // Coalesce scroll and expanding sections, but avoid remeasuring every
    // switch, clock tick or keyboard highlight as a new set of lenses.
    function moved(e:Event) {
      if(welcome || scope!==root || (e.target instanceof Element && e.target.matches(bounds))) layout()
    }
    function scroll(e:Event) {
      if(e.target instanceof Element && e.target.matches(".cw-rail-scroll")) return
      layout()
    }
    function changesSurfaces(record:MutationRecord) {
      if(record.type==="attributes") return true
      for(const nodes of [record.addedNodes,record.removedNodes]) for(const n of nodes){
        if(n instanceof Element && (n.matches(bounds+", dialog") || n.querySelector(bounds))) return true
      }
      return false
    }
    const changes=new MutationObserver((records)=>{
      if(!records.some(changesSurfaces)) return
      refreshTargets=true
      layout()
      clearTimeout(settle)
      settle=window.setTimeout(layout,480)
    })
    changes.observe(root,{subtree:true,childList:true,attributes:true,
      attributeFilter:welcome?["data-welcome","data-previewing","hidden"]:["open","data-columns","aria-expanded"]})
    root.addEventListener("scroll",scroll,true)
    root.addEventListener("transitionend",moved)
    root.addEventListener("animationend",moved)
    if(!preview) root.addEventListener("pointermove",pointer,{passive:true})
    document.addEventListener("visibilitychange",change)
    window.addEventListener("focus",focus)
    window.addEventListener("blur",blur)
    canvas.addEventListener("webglcontextlost",lost)
    canvas.addEventListener("webglcontextrestored",start)
    document.fonts.ready.then(layout)
    const init=requestAnimationFrame(start)
    return ()=>{
      stopped=true
      changeMotion.current=()=>{}
      cancelAnimationFrame(init)
      clearTimeout(wake)
      sizes.disconnect()
      changes.disconnect()
      clearTimeout(settle)
      cancelAnimationFrame(pending)
      root.removeEventListener("scroll",scroll,true)
      root.removeEventListener("transitionend",moved)
      root.removeEventListener("animationend",moved)
      root.removeEventListener("pointermove",pointer)
      document.removeEventListener("visibilitychange",change)
      window.removeEventListener("focus",focus)
      window.removeEventListener("blur",blur)
      canvas.removeEventListener("webglcontextlost",lost)
      canvas.removeEventListener("webglcontextrestored",start)
      renderer?.dispose()
      renderer?.gl.getExtension("WEBGL_lose_context")?.loseContext()
      canvas.remove()
      scene.canvas.remove()
      overlay.remove()
    }
  },[preview])
  return <div className="cw-glass-scene" aria-hidden="true" data-render="fallback" ref={ref}/>
}
