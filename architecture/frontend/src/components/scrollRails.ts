import {visibleScrollBounds} from "./IntegratedBlur"

const selector = [
  '.cw-scroll','.cw-live-menu-content','.cw-align-list','.v5-status','.v5-drawer',
  '.v5-zoom','.cw-tool footer','.cw-tool .v5-article','.overflow-y-auto','.overflow-x-auto',
].join(',')
const clamp=(v:number,a:number,b:number)=>Math.max(a,Math.min(v,b))
const px=(v:number)=>v.toFixed(2)+'px'
function part(parent:HTMLElement, name:string){
  const el=document.createElement('div')
  el.className='cw-bar-'+name
  parent.append(el)
  return el
}
type Mark={target:HTMLElement, label:string, result:boolean}
type Bounds={top:number,bottom:number,left:number,right:number}
type Prompt=(x:number,y:number)=>void
let ids=0

// Never run a command, edit a row or simulate a click while navigating results.
function landmarks(box:HTMLElement):Mark[]{
  let query='', pattern=''
  const page=box.closest<HTMLElement>('.cw-tool')
  if(box.tagName==='MAIN')pattern='[data-section] > div:first-child h2'
  else if(box.closest('[data-welcome]')||box.matches('.v5-drawer'))pattern='section > h3'
  else if(box.matches('.cw-live-dialog-body')){
    query=box.querySelector<HTMLInputElement>('.cw-filter-tools input[type=search]')?.value.trim()??''
    if(query)pattern='.cw-live-toggle'
  }
  else if(box.id==='cw-hits'){
    query=box.dataset.query??''
    if(query)pattern='[role=option]'
  }else if(box.matches('.cw-report'))pattern='h4'
  else if(box.matches('.cw-live-table')){
    const manual=page?.dataset.page==='manual'
    const library=box.closest('[data-library]')
    if(manual||library||page?.dataset.page==='commands'||page?.dataset.page==='controller'){
      query=(library??page)?.querySelector<HTMLInputElement>('input:not([type=checkbox],[type=range],[type=number])')?.value.trim()??''
      if(manual||query)pattern='tbody tr'
    }
  }else if(box.matches('.v5-article')){
    pattern='[data-tags*=heading],[data-tags*=title],[data-tags~=section],[data-tags*=match],mark'
  }
  if(!pattern)return []
  return Array.from(box.querySelectorAll<HTMLElement>(pattern),target=>{
    const label=target.matches('tr,[role=option]')?
      Array.from(target.children,child=>child.textContent?.replace(/^[▾▸]/,'').trim()).filter(Boolean).join(' · '):
      target.textContent||''
    return {target,label:label.replace(/\s+/g,' ').trim().slice(0,130),result:!!query||target.matches('mark,[data-tags*=match]')}
  }).filter(x=>x.label)
}

type Drag = {id:number,start:number,from:number,moved:boolean}

class Track {
  el:HTMLElement
  handle:HTMLElement
  groove:HTMLElement
  markers:HTMLElement
  cached:Mark[]=[]
  signature=''
  max=0
  length=0
  thumb=0
  start=0
  edge=0
  drag?:Drag
  near=false
  idle=0
  old=-1
  get position(){return this.x?this.box.scrollLeft:this.box.scrollTop}
  get travel(){return this.length-this.thumb}
  coord(e:PointerEvent){return this.x?e.clientX:e.clientY}

