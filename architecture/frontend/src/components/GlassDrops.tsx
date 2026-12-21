import {useLayoutEffect, useRef, type RefObject} from 'react'
import {mountOptics} from '@/lib/glass/refraction'
import {water} from '@/lib/glass/spring'
import './drops.css'

export const glassBase=(node:HTMLElement|null)=>node ? mountOptics(node,'base') : undefined

function Drop({host}:{host:RefObject<HTMLDivElement|null>}) {
  return <div ref={host} className="cw-drop" aria-hidden="true">
    <div className="cw-drop-rest"/><div className="cw-drop-lens"/>
  </div>
}

type Engine={sync:(motion:boolean)=>void}
type Slot={center:number;length:number}

// Reuse the real buttons for keyboard, controller, focus and actions. A captured
// pointer doesn't activate any intermediate tab (or start moving the window).
export function GlassChoice({axis,active,motion}:{axis:'x'|'y'; active:string; motion:boolean}){
  const host=useRef<HTMLDivElement>(null)
  const engine=useRef<Engine|null>(null)
  useLayoutEffect(()=>{
    const node=host.current!, bar=node.parentElement!
    const buttons=Array.from(bar.querySelectorAll<HTMLButtonElement>(':scope > button'))
    const vertical=axis==='y'
    const drop=water(node,vertical,motion)
    const slots:Slot[]=[]
    let base=1, start=0, zoom=1, pointer=-1, origin=0, downAt=0, offset=0, moved=false
    let current=0, suppress=false, reconcile=0
    const selected=()=>Math.max(0,buttons.findIndex(b=>b.matches('[aria-pressed=true],[aria-current=page]')))
    const snap=(i:number,jump=false)=>{if(slots[i])drop.seek(slots[i].center,slots[i].length/base,jump)}
    const measure=()=>{
      const b=buttons[0]
      if(!b?.offsetWidth)return
      const w=b.offsetWidth,h=b.offsetHeight
      base=vertical?h:w
      drop.size(w,h,vertical ? b.offsetLeft+w/2 : b.offsetTop+h/2)
      for(let i=0;i<buttons.length;i++){
        const el=buttons[i],length=vertical?el.offsetHeight:el.offsetWidth
        slots[i]={center:(vertical?el.offsetTop:el.offsetLeft)+length/2,length}
      }
      current=selected()
      if(pointer<0)snap(current,true)
    }
    const coordinate=(e:PointerEvent)=>((vertical?e.clientY:e.clientX)-start)/zoom
    function nearest(x:number){
      let k=0
      for(let i=1;i<slots.length;i++)if(Math.abs(slots[i].center-x)<Math.abs(slots[k].center-x))k=i
      return k
    }
    function press(e:PointerEvent){
      if(pointer>=0||e.button!==0||!e.isPrimary||!slots.length)return
      const button=(e.target as Element).closest('button')
      if(!button||button.disabled)return
      origin=buttons.indexOf(button)
      if(origin<0)return
      clearTimeout(reconcile)
      const r=bar.getBoundingClientRect()
      zoom=vertical?r.height/bar.offsetHeight:r.width/bar.offsetWidth
      start=vertical?r.top+bar.clientTop*zoom:r.left+bar.clientLeft*zoom
      pointer=e.pointerId
      downAt=coordinate(e)
      offset=slots[origin].center-downAt
      moved=suppress=false
      // Capture on the original button to retain the native click for taps.
      button.setPointerCapture(pointer)
      drop.hold(true)
      snap(origin)
    }
    function move(e:PointerEvent){
      if(e.pointerId!==pointer)return
      const pos=coordinate(e)
      if(!moved && Math.abs(pos-downAt)<4)return
      moved=true
      const end=slots.length-1
      const x=Math.max(slots[0].center,Math.min(slots[end].center,pos+offset))
      let k=0
      while(k<end && x>slots[k+1].center)k++
      const a=slots[k],b=slots[Math.min(k+1,end)]
      const f=(x-a.center)/Math.max(1,b.center-a.center)
      drop.seek(x,(a.length+(b.length-a.length)*f)/base)
    }
    function finish(index:number){
      const id=pointer
      if(id<0)return
      pointer=-1
      suppress=index!==origin
      const original=buttons[origin]
      if(original.hasPointerCapture(id))original.releasePointerCapture(id)
      drop.hold(false)
      snap(index<0?current:index)
      // If a tab request was declined, put the highlight back on the real
      // selection. A new gesture or a confirmed change supersedes this check.
      if(index>=0 && index!==current)reconcile=window.setTimeout(()=>{
        if(pointer<0 && selected()!==index)snap(selected())
      },500)
      if(index>=0 && index!==origin){
        buttons[index].focus({preventScroll:true})
        buttons[index].click()
      }
    }
    function up(e:PointerEvent){
      if(e.pointerId!==pointer)return
      const pos=coordinate(e)
      const i=moved||Math.abs(pos-downAt)>=4 ? nearest(pos+offset) : origin
      finish(i)
    }
    const abort=()=>finish(-1)
    const lost=(e:PointerEvent)=>{if(e.pointerId===pointer)abort()}
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&pointer>=0){e.preventDefault();abort()}}
    const click=(e:MouseEvent)=>{
      // Only the physical click generated after a drag needs suppressing.
      if(suppress && e.isTrusted && e.detail){e.preventDefault();e.stopPropagation();suppress=false}
    }
    const lifetime=new AbortController()
    const opts={signal:lifetime.signal}
    bar.addEventListener('pointerdown',press,opts)
    bar.addEventListener('pointermove',move,opts)
    bar.addEventListener('pointerup',up,opts)
    bar.addEventListener('lostpointercapture',lost,opts)
    bar.addEventListener('pointercancel',lost,opts)
    bar.addEventListener('click',click,{...opts,capture:true})
    window.addEventListener('blur',abort,opts)
    window.addEventListener('keydown',key,opts)
    const sizes=new ResizeObserver(measure)
    sizes.observe(bar)
    for(const b of buttons)sizes.observe(b)
    measure()
    const unmount=mountOptics(node.lastElementChild as HTMLElement,'drop')
    engine.current={sync:on=>{
      drop.motion(on)
      clearTimeout(reconcile)
      current=selected()
      if(pointer<0)snap(current)
    }}
    return ()=>{
      clearTimeout(reconcile)
      lifetime.abort()
      abort()
      sizes.disconnect()
      drop.stop()
      unmount()
      engine.current=null
    }
  },[axis])
  useLayoutEffect(()=>engine.current?.sync(motion),[active,motion])
  return <Drop host={host}/>
}

