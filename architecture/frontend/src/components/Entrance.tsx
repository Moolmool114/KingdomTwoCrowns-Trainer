import {useCallback,useLayoutEffect,useRef,useState} from 'react'
import type {WaveInput} from './entrance.worker'

// Both screens use the same local stylesheet. Keep the cascade and the actual
// DOM, instead of reading hundreds of computed properties on every descendant.
function pictureCSS(){
  const rules=Array.from(document.styleSheets, sheet=>Array.from(sheet.cssRules, rule=>rule.cssText).join("\n"))
  return rules.join("\n")+`
    *, *::before, *::after {transition:none!important;animation:none!important}
    [data-ui], [data-welcome], [data-home] {opacity:1!important;filter:none!important;transform:none!important}
    [data-home] main>div {opacity:1!important;transform:none!important}
    .cw-glass-scene .cw-night {position:absolute;inset:0;width:100%;height:100%;display:block!important;visibility:visible!important;opacity:1!important}
    .cw-optics, .cw-bar-host {display:none!important}
    ::-webkit-scrollbar{display:none!important}`
}

async function picture(element:HTMLElement,view:'welcome'|'home',canvas:HTMLCanvasElement,css:string,landscape?:string) {
  const copy=element.cloneNode(false) as HTMLElement
  copy.removeAttribute('data-crossing')
  for(const section of element.children) {
    if(section.matches('dialog,.cw-bar-host,[data-dw-skip]'))continue
    if(section.hasAttribute('data-welcome')!==(view==='welcome'))continue
    copy.append(section.cloneNode(true))
  }
  copy.querySelector('[data-primed]')?.removeAttribute('data-primed')
  copy.querySelectorAll('script,iframe,video,dialog,style,link,[data-dw-skip]').forEach(el=>el.remove())
  // Use the existing sharp landscape. The dashboard's own WebGL scene
  // hasn't necessarily painted yet when the home snapshot is requested.
  if(landscape){
    const image=new Image()
    image.className='cw-night'
    image.src=landscape
    copy.querySelector('.cw-glass-scene')?.replaceChildren(image)
  }
  for(const selector of view==='welcome'?['[data-advisory]']:['main','aside','.cw-rail-scroll']){
    const scroller=element.querySelector<HTMLElement>(selector)
    if(!scroller?.scrollTop)continue
    const children=copy.querySelector<HTMLElement>(selector)?.children??[]
    for(const child of children)if(child instanceof HTMLElement)child.style.translate='0 -'+scroller.scrollTop+'px'
  }
  const width=element.clientWidth,height=element.clientHeight
  const html=document.documentElement.cloneNode(false) as HTMLElement
  const body=document.body.cloneNode(false)
  const root=document.createElement('div')
  root.id='root'
  root.appendChild(copy)
  body.appendChild(root)
  const style=document.createElement('style')
  style.textContent=css
  html.append(style,body)
  const xml=new XMLSerializer().serializeToString(html)
  const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%">${xml}</foreignObject></svg>`
  const image=new Image()
  image.src="data:image/svg+xml;charset=utf-8,"+encodeURIComponent(svg)
  await image.decode()
  const result=document.createElement('canvas')
  result.width=canvas.width
  result.height=canvas.height
  const context=result.getContext('2d',{willReadFrequently:true})
  if(!context)throw new Error('No 2D canvas')
  context.drawImage(image,0,0,result.width,result.height)
  return createImageBitmap(result)
}

