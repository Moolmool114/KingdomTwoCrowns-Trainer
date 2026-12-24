import {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {Check} from 'lucide-react'
import {attachRails} from './scrollRails'
import './scrollbars.css'

type Mode = 'auto' | 'scroll' | 'always'
type Result = {accepted:boolean,mode?:Mode|null,systemAlways?:boolean|null}
type Port = {native_call(method:'scrollbars',data:{value?:Mode}):Promise<Result>}
const options = [
  ['auto','自动（根据鼠标或触控板）','Automatically based on mouse or trackpad'],
  ['scroll','滚动时显示','When scrolling'],
  ['always','始终显示','Always'],
] as const

function Choices({en,mode,x,y,done}:{en:boolean,mode:Mode,x:number,y:number,done:(m:Mode)=>void}) {
  const element=useRef<HTMLDialogElement>(null)
  useLayoutEffect(()=>{
    const panel=element.current!
    panel.showModal()
    const left=x+panel.offsetWidth+24<innerWidth ? x+12 : x-panel.offsetWidth-12
    panel.style.left=Math.max(8,left)+'px'
    panel.style.top=Math.max(8,Math.min(innerHeight-panel.offsetHeight-8,y-54))+'px'
    panel.querySelector<HTMLButtonElement>('[aria-checked=true]')?.focus({preventScroll:true})
    const stop=(e:KeyboardEvent)=>{
      if(e.key==='Escape'){e.preventDefault();done(mode)}
      if(e.key.startsWith('Arrow')){
        e.preventDefault()
        const buttons=Array.from(panel.querySelectorAll('button'))
        const step=['ArrowLeft','ArrowUp'].includes(e.key)?-1:1
        buttons[(buttons.indexOf(document.activeElement as HTMLButtonElement)+step+buttons.length)%buttons.length].focus()
      }
      e.stopPropagation()
    }
    const resize=()=>done(mode)
    window.addEventListener('keydown',stop,true)
    window.addEventListener('resize',resize)
    return ()=>{window.removeEventListener('keydown',stop,true);window.removeEventListener('resize',resize);panel.close()}
  },[mode,done,x,y])
  return createPortal(<dialog ref={element} className="cw-bar-choices" aria-labelledby="cw-bar-prompt"
    onCancel={e=>{e.preventDefault();done(mode)}} onClick={e=>{if(e.target===element.current)done(mode)}}>
    <div role="radiogroup" aria-labelledby="cw-bar-prompt">
      <h3 id="cw-bar-prompt">{en?'Show scroll bars':'显示滚动条'}</h3>
      {options.map(([key,zh,english])=><button type="button" role="radio" key={key}
        aria-checked={key===mode} onClick={()=>done(key)}>
        <span>{key===mode&&<Check size={12} strokeWidth={3}/>}</span>{en?english:zh}
      </button>)}
    </div>
  </dialog>,document.body)
}

export function useScrollbars(en:boolean, ready:boolean) {
  const [mode,setMode]=useState<Mode>('auto')
  const [alwaysVisible,setAlwaysVisible]=useState(false)
  const [forced,setForced]=useState<boolean|null>(null)
  const [error,setError]=useState(false)
  const [prompt,ask]=useState<{x:number,y:number}|null>(null)
  const asked=useRef(false)
  const seq=useRef(0)
  const pending=useRef(Promise.resolve())
  const update=useCallback((value?:Mode)=>{
    const token=++seq.current
    // The same queue handles refresh-on-focus, a detached tool and rapid changes.
    pending.current=pending.current.then(async()=>{
      try{
        const bridge=window.pywebview?.api as unknown as Port|undefined
        if(!bridge){if(value)setError(true);return}
        const state=await bridge.native_call('scrollbars',value?{value}:{})
        if(token!==seq.current)return
        if(!state.accepted||value&&state.mode!==value){if(value)setError(true);return}
        asked.current=!!state.mode
        setMode(state.mode??'auto')
        setForced(state.systemAlways??null)
        setError(false)
      }catch{if(value)setError(true)}
    })
  },[])
  const save=useCallback((value:Mode)=>{
    ask(null)
    asked.current=true
    setMode(value)
    update(value)
  },[update])
  useEffect(()=>{
    if(!ready)return
    const refresh=()=>update()
    refresh()
    window.addEventListener('focus',refresh)
    window.addEventListener('cw-scroll-settings',refresh)
    return ()=>{window.removeEventListener('focus',refresh);window.removeEventListener('cw-scroll-settings',refresh)}
  },[ready,update])
  useLayoutEffect(()=>attachRails(en,(x,y)=>{
    if(!asked.current){asked.current=true;ask({x,y})}
  }),[en])
  useLayoutEffect(()=>{
    let input:'mouse'|'pad'|undefined
    const sync=()=>{
      const always=mode==='always'||(mode==='auto'&&(forced===true||input==='mouse'||
        (!input&&forced==null&&matchMedia('(pointer:fine)').matches)))
      document.documentElement.dataset.rails=always?'always':'scroll'
      setAlwaysVisible(always)
    }
    const device=(type:typeof input)=>{if(type!==input){input=type;sync()}}
    let lastFine=-Infinity
    function wheel(e:WheelEvent){
      if(e.ctrlKey||e.metaKey||mode!=='auto')return
      const gap=Math.abs(e.deltaY||e.deltaX)
      // WebView2 scales wheel ticks with desktop DPI (e.g. 120 becomes
      // 164.999995). Keep an ongoing precision gesture through its faster tail.
      if(e.deltaMode){device('mouse');return}
      if(!gap)return
      const precise=!!(e.deltaX&&e.deltaY)||gap<36||Math.abs(gap-Math.round(gap))>.01
      if(precise){lastFine=e.timeStamp;device('pad')}
      else if(e.timeStamp-lastFine>180)device('mouse')
    }
    function pointer(e:PointerEvent){
      if(e.pointerType==='touch'||e.pointerType==='pen')device('pad')
      else if(e.pointerType==='mouse'&&(e.type==='pointerdown'&&(!input||e.button===1)))device('mouse')
    }
    sync()
    if(mode==='auto'&&forced!==true){
      window.addEventListener('wheel',wheel,{capture:true,passive:true})
      window.addEventListener('pointerdown',pointer,true)
    }
    return ()=>{
      window.removeEventListener('wheel',wheel,true)
      window.removeEventListener('pointerdown',pointer,true)
      delete document.documentElement.dataset.rails
    }
  },[forced,mode])
  const name=en?'Scroll bars':'滚动条'
  return {
    prompt:prompt?<Choices {...prompt} mode={mode} done={save} en={en}/>:null,
    setting:<fieldset className="cw-rail-settings">
      <legend>{name}</legend>
      <div className="cw-rail-modes">
        {options.map(([key,zh,english])=><button key={key} type="button"
          className="cw-live-button" aria-pressed={mode===key} onClick={()=>save(key)}>
          {mode===key&&<Check size={15}/>}{key==='auto'?(en?'Automatic':'自动'):en?english:zh}
        </button>)}
      </div>
      <small role="status">{mode==='auto'?(en?'Mouse or trackpad · ':'跟随系统与输入设备 · '):''}
        {alwaysVisible?(en?'Always visible':'当前常显'):(en?'Hidden when idle':'停止滚动后隐藏')}</small>
      {error&&<small role="alert">{en?'Could not save. This change lasts until you exit.':'未能保存，本次使用仍然生效。'}</small>}
    </fieldset>
  }
}
