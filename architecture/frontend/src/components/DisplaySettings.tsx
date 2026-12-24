import {useEffect, useLayoutEffect, useRef, useState} from 'react'
import {Eye, Monitor, Sun, Moon, Droplets, SunMedium, Scaling} from 'lucide-react'
import type {Act, Control} from '../liveControls'
import {PersonalSettings} from './PersonalBackground'
import './displaySettings.css'

export type DisplayState = {
  material: 'light'|'classic'|'glass'
  follow_system: boolean
  eye_enabled: boolean
  wallet_auto_transfer: boolean
  warmth: number
  opacity: number
  ui_scale: number
  scale_auto: boolean
}

const levels=[80,90,100,110,125,150,175,200]
export function ScaleChoice({value,auto,onSelect,en=false}:{
  value:number;auto?:boolean;onSelect:(v:number|'auto')=>void;en?:boolean
}){
  return <select className="cw-live-field" aria-label={en?'Scale':'界面缩放'} value={auto?'auto':value}
    onChange={e=>onSelect(e.target.value==='auto'?'auto':Number(e.target.value))}>
    <option value="auto">{en?'Auto':'自动'}{auto?' · '+value+'%':''}</option>
    {levels.map(n=><option value={n} key={n}>{n}%</option>)}
  </select>
}

type WindowsBridge = {native_call:(key:string,data:{value:number})=>Promise<{accepted?:boolean;reason?:string}>}
let pendingAlpha:number|undefined
let busy=false
// One desktop update in flight. A rapid drag only replaces the next preview.
export async function setWindowAlpha(value:number){
  const api=window.pywebview?.api as unknown as WindowsBridge|undefined
  if(!api)return
  pendingAlpha=value
  if(busy)return
  busy=true
  try{
    while(pendingAlpha!==undefined){
      const amount=pendingAlpha
      pendingAlpha=undefined
      const result=await api.native_call('window_opacity',{value:amount})
      if(result?.accepted===false)throw new Error(result.reason||'窗口透明度未生效')
    }
  }catch(e){
    window.dispatchEvent(new CustomEvent('cw-display-error',{detail:e instanceof Error?e.message:'窗口透明度未生效'}))
  }finally{busy=false}
}
function applyWarmth(enabled:boolean,level:number){
  const root=document.documentElement
  root.toggleAttribute('data-eye',enabled)
  if(enabled)root.style.setProperty('--cw-warmth',String(level/100))
  else root.style.removeProperty('--cw-warmth')
}
export function useDisplay(view:Partial<DisplayState>|undefined,primary:boolean,notify:(s:string)=>void){
  const enabled=view?.material==='light' && view.eye_enabled===true
  const amount=view?.opacity
  useLayoutEffect(()=>applyWarmth(enabled,view?.warmth??45),[enabled,view?.warmth])
  useEffect(()=>{
    const report=(e:Event)=>notify((e as CustomEvent<string>).detail)
    window.addEventListener('cw-display-error',report)
    return ()=>window.removeEventListener('cw-display-error',report)
  },[notify])
  useEffect(()=>{
    if(primary&&amount!=null)void setWindowAlpha(amount)
  },[primary,amount])
}

function Adjustment({label,value,min=0,apply,preview,disabled=false}:{
  label:string;value:number;min?:number;apply:(n:number)=>void;preview:(n:number)=>void;disabled?:boolean
}){
  const [draft,update]=useState<number|null>(null)
  const held=useRef(false)
  const frame=useRef(0)
  const restore=useRef(()=>{})
  restore.current=()=>{if(held.current){held.current=false;preview(value);update(null)}}
  useEffect(()=>{if(disabled)restore.current()},[disabled])
  useEffect(()=>()=>{cancelAnimationFrame(frame.current);restore.current()},[])
  const finish=(commit:boolean,n:number)=>{
    cancelAnimationFrame(frame.current)
    if(!held.current)return
    held.current=false
    update(null)
    preview(commit?n:value)
    if(commit)apply(n)
  }
  return <label className="cw-display-slider">
    <span>{label}</span><output>{draft??value}%</output>
    <input type="range" aria-label={label} disabled={disabled} min={min} max={100} step={1} value={draft??value}
      onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);held.current=true}}
      onChange={e=>{
        const n=e.currentTarget.valueAsNumber
        if(!held.current){preview(n);apply(n);return}
        update(n)
        cancelAnimationFrame(frame.current)
        frame.current=requestAnimationFrame(()=>preview(n))
      }}
      onPointerUp={e=>finish(true,e.currentTarget.valueAsNumber)}
      onLostPointerCapture={e=>finish(false,e.currentTarget.valueAsNumber)}
      onPointerCancel={e=>finish(false,e.currentTarget.valueAsNumber)}/>
  </label>
}

export function DisplaySettings({node,act}:{node:Control;act:Act}){
  const d=node.display!
  const active=d.follow_system?'system':d.material
  const light=d.material==='light'
  const change=(field:string,value:unknown)=>void act(node.id,'set',{[field]:value})
  return <section data-role="panel" className="cw-display" aria-label="外观与显示">
    <section>
      <h3><Monitor size={17}/>外观</h3>
      <div className="cw-display-modes">
        {([['system','跟随系统',Monitor],['light','日间',Sun],['classic','夜间',Moon],['glass','液态玻璃',Droplets]] as const).map(([key,label,Icon])=>
          <button className="cw-live-button" key={key} aria-pressed={active===key} onClick={()=>change('material',key)}><Icon size={15}/>{label}</button>)}
      </div>
      <p>{d.follow_system?'当前为'+(light?'日间':'夜间')+'，随 Windows 外观切换。':'选「跟随系统」可自动切换日间与夜间。'}</p>
      <div className="cw-display-rule"/>
      <h3><Scaling size={17}/>界面缩放
        <ScaleChoice value={d.ui_scale} auto={d.scale_auto} onSelect={v=>change('scale',v)}/>
      </h3>
      <p>自动模式会在松开窗口边缘后，按窗口宽度调节大小。</p>
    </section>
    <section>
      <h3><Eye size={17}/>护眼模式
        <button type="button" className="cw-live-button" role="switch" aria-label="护眼模式" aria-checked={light&&d.eye_enabled} disabled={!light}
          onClick={()=>change('eye_enabled',!d.eye_enabled)}>
          {light?(d.eye_enabled?'已开启':'已关闭'):(d.eye_enabled?'已暂停':'仅日间')}<span className="cw-switch-track"/>
        </button>
      </h3>
      <p>{light?'为日间界面加一层暖色，不改变游戏画面。':'切换至日间即可使用，夜间和液态玻璃保持原色。'}</p>
      {light&&d.eye_enabled&&<Adjustment label="暖色强度" value={d.warmth} preview={n=>applyWarmth(true,n)} apply={n=>change('warmth',n)}/>}
      <div className="cw-display-rule"/>
      <h3><SunMedium size={17}/>软件透明度</h3>
      <Adjustment label="窗口不透明度" min={35} value={d.opacity} preview={n=>void setWindowAlpha(n)} apply={n=>change('opacity',n)}/>
      <p>调低可透出窗口后的画面，100% 为完全不透明。</p>
    </section>
    <PersonalSettings auto={d.wallet_auto_transfer} toggle={()=>change('wallet_auto_transfer',!d.wallet_auto_transfer)} />
  </section>
}