function arm(host:HTMLElement,finish:()=>void){
  const canvas=document.createElement('canvas')
  const width=host.clientWidth,height=host.clientHeight
  const scale=Math.min(2.2,Math.max(.6,Math.sqrt(width*height/(393*852))))
  const density=Math.min(devicePixelRatio,1,Math.sqrt(740000/(width*height)))
  canvas.width=Math.round(width*density)
  canvas.height=Math.round(height*density)
  canvas.setAttribute('data-dw-skip','')
  canvas.setAttribute('aria-hidden','true')
  canvas.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:70'
  const surface=canvas.transferControlToOffscreen()
  const css=pictureCSS()
  const worker=new Worker(new URL('./entrance.worker.ts',import.meta.url),{type:'module'})
  let closed=false
  let press:Promise<void>|undefined
  let content:Promise<void>|undefined
  let landscape:string|undefined
  let scroll=0
  let timeout=0
  const close=()=>{
    if(closed)return
    closed=true
    clearTimeout(timeout)
    worker.terminate()
    canvas.remove()
    delete host.dataset.waveCovered
    delete host.dataset.waveClear
  }
  function stop(){if(!closed){close();finish()}}
  worker.onerror=stop
  worker.onmessageerror=stop
  worker.onmessage=({data})=>{
    if(closed)return
    if(data==='covered')host.dataset.waveCovered=''
    if(data==='clear')host.dataset.waveClear=''
    if(data==='done'||data==='stop')stop()
  }
  function send(data:WaveInput){
    if(data.type==='init')worker.postMessage(data,[data.canvas])
    else if(data.type==='press')worker.postMessage(data)
    else if(closed)data.image.close()
    else worker.postMessage(data,[data.image])
  }
  try{
    send({type:'init',canvas:surface,width:width/scale,height:height/scale,scale})
    host.appendChild(canvas)
  }catch(error){close();throw error}
  // A single capture after the last panel settles. Don't re-capture moving
  // decorations on a timer, or hold on to the bitmap after transferring it.
  function prime(){
    const top=host.querySelector('[data-advisory]')?.scrollTop??0
    if(content&&top===scroll)return content
    scroll=top
    landscape??=host.querySelector<HTMLCanvasElement>('[data-welcome] canvas.cw-night')?.toDataURL()
    const frame=picture(host,'welcome',canvas,css,landscape).then(image=>{
      if(content!==frame)image.close()
      else send({type:'content',image})
    }).catch(stop)
    content=frame
    return content
  }
  return {
    close,
    prime(){
      if(!press&&!closed)prime()
    },
    get pressed(){return !!press&&!closed},
    start(source:HTMLButtonElement,pointer:{x:number;y:number}|null){
      if(closed||press)return
      const box=source.getBoundingClientRect()
      const rect={x:box.x/scale,y:box.y/scale,w:box.width/scale,h:box.height/scale}
      const focus=pointer?{x:pointer.x/scale,y:pointer.y/scale}:null
      timeout=window.setTimeout(stop,3500)
      press=prime().then(()=>{
        if(!closed)send({type:'press',source:rect,focus})
      }).catch(stop)
    },
    reveal(){
      if(!press||closed)return
      clearTimeout(timeout)
      timeout=window.setTimeout(stop,1800)
      Promise.all([press,picture(host,'home',canvas,css,landscape)]).then(([,image])=>{
        send({type:'reveal',image})
      }).catch(stop)
    }
  }
}

export function useEntrance(enabled:boolean,visible:boolean) {
  const root=useRef<HTMLDivElement>(null)
  const [playing,setPlaying]=useState(false)
  const [prepared,setPrepared]=useState(false)
  const warm=useRef<ReturnType<typeof arm>|undefined>(undefined)
  const point=useRef<{x:number,y:number}|null>(null)
  const release=useCallback(()=>{
    warm.current?.close()
    warm.current=undefined
    point.current=null
    setPlaying(false)
    setPrepared(false)
  },[])
  const prepare=useCallback((prime=false)=>{
    const host=root.current
    if(!host||!enabled||!host.querySelector('[data-welcome="5"]')||document.hidden)return
    try {
      const wave=warm.current??=arm(host,release)
      if(prime&&!wave.pressed){wave.prime();setPrepared(true)}
      return wave
    }
    catch {release()}
  },[enabled,release])
  const launch=useCallback(()=>{
    if(!enabled)return
    const source=root.current?.querySelector<HTMLButtonElement>('[data-enter]')
    if(!source)return
    source.animate([{opacity:1},{opacity:.48,offset:.36},{opacity:1}],{duration:350})
    try{prepare()?.start(source,point.current)}catch{release()}
  },[enabled,prepare,release])
  const begin=useCallback(()=>{
    if(enabled&&warm.current?.pressed)setPlaying(true)
  },[enabled])
  useLayoutEffect(()=>{
    const host=root.current!
    if(!enabled||(!visible&&!playing)){release();return}
    function pressed(e:PointerEvent){
      point.current=e.target instanceof Element&&e.target.closest('[data-enter]')?{x:e.clientX,y:e.clientY}:null
    }
    const interrupt=()=>{if(document.hidden)release()}
    host.addEventListener('pointerdown',pressed,true)
    window.addEventListener('resize',release)
    document.addEventListener('visibilitychange',interrupt)
    return ()=>{
      host.removeEventListener('pointerdown',pressed,true)
      window.removeEventListener('resize',release)
      document.removeEventListener('visibilitychange',interrupt)
    }
  },[enabled,visible,playing,release])
  useLayoutEffect(()=>()=>warm.current?.close(),[])
  useLayoutEffect(()=>{
    if(!playing)return
    const frame=requestAnimationFrame(()=>warm.current?.reveal())
    return ()=>cancelAnimationFrame(frame)
  },[playing])
  return {root,playing,prepared,begin,launch,prepare,release}
}