  constructor(readonly box:HTMLElement, readonly x:boolean, host:HTMLElement, readonly tip:HTMLElement,
    readonly prompt:Prompt, en:boolean) {
    const el=this.el=part(host,'track')
    el.dataset.axis=x?'x':'y'
    if(!box.id)box.id='cw-viewport-'+(++ids)
    el.dataset.for=box.id
    const groove=this.groove=part(el,'groove')
    const handle=this.handle=part(el,'thumb')
    this.markers=part(el,'marks')
    handle.tabIndex=0
    handle.setAttribute('role','scrollbar')
    handle.setAttribute('aria-controls',box.id)
    handle.setAttribute('aria-orientation',x?'horizontal':'vertical')
    const name=box.tagName==='MAIN'?(en?'Dashboard':'主页'):box.matches('aside,.cw-rail-scroll')?(en?'Navigation':'导航'):
      box.matches('#cw-hits')?(en?'Search results':'搜索结果'):box.closest('dialog')?.ariaLabel||box.getAttribute('aria-label')||''
    handle.setAttribute('aria-label',name+(x?(en?' · Horizontal scroll':' 横向滚动'):(en?' · Scroll':' 滚动')))
    handle.setAttribute('aria-valuemin','0')
    handle.setAttribute('aria-valuemax','100')
    handle.onkeydown=e=>{
      const pos=this.position
      const keys:Record<string,number>={
        Home:0,End:this.max,PageUp:pos-this.length*.88,PageDown:pos+this.length*.88,
        [x?'ArrowLeft':'ArrowUp']:pos-44,[x?'ArrowRight':'ArrowDown']:pos+44,
      }
      if(e.key in keys){e.preventDefault();e.stopPropagation();this.set(keys[e.key])}
    }
    // The rail is a sibling, so redirect wheel deltas to its scrollport.
    el.onwheel=e=>{
      if(e.ctrlKey||e.metaKey)return
      e.preventDefault()
      const unit=e.deltaMode===1?20:e.deltaMode===2?this.length:1
      this.set(this.position+unit*(x?e.deltaX||e.deltaY:e.deltaY))
    }
    groove.onpointerdown=e=>{
      if(e.button!==0||!e.isPrimary)return
      e.preventDefault()
      this.set((this.coord(e)-this.start-this.thumb/2)*this.max/this.travel)
    }
    handle.onpointerdown=e=>{
      if(e.button!==0||!e.isPrimary||this.drag)return
      e.preventDefault()
      handle.setPointerCapture(e.pointerId)
      this.drag={id:e.pointerId,start:this.coord(e),from:this.position,moved:false}
      el.dataset.drag=''
      tip.hidden=true
    }
    handle.onpointermove=e=>{
      const d=this.drag
      if(!d||d.id!==e.pointerId)return
      const delta=this.coord(e)-d.start
      d.moved ||= Math.abs(delta)>2
      if(d.moved)this.set(d.from+delta*this.max/this.travel)
    }
    handle.onpointerup=e=>this.release(e,false)
    handle.onpointercancel=handle.onlostpointercapture=e=>this.release(e,true)
  }
  release(e:PointerEvent,cancel:boolean){
    const d=this.drag
    if(!d||d.id!==e.pointerId)return
    this.drag=undefined
    if(this.handle.hasPointerCapture(d.id))this.handle.releasePointerCapture(d.id)
    delete this.el.dataset.drag
    if(cancel)this.set(d.from)
    else if(d.moved&&Math.abs(this.position-d.from)>1)this.prompt(e.clientX,e.clientY)
    this.proximity(e.clientX,e.clientY)
    this.wake()
  }
  set(n:number){
    this.box[this.x?'scrollLeft':'scrollTop']=clamp(n,0,this.max)
    this.paint()
  }
  paint(){
    const p=clamp(this.position/this.max,0,1)
    this.handle.style.transform=(this.x?'translateX(':'translateY(')+px(p*this.travel)+')'
    const pct=Math.round(p*100)
    if(this.old!==pct){this.old=pct;this.handle.setAttribute('aria-valuenow',String(pct))}
  }
  wake(){
    this.el.dataset.lit=''
    clearTimeout(this.idle)
    this.idle=window.setTimeout(()=>{
      delete this.el.dataset.lit
      if(!this.drag&&document.documentElement.dataset.rails==='scroll')this.proximity(-50,-50)
    },760)
  }
  proximity(x:number,y:number){
    if(this.drag)return
    const delta=this.edge-(this.x?y:x), axis=this.x?x:y
    const hot=(document.documentElement.dataset.rails==='always'||this.el.hasAttribute('data-lit')) && axis>=this.start-3 && axis<=this.start+this.length+3 && delta>=-4 && delta<(this.near?39:28)
    if(hot!==this.near){this.near=hot;this.el.toggleAttribute('data-hot',hot)}
  }
  layout(clip:Bounds, max:number, visible:number, other:boolean, updateMarks:boolean){
    const {box,el,x}=this
    this.max=max
    this.start=x?clip.left+7:clip.top+4
    this.length=(x?clip.right:clip.bottom)-this.start-(other?17:5)
    this.edge=x?clip.bottom-1:clip.right-1
    const compact=visible<280||box.matches('.cw-live-menu-content,.cw-live-table,.v5-matches,.cw-align-list')
    this.thumb=Math.min(this.length-3,Math.max(compact?26:32,
      this.length*Math.min(compact ? .55 : 1,visible/(visible+max))))
    const dimension=x?'width':'height'
    el.style.left=px(x?this.start:this.edge-14)
    el.style.top=px(x?this.edge-14:this.start)
    el.style[dimension]=px(this.length)
    this.handle.style[dimension]=px(this.thumb)
    this.paint()
    if(!x&&updateMarks)this.annotate()
  }
  annotate(){
    const {box,markers,tip}=this
    const items=landmarks(box)
    if(!items.length&&!this.cached.length)return
    const bounds=box.getBoundingClientRect()
    const zoom=bounds.height/box.offsetHeight||1
    const groups:{y:number,items:Mark[]}[]=[]
    for(const item of items){
      const rect=item.target.getBoundingClientRect()
      if(!rect.height)continue
      const pos=box.scrollTop+(rect.top-bounds.top+Math.min(rect.height/2,12))/zoom
      const y=clamp(this.length*pos/box.scrollHeight,6,this.length-6)
      const last=groups.at(-1)
      if(last&&y-last.y<12)last.items.push(item)
      else groups.push({y,items:[item]})
    }
    const signature=groups.map(g=>[g.y.toFixed(1),...g.items.map(a=>Number(a.result)+a.label)].join('/')).join('|')
    if(signature===this.signature&&items.every((m,i)=>this.cached[i]?.target===m.target))return
    this.signature=signature
    this.cached=items
    markers.replaceChildren()
    tip.hidden=true
    for(const group of groups){
      const btn=document.createElement('button')
      btn.type='button'
      btn.tabIndex=-1
      btn.className='cw-bar-tick'
      btn.style.top=px(group.y)
      if(group.items.some(m=>m.result))btn.dataset.hit=''
      let index=0
      const label=()=>group.items[index].label+(group.items.length>1?'  ·  '+(index+1)+' / '+group.items.length:'')
      const show=()=>{
        btn.ariaLabel=label()
        tip.textContent=label()
        tip.hidden=false
        const r=btn.getBoundingClientRect()
        tip.style.left=px(clamp(r.left-tip.offsetWidth-7,6,innerWidth-tip.offsetWidth-6))
        tip.style.top=px(clamp(r.top+6-tip.offsetHeight/2,6,innerHeight-tip.offsetHeight-6))
      }
      btn.ariaLabel=label()
      btn.onpointerenter=show
      btn.onpointerleave=()=>tip.hidden=true
      btn.onpointerdown=e=>e.preventDefault()
      btn.onwheel=e=>{
        if(group.items.length<2||e.ctrlKey||!e.deltaY)return
        e.preventDefault();e.stopPropagation()
        index=(index+Math.sign(e.deltaY)+group.items.length)%group.items.length
        show()
      }
      btn.onclick=()=>{
        const {target}=group.items[index]
        if(!target.isConnected)return
        const animate=!!document.querySelector('[data-appearance-motion=on]')&&!matchMedia('(prefers-reduced-motion: reduce)').matches
        const rect=target.getBoundingClientRect()
        const bounds=visibleScrollBounds(box)
        const zoom=box.getBoundingClientRect().height/box.offsetHeight||1
        const y=box.scrollTop+(rect.top-bounds.top-(bounds.bottom-bounds.top-rect.height)*.34)/zoom
        box.scrollTo({top:clamp(y,0,this.max),behavior:animate?'smooth':'instant'})
        if(box.closest('[data-page=manual]') && target.matches('tr'))
          target.querySelector<HTMLButtonElement>('button[data-record]')?.click()
        if(box.id==='cw-hits')box.dispatchEvent(new CustomEvent('cw-select-match',{detail:target}))
        if(animate)target.animate([{outline:'2px solid var(--brand-gold)'},{outline:'2px solid transparent'}],{duration:1160})
        index=(index+1)%group.items.length
        show()
      }
      markers.append(btn)
    }
  }
  destroy(){
    clearTimeout(this.idle)
    this.el.remove()
    this.tip.hidden=true
  }
}

