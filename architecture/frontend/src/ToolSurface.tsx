import { useScrollbars } from "./components/Scrollbars"
import { GlassScene } from "./components/GlassScene"
import { useCallback, useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { AppWindow, ArrowDownLeft, PanelsTopLeft, RefreshCw } from 'lucide-react'
import { Button } from './components/ui/button'
import { ToolPage } from './components/ToolPage'
import { flatten, type Control } from './liveControls'
import { installController } from './controllerNavigation'
import { Workbench } from './components/LivePanels'
import './toolSurface.css'

type Sheet={id:string,title:string,kind?:string,children:Control[],workspace?:boolean,workbench?:boolean}
import {useDisplay,type DisplayState} from './components/DisplaySettings'
type State=DisplayState & {dialog?:Sheet,language:string,scope:number[],notice:string,effect:boolean,ui_scale:number}
type Port={native_call:(name:string,data?:object)=>Promise<{revision?:string,view?:State,accepted?:boolean,reason?:string,error?:string,pending?:boolean}>,return_tool:()=>Promise<unknown>}
const port=()=>window.pywebview?.api as unknown as Port|undefined

export function ToolSummary({sheet,recall,english,notice,animate}:{sheet:Sheet,recall:()=>void,english:boolean,notice?:string,animate:boolean}){
  const controls=flatten(sheet.children)
  const trees=controls.filter(n=>n.type==='tree'&&n.rows?.length)
  const selection=sheet.id==='arena'?trees.at(-1):trees[0]
  const checked=controls.filter(n=>n.type==='toggle')
  const draft=sheet.id==='arena'?controls.find(n=>n.type==='label'&&/\/\s*8\D+\d+\s*\/\s*64/.test(n.label)):undefined
  const chosen=selection?.rows?.find(row=>!Array.isArray(row)&&Array.isArray(selection.value)&&selection.value.includes(row.id))
  const item=chosen&&!Array.isArray(chosen)?chosen.values.filter(Boolean).slice(0,3).join(' · '):''
  const context=controls.find(n=>n.type==='label'&&n.label?.length>3&&n.label.length<84)
  return <motion.aside className="tool-summary glass-surface" initial={animate?{y:10,opacity:0}:false} animate={{y:0,opacity:1}} transition={{type:'spring',damping:28,stiffness:390}}>
    <div className="flex items-center gap-3">
      <span className="tool-emblem"><AppWindow size={19}/></span>
      <div className="min-w-0 flex-1"><small>{english?'Editing in a separate window':'独立窗口编辑中'}</small><h2>{sheet.title}</h2></div>
      <Button variant="outline" onClick={recall}><ArrowDownLeft/>{english?'Bring back':'一键收回'}</Button>
    </div>
    <div aria-live="polite" className="tool-context">
      {draft?<strong>{draft.label}</strong>:selection ? <strong>{selection.rows?.length} {english?'items':'条记录'}</strong> :
        checked.length ? <strong>{checked.filter(c=>c.value).length} / {checked.length} {english?'enabled':'已开启'}</strong> : null}
      <span>{item||context?.label||notice||sheet.title}</span>
    </div>
  </motion.aside>
}

export function Recovery({policy,current,reason,onChange,en}:{policy:string,current:string,reason:string,onChange:(v:string)=>void,en:boolean}){
 const labels:Record<string,string>=en?{legacy:'Compatibility',native:'Native',off:'Off',waiting:'Waiting for first frame'}:{legacy:'兼容绘制',native:'原生绘制',off:'未显示',waiting:'等待首帧'}
 return <details className="tool-recovery">
  <summary className="flex items-center gap-2"><PanelsTopLeft size={16}/>HUD · {labels[current]||current}<strong>{en?'Advanced':'高级设置'}</strong></summary>
  <div className="flex flex-wrap items-center gap-2">
   <select aria-label={en?'HUD rendering':'HUD 绘制方式'} className="cw-live-field" value={policy} onChange={e=>onChange(e.target.value)}>
     <option value="auto">{en?'Recover automatically':'异常时自动恢复'}</option>
     <option value="compat">{en?'Always use compatibility':'固定兼容绘制'}</option>
   </select>
   <button className="cw-live-button" disabled={policy==='compat'} onClick={()=>onChange('retry')}><RefreshCw size={15}/>{en?'Retry now':'立即重试'}</button>
   <small>{reason}</small>
  </div>
 </details>
}

export default function ToolSurface(){
 const [view,setView]=useState<State>(),[status,setStatus]=useState('')
 const rev=useRef(''),pending=useRef(false),again=useRef(false),queue=useRef(Promise.resolve()),held=useRef(new Set<string>())
 const reduced=useReducedMotion()
 const refresh=useCallback(async()=>{
   const api=port()
   if(!api||document.hidden)return
   if(pending.current){again.current=true;return}
   pending.current=true
   try{
     const r=await api.native_call('state',{revision:rev.current})
     if(r.view){rev.current=r.revision||'';setView(r.view);document.documentElement.dataset.appearance=r.view.material}
     if(r.error)setStatus(r.error)
   }catch{setStatus('连接中断，请从主窗口收回工具。')}
   finally{pending.current=false;if(again.current){again.current=false;void refresh()}}
 },[])
 useEffect(()=>{
   const stop=installController()
   const focus=()=>{void port()?.native_call('typing',{active:!!document.activeElement?.matches('input,textarea,[contenteditable=true]')})}
   document.addEventListener('focusin',focus)
   document.addEventListener('focusout',focus)
   void refresh()
   window.addEventListener('pywebviewready',refresh)
   const timer=setInterval(refresh,550)
   return ()=>{stop();document.removeEventListener('focusin',focus);document.removeEventListener('focusout',focus);clearInterval(timer);window.removeEventListener('pywebviewready',refresh)}
 },[refresh])
 const send=useCallback((key:string,data:Record<string,unknown>)=>{
   const lock=data.action==='click'?String(data.id):''
   if(lock&&held.current.has(lock))return queue.current
   if(lock)held.current.add(lock)
   const run=async()=>{
     try{
       const r=await port()?.native_call(key,data)
       setStatus(r?.reason||r?.error||(r?.pending?'待确认…':''))
     }finally{held.current.delete(lock);void refresh()}
   }
   queue.current=queue.current.then(run,run)
   return queue.current
 },[refresh])
 const en=view?.language==='en',s=view?.dialog
 useDisplay(view,false,setStatus)
 const rails=useScrollbars(en,!!view)
 const recall=()=>void queue.current.finally(()=>port()?.return_tool())
 return <>
 {rails.prompt}
 {view?.material==="glass" && <GlassScene motion={view.effect&&!reduced} />}
 <main className="cw-standalone cw-scroll" data-ui lang={en?'en':'zh'} data-appearance-motion={view?.effect&&!reduced?'on':'off'}
  onKeyDown={e=>{if(e.key==='Escape')recall()
    if(s?.workspace&&e.ctrlKey&&['z','y','s'].includes(e.key.toLowerCase())){e.preventDefault();void send('workspace_key',{id:s.id,key:e.key.toLowerCase()})}}}>
   {s&&<ToolPage key={s.id} sheet={s} en={en} scale={view.ui_scale} standalone notice={status}
    close={()=>void send('dialog_close',{id:s.id})} swap={recall}
    act={(id,action,value)=>send('control',{id,action,value,scope:view.scope})}>
      {s.workbench?<Workbench lang={en?'en':'zh'} id={s.id} nodes={s.children} act={(id,action,value)=>send('control',{id,action,value,scope:view.scope})}/>:null}
    </ToolPage>}
    {!s&&status&&<div className="v5-status" role="status">{status}</div>}
 </main>
 </>
}