// The original range input still owns its min, step, magnetic stops, keyboard
// commands, cancellation and single release commit. Only its thumb is replaced.
export function GlassThumb({fraction,motion}:{fraction:number;motion:boolean}){
  const host=useRef<HTMLDivElement>(null)
  const engine=useRef<((n:number,on:boolean)=>void)|null>(null)
  useLayoutEffect(()=>{
    const node=host.current!, box=node.parentElement!
    const range=box.querySelector('input')!, fill=box.querySelector('i')!
    const drop=water(node,false,motion,fill)
    let distance=0, size=0, pos=fraction, id=-1
    const measure=()=>{
      size=parseFloat(getComputedStyle(box).getPropertyValue('--handle-size'))
      distance=Math.max(0,box.clientWidth-size)
      drop.size(size,size,box.clientHeight/2,distance)
      drop.seek(size/2+distance*pos,1,true)
    }
    const press=(e:PointerEvent)=>{
      if(e.isPrimary&&e.button===0&&!range.disabled){id=e.pointerId;drop.hold(true)}
    }
    const stop=()=>{id=-1;drop.hold(false)}
    const release=(e:PointerEvent)=>{if(id===e.pointerId)stop()}
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape')stop()}
    const lifetime=new AbortController(), opts={signal:lifetime.signal}
    range.addEventListener('pointerdown',press,opts)
    range.addEventListener('pointerup',release,opts)
    range.addEventListener('pointercancel',release,opts)
    range.addEventListener('lostpointercapture',release,opts)
    range.addEventListener('keydown',key,opts)
    range.addEventListener('blur',stop,opts)
    window.addEventListener('blur',stop,opts)
    const sizes=new ResizeObserver(measure)
    sizes.observe(box)
    measure()
    const unmount=mountOptics(node.lastElementChild as HTMLElement,'drop')
    engine.current=(n,on)=>{
      drop.motion(on)
      pos=n
      drop.seek(size/2+distance*n)
    }
    return ()=>{lifetime.abort();sizes.disconnect();drop.stop();unmount();engine.current=null}
  },[])
  useLayoutEffect(()=>engine.current?.(fraction,motion),[fraction,motion])
  return <Drop host={host}/>
}

function Fade({end}:{end:'top'|'bottom'}){
  return <div className={'cw-fade cw-fade-'+end} hidden><i/><i/><i/><i/><i/></div>
}

// A sibling grid item, not a child of the scrolling content. Only show a veil
// on edges that actually have more content; it never covers the scrollbar.
export function ScrollEdges({region,view}:{region:'rail'|'main';view:string}){
  const edge=useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>{
    const pair=edge.current!, scroller=pair.previousElementSibling as HTMLElement
    const top=pair.firstElementChild as HTMLElement,bottom=pair.lastElementChild as HTMLElement
    let request=0
    const check=()=>{
      request=0
      const y=scroller.scrollTop
      const hideTop=y<=1, hideBottom=scroller.scrollHeight-y-scroller.clientHeight<=1
      if(top.hidden!==hideTop)top.hidden=hideTop
      if(bottom.hidden!==hideBottom)bottom.hidden=hideBottom
    }
    const queue=()=>{if(!request)request=requestAnimationFrame(check)}
    const measure=()=>{
      pair.style.paddingRight=Math.max(0,scroller.offsetWidth-scroller.clientWidth)+'px'
      check()
    }
    const size=new ResizeObserver(measure)
    size.observe(scroller)
    for(const section of scroller.children)size.observe(section)
    scroller.addEventListener('scroll',queue,{passive:true})
    measure()
    return ()=>{
      size.disconnect()
      scroller.removeEventListener('scroll',queue)
      cancelAnimationFrame(request)
    }
  },[view])
  return <div className={'cw-falloff cw-falloff-'+region} aria-hidden="true" ref={edge}>
    <Fade end="top"/><Fade end="bottom"/>
  </div>
}