// One host per window. Inside a modal the host must be in the same top layer,
// above the scrolled viewport but below any new modal.
export function attachRails(en:boolean,prompt:Prompt) {
  const host=part(document.body,'host')
  host.setAttribute('data-dw-skip','')
  const tip=part(host,'tip')
  tip.hidden=true
  const tracks=new Map<HTMLElement,Track[]>()
  const observed=new Set<Element>()
  let scope:HTMLElement=document.body
  let frame=0, dirty=true
  let boxes:HTMLElement[]=[]
  const schedule=(scan=true)=>{
    dirty ||= scan
    if(!frame)frame=requestAnimationFrame(measure)
  }
  const resize=new ResizeObserver(()=>schedule())
  function scan(){
    const modal=Array.from(document.querySelectorAll<HTMLDialogElement>('dialog[open]:not(.cw-bar-choices)')).at(-1)
    const next=modal??document.body
    if(scope!==next){
      if(host.matches(':popover-open'))host.hidePopover()
      scope=next
      scope.append(host)
      if(modal&&host.showPopover){
        host.popover='manual'
        host.showPopover()
      }else host.removeAttribute('popover')
    }
    const welcome=document.querySelector<HTMLElement>('[data-welcome]')
    const root=modal??welcome??document.body
    boxes=document.querySelector('[data-crossing]')?[]:Array.from(root.querySelectorAll<HTMLElement>(selector))
      // Closed details can retain nonzero cached layout in WebView2.
      .filter(box=>!box.closest('details:not([open]),[hidden],dialog:not([open])'))
    if(modal?.matches(selector))boxes.unshift(modal)
    const watch=new Set<Element>()
    for(const box of boxes){
      watch.add(box)
      for(const child of box.children){
        if(child===host||child.tagName==='SPAN')continue
        if(child.classList.contains('contents'))for(const item of child.children)watch.add(item)
        else watch.add(child)
      }
    }
    for(const el of root.querySelectorAll('.cw-shell-header,.cw-veil-foot'))watch.add(el)
    for(const el of observed)if(!watch.has(el)){resize.unobserve(el);observed.delete(el)}
    for(const el of watch)if(!observed.has(el)){resize.observe(el);observed.add(el)}
    for(const [box,rails] of tracks)if(!boxes.includes(box)){
      rails.forEach(rail=>rail.destroy())
      tracks.delete(box)
    }
  }
  function measure(){
    frame=0
    const full=dirty
    dirty=false
    if(full)scan()
    const framed=scope===document.body&&!!document.querySelector('.cw-live-edge')
    const plans=boxes.map(box=>{
      const r=box.getBoundingClientRect()
      const clip={top:Math.max(r.top,0),bottom:Math.min(r.bottom,innerHeight),left:Math.max(r.left,0),right:Math.min(r.right,innerWidth)}
      const integrated=box.parentElement?.classList.contains('cw-veil-body')
      if(integrated){
        const bounds=visibleScrollBounds(box)
        clip.top=bounds.top
        clip.bottom=bounds.bottom
      }
      const zoom=r.height&&box.offsetHeight?r.height/box.offsetHeight:1
      const visible=(clip.bottom-clip.top)/zoom
      // A nested table's horizontal thumb stays at the visible bottom even
      // when the lower half of that table extends below its parent's viewport.
      for(let parent=box.parentElement?.closest<HTMLElement>(selector);parent;parent=parent.parentElement?.closest<HTMLElement>(selector)){
        const bounds=visibleScrollBounds(parent)
        const outer=parent.getBoundingClientRect()
        clip.top=Math.max(clip.top,bounds.top)
        clip.bottom=Math.min(clip.bottom,bounds.bottom)
        clip.left=Math.max(clip.left,outer.left)
        clip.right=Math.min(clip.right,outer.right-(tracks.get(parent)?.some(x=>!x.x)?14:0))
      }
      if(framed)clip.right=Math.min(innerWidth-6,clip.right)
      const style=getComputedStyle(box)
      const room=clip.bottom-clip.top>=52&&clip.right-clip.left>=52&&style.visibility==='visible' &&
        (!box.checkVisibility || box.checkVisibility({contentVisibilityAuto:true}))
      const y=room&&/auto|scroll/.test(style.overflowY)?box.scrollHeight-box.clientHeight:0
      const x=room&&/auto|scroll/.test(style.overflowX)?box.scrollWidth-box.clientWidth:0
      return {box,x,y,clip,visible,dx:r.width/zoom}
    })
    for(const {box,x,y,clip,visible,dx} of plans){
      const current=tracks.get(box)??[]
      const next:Track[]=[]
      for(const horizontal of [false,true]){
        const max=horizontal?x:y
        const existing=current.find(rail=>rail.x===horizontal)
        if(max<=1){existing?.destroy();continue}
        const rail=existing??new Track(box,horizontal,host,tip,prompt,en)
        const newLength=clip.bottom-clip.top-(x>1?21:9)
        rail.layout(clip,max,horizontal?dx:visible,(horizontal?y:x)>1,full||!existing||Math.abs(rail.length-newLength)>.5)
        next.push(rail)
      }
      if(next.length)tracks.set(box,next)
      else tracks.delete(box)
    }
  }
  const scroll=(e:Event)=>{
    const box=e.target
    if(!(box instanceof HTMLElement))return
    for(const rail of tracks.get(box)??[]){rail.paint();rail.wake()}
    if(boxes.some(item=>item!==box&&box.contains(item)))schedule(false)
  }
  const move=(e:PointerEvent)=>{
    for(const group of tracks.values())for(const rail of group)rail.proximity(e.clientX,e.clientY)
  }
  const leave=()=>{
    for(const group of tracks.values())for(const rail of group)rail.proximity(-50,-50)
    tip.hidden=true
  }
  const rescan=()=>schedule()
  const modeChange=new MutationObserver(leave)
  modeChange.observe(document.documentElement,{attributes:true,attributeFilter:['data-rails']})
  const change=new MutationObserver(records=>{
    if(records.some(r=>{
      if(host.contains(r.target))return false
      if(r.type==='characterData')return !!r.target.parentElement?.closest('#cw-hits,.v5-article,[data-page=manual] tr,[data-page=commands] tr,[data-library] tr,.cw-report h4,[data-section] h2')
      if(r.type!=='childList')return true
      for(const nodes of [r.addedNodes,r.removedNodes])for(const n of nodes)
        if(n instanceof HTMLElement&&n!==host&&n.tagName!=='CANVAS')return true
      return false
    }))schedule()
  })
  change.observe(document.getElementById('root')!,{subtree:true,childList:true,attributes:true,characterData:true,
    attributeFilter:['open','data-query','data-crossing','data-welcome','data-appearance','hidden']})
  const signal=new AbortController()
  const capture={signal:signal.signal,capture:true,passive:true}
  document.addEventListener('scroll',scroll,capture)
  document.addEventListener('pointermove',move,capture)
  document.addEventListener('pointerleave',leave,{signal:signal.signal})
  document.addEventListener('input',rescan,capture)
  document.addEventListener('toggle',rescan,capture)
  document.addEventListener('animationend',rescan,capture)
  window.addEventListener('resize',rescan,capture)
  window.addEventListener('blur',leave,capture)
  schedule()
  return ()=>{
    signal.abort()
    cancelAnimationFrame(frame)
    modeChange.disconnect()
    resize.disconnect()
    change.disconnect()
    for(const group of tracks.values())for(const rail of group)rail.destroy()
    host.remove()
  }
}
