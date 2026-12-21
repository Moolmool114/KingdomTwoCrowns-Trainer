import {useEffect,useRef,useState,type PointerEvent as ReactPointer} from 'react'

export function useReducedEffects(){
  const [reduce,set]=useState(()=>matchMedia('(prefers-reduced-motion: reduce)').matches)
  useEffect(()=>{
    const mq=matchMedia('(prefers-reduced-motion: reduce)')
    const update=()=>set(mq.matches)
    mq.addEventListener('change',update)
    return ()=>mq.removeEventListener('change',update)
  },[])
  return reduce
}
type Move=(id:number,dx:number,dy:number,x:number,y:number)=>Promise<{ok:boolean;maximized:boolean}>
export const resizeEdges=['n','s','e','w','nw','ne','sw','se'] as const
type Edge=typeof resizeEdges[number]
export type Resize=(id:number,edge:Edge,dx:number,dy:number)=>Promise<{ok:boolean;maximized?:boolean}>

// WebView2 owns pointer capture. Keep a single outstanding native placement
// and the latest absolute displacement, including the last pointer-up.
export function useFrameResize(
  api:()=>{resize_window:Resize;is_window_maximized:()=>Promise<{maximized:boolean}>}|undefined,
  setMaximized:(v:boolean)=>void,
){
  const state=useRef<{id:number;pointer:number;edge:Edge;x:number;y:number;ratio:number}|undefined>(undefined)
  const serial=useRef(0),frame=useRef(0),busy=useRef(false)
  const pending=useRef<Parameters<Resize>|null>(null)
  const flush=async()=>{
    frame.current=0
    if(busy.current||!pending.current)return
    const change=pending.current
    pending.current=null
    busy.current=true
    try{
      const result=await api()?.resize_window(...change)
      if(result?.maximized)setMaximized(true)
    }finally{
      busy.current=false
      if(pending.current&&!frame.current)frame.current=requestAnimationFrame(flush)
    }
  }
  const stop=()=>{
    state.current=undefined
    delete document.documentElement.dataset.resizing
  }
  const cancel=()=>{
    stop()
    pending.current=null
    cancelAnimationFrame(frame.current)
    frame.current=0
  }
  useEffect(()=>{
    let timer=0,alive=true
    const sync=()=>api()?.is_window_maximized().then(r=>{if(alive)setMaximized(r.maximized)})
    const schedule=()=>{clearTimeout(timer);timer=window.setTimeout(sync,160)}
    window.addEventListener('pywebviewready',sync)
    window.addEventListener('resize',schedule)
    window.addEventListener('blur',cancel)
    sync()
    return ()=>{
      alive=false
      clearTimeout(timer)
      window.removeEventListener('pywebviewready',sync)
      window.removeEventListener('resize',schedule)
      window.removeEventListener('blur',cancel)
      cancel()
    }
  },[api,setMaximized])
  const move=(e:ReactPointer<HTMLElement>)=>{
    const v=state.current
    if(!v||e.pointerId!==v.pointer)return
    const x=Math.round((e.screenX-v.x)*v.ratio),y=Math.round((e.screenY-v.y)*v.ratio)
    if(!x&&!y&&!document.documentElement.dataset.resizing)return
    document.documentElement.dataset.resizing=v.edge
    pending.current=[v.id,v.edge,x,y]
    if(!busy.current&&!frame.current)frame.current=requestAnimationFrame(flush)
  }
  return (edge:Edge)=>({
    'data-side':edge,
    onPointerDown(e:ReactPointer<HTMLElement>){
      if(e.button!==0||!e.isPrimary||state.current)return
      e.preventDefault()
      e.stopPropagation()
      e.currentTarget.setPointerCapture(e.pointerId)
      state.current={id:++serial.current,pointer:e.pointerId,edge,x:e.screenX,y:e.screenY,ratio:devicePixelRatio}
    },
    onPointerMove(e:ReactPointer<HTMLElement>){
      if(e.pointerId!==state.current?.pointer)return
      if(e.buttons&1)move(e)
      else stop()
    },
    onPointerUp(e:ReactPointer<HTMLElement>){
      if(e.pointerId!==state.current?.pointer)return
      move(e)
      stop()
    },
    onLostPointerCapture(e:ReactPointer<HTMLElement>){if(e.pointerId===state.current?.pointer)stop()},
    onPointerCancel(e:ReactPointer<HTMLElement>){if(e.pointerId===state.current?.pointer)cancel()},
  })
}

const isControl=(target:EventTarget)=>target instanceof Element&&!!target.closest('button, input, select, textarea, a, [data-no-drag], [role=button]')
type Gesture={id:number;pointer:number;x:number;y:number;anchor:number;top:number;ratio:number;moving:boolean}
export function useCaption(api:()=>{move_caption:Move}|undefined,setMaximized:(v:boolean)=>void){
  const gesture=useRef<Gesture|null>(null)
  const frame=useRef(0),busy=useRef(false)
  const next=useRef<Parameters<Move>|null>(null)
  const flush=async()=>{
    frame.current=0
    if(busy.current||!next.current)return
    const delta=next.current
    next.current=null
    busy.current=true
    try{
      const reply=await api()?.move_caption(...delta)
      if(reply?.ok)setMaximized(reply.maximized)
    }finally{
      busy.current=false
      if(next.current&&!frame.current)frame.current=requestAnimationFrame(flush)
    }
  }
  const stop=()=>{gesture.current=null;delete document.documentElement.dataset.moving}
  useEffect(()=>{
    window.addEventListener('blur',stop)
    return ()=>{window.removeEventListener('blur',stop);cancelAnimationFrame(frame.current);next.current=null;stop()}
  },[])
  const events={
    'data-caption':'',
    onPointerDown(e:ReactPointer<HTMLElement>){
      if(e.button!==0||!e.isPrimary||isControl(e.target))return
      e.currentTarget.setPointerCapture(e.pointerId)
      gesture.current={id:performance.now(),pointer:e.pointerId,x:e.screenX,y:e.screenY,
        anchor:Math.round(10000*e.clientX/innerWidth),top:Math.round(10000*e.clientY/innerHeight),ratio:devicePixelRatio,moving:false}
    },
    onPointerMove(e:ReactPointer<HTMLElement>){
      const drag=gesture.current
      if(!drag||drag.pointer!==e.pointerId)return
      if(!(e.buttons&1)){stop();return}
      const x=e.screenX-drag.x,y=e.screenY-drag.y
      if(!drag.moving&&Math.hypot(x,y)<4)return
      drag.moving=true
      document.documentElement.dataset.moving='true'
      next.current=[drag.id,Math.round(x*drag.ratio),Math.round(y*drag.ratio),drag.anchor,drag.top]
      if(!busy.current&&!frame.current)frame.current=requestAnimationFrame(flush)
    },
    onPointerUp:stop,onPointerCancel:stop,onLostPointerCapture:stop,
  }
  return {events,isControl}
}
