import {useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode} from 'react'
import {
  AppWindow, Archive, BookOpen, Command, Gamepad2, Keyboard, Info, LayoutDashboard, MonitorCog, ScrollText,
  Search, Settings2, ShieldCheck, SlidersHorizontal, Swords, Volume2, Wallet, X, ArrowDownLeft, Stethoscope,
} from 'lucide-react'
import {Form, flatten, type Act, type Control} from '../liveControls'

type Sheet={id:string;title:string;kind?:string;children:Control[];workspace?:boolean;workbench?:boolean}
type Props={
  sheet:Sheet; en:boolean; act:Act; close:()=>void; swap?():void; notice?:string
  scale?:number; standalone?:boolean; children?:ReactNode
}
const icons:Record<string,typeof Info>={
  audio:Volume2, archive:Archive, manual:BookOpen, workspace:LayoutDashboard, about:Info,
  controller:Gamepad2, shortcuts:Keyboard, commands:Command, diagnostics:Stethoscope, memory:ShieldCheck,
  rights:ScrollText, wallet:Wallet, layout:MonitorCog, squads:Swords, staff:SlidersHorizontal,
}

function bare(n:Control):Control{
  return n.type==='group'&&!n.role&&!n.label&&n.children?.length===1?bare(n.children[0]):n
}

// Strip only anonymous layout frames. Never discard a label, action, or nested panel.
function panelsOf(nodes:Control[]):Control[]|null{
  const panels:Control[]=[]
  for(const n of nodes){
    if(n.role==='panel')panels.push(n)
    else if(n.type==='group'&&!n.label&&!n.role&&n.children){
      const inside=panelsOf(n.children)
      if(!inside)return null
      panels.push(...inside)
    }else return null
  }
  return panels
}

function Toggles({panels,act,en}:{panels:Control[];act:Act;en:boolean}){
  const [query,setQuery]=useState('')
  const input=useRef<HTMLInputElement>(null)
  const q=query.toLowerCase().trim()
  const all=flatten(panels).filter(n=>n.type==='toggle')
  function matches(n:Control){return (n.label+' '+(n.keyhint??'')).toLowerCase().includes(q)}
  function filter(n:Control,byHeading=false):Control[]{
    if(n.type==='toggle')return byHeading||matches(n)?[n]:[]
    if(!n.children)return [n]
    const children=n.children.flatMap(child=>filter(child,byHeading))
    return children.length?[{...n,children}]:[]
  }
  const visible=q?panels.flatMap(p=>{
    const heading=flatten(p.children?.slice(0,1)??[]).some(n=>n.label&&matches(n))
    const result=filter(p,heading)
    return flatten(result).some(n=>n.type==='toggle')?result:[]
  }):panels
  const clear=()=>{setQuery('');input.current?.focus()}
  return <>
    <div className="cw-filter-tools">
      <label><Search size={16}/><input ref={input} type="search" value={query}
        placeholder={en?'Find a display item':'搜索显示项'} aria-label={en?'Filter display items':'筛选显示项'}
        onKeyDown={e=>{if(e.key==='Escape'&&query){e.preventDefault();e.stopPropagation();clear()}}}
        onChange={e=>setQuery(e.target.value)}/></label>
      <span aria-live="polite">{en?'Showing ':'已开启 '}{all.filter(n=>n.value).length} / {all.length}</span>
    </div>
    <Form nodes={visible} act={act}/>
    {!visible.length&&<div className="cw-empty">{en?'No matching display items':'没有匹配的显示项'}
      <button type="button" className="cw-live-button" onClick={clear}>{en?'Show all':'显示全部'}</button>
    </div>}
  </>
}

function PageContent({kind,nodes,act,en,title}:{kind:string;nodes:Control[];act:Act;en:boolean;title:string}){
  const form=(items:Control[])=> <Form nodes={items} act={act}/>
  const root=nodes.length===1?bare(nodes[0]):undefined
  if(['memory','shortcuts','about','rights'].includes(kind)){
    const panels=panelsOf(nodes)
    if(panels?.length){
      if(kind==='shortcuts')return <Toggles panels={panels} en={en} act={act}/>
      return <div className="cw-page-grid">{form(panels)}</div>
    }
  }
  if(root?.children){
    const [first,...rest]=root.children
    if(kind==='styles'){
      const panels=panelsOf(nodes)
      if(panels?.length===2)return <div className="cw-style-editor">{form(panels)}</div>
    }
    if(kind==='manual'&&first&&rest.length){
      return <><div className="cw-manual-tools">{form([first])}</div>{form(rest)}</>
    }
    if(kind==='commands'&&first?.type==='label'&&rest.length){
      return form(rest.map(n=>n.type==='entry'?{...n,hint:en?'Find a tool or section':'搜索工具或专区'}:n))
    }
    if(['wallet','mount','staff','squads','anchor','build'].includes(kind)&&first?.children?.[0]?.type==='label'){
      const [caption,...actions]=first.children
      const waiting=flatten(rest).some(n=>n.type==='tree'&&!n.rows?.length)
      const notice=waiting&&rest.length>1?rest.at(-1):null
      const content=notice?rest.slice(0,-1):rest
      // A wallet with no live reading only exports its coin glyph. Preserve
      // every populated balance, capacity meter and transaction notice.
      const tools=kind==='wallet'?content.map(node=>{
        if(!node.children)return node
        return {...node,children:node.children.map(row=>{
          const only=row.children?.length===1?row.children[0]:undefined
          if(row.type!=='group'||row.label||row.role||only?.type!=='label'||only.label||!only.image)return row
          return {...row,role:'walletPending',row:true,label:en?'Balance and capacity unavailable':'等待读取钱袋余额和容量'}
        })}
      }):content
      return <>
        <div className="cw-task-controls">
          {caption.label!==title?<strong>{caption.label}</strong>:notice?form([notice]):<strong>{kind==='wallet'?(en?'Select a mode':'选择模式'):(en?'Current selection':'当前选择')}</strong>}{form(actions)}
        </div>
        {caption.label!==title&&notice&&form([notice])}
        {waiting&&<div className="cw-task-empty"><MonitorCog size={20}/>{en?'No objects available':'暂无可选对象'}</div>}
        {form(tools)}
      </>
    }
  }
  return form(nodes)
}

export function ToolPage({sheet,en,act,close,swap,scale=100,notice,standalone=false,children}:Props){
  const kind=sheet.workspace?'workspace':sheet.kind??(sheet.workbench?'workbench':'tool')
  const Icon=icons[kind]??Settings2
  const title=sheet.title.replace(/^Crownwatch\s*·\s*/i,'')
  const root=useRef<HTMLDivElement>(null)
  const footer=sheet.children.filter(n=>n.role==='footer')
  const nodes=sheet.children.filter(n=>n.role!=='footer')
  const context=nodes[0]
  const badge=context?.role===undefined&&context?.type==='group'&&context.row&&
    (!context.children?.length||context.children.every(n=>n.type==='label'&&!n.image))
      ?[context.label,...(context.children??[]).map(n=>n.label)].filter(Boolean).join(' · '):''
  if(badge)nodes.shift()
  const tabs=nodes.length>0&&bare(nodes[0]).role==='tabs'?nodes.shift():null
  const active=tabs?flatten([tabs]).find(n=>n.active)?.id:undefined
  useEffect(()=>{
    const page=root.current
    if(!page)return
    const start=kind==='commands'?page.querySelector('input'):page.querySelector('h2')
    start?.focus({preventScroll:true})
  },[kind,sheet.id])
  const lastTab=useRef(active)
  useLayoutEffect(()=>{
    const page=root.current
    if(!page||!active||active===lastTab.current)return
    lastTab.current=active
    const body=page.querySelector('.cw-live-dialog-body')
    if(!body)return
    body.scrollTop=0
    if(!page.closest('[data-appearance-motion=on]')||matchMedia('(prefers-reduced-motion:reduce)').matches)return
    const animation=body.animate([{opacity:.62,transform:'translateY(5px)'},{opacity:1,transform:'none'}],
      {duration:185,easing:'cubic-bezier(.2,.82,.27,1)'})
    return ()=>animation.cancel()
  },[active])
  const zoom=scale/100
  return <div ref={root} className="cw-tool" data-page={kind} lang={en?'en':'zh'}
    style={{'--tool-zoom':zoom,zoom} as CSSProperties}
    onKeyDown={e=>{
      if(e.ctrlKey&&e.key.toLowerCase()==='f'){
        const field=root.current?.querySelector<HTMLInputElement>('input[type=search],input[type=text]:not([readonly]):not([disabled])')
        if(field&&['manual','controller','commands','shortcuts','workbench'].includes(kind)){
          e.preventDefault();e.stopPropagation();field.focus();field.select()
        }
      }
      if(e.key==='Escape'){
        const menu=root.current?.querySelector<HTMLDetailsElement>('details[open]')
        if(menu){e.preventDefault();e.stopPropagation();menu.open=false;menu.querySelector('summary')?.focus()}
      }
    }}>
    <header className="cw-live-dialog-title">
      <span className="cw-tool-icon"><Icon size={20} strokeWidth={1.8}/></span>
      <h2 tabIndex={-1}>{title}</h2>
      {badge&&<span className="cw-tool-state">{badge}</span>}
      <div className="cw-live-actions">
        {swap&&<button type="button" className="cw-live-button" onClick={swap}>
          {standalone?<ArrowDownLeft size={16}/>:<AppWindow size={16}/>}
          {standalone?(en?'Dock':'收回主窗'):(en?'Separate window':'独立窗口')}
        </button>}
        <button type="button" className="cw-live-button" title={standalone?undefined:'Esc'} aria-label={en?'Close tool':'关闭工具'} onClick={close}><X size={17}/></button>
      </div>
    </header>
    {notice&&<div className="v5-status" role="status">{notice}</div>}
    {tabs&&<div className="cw-tool-tabs"><Form nodes={[tabs]} act={act}/></div>}
    <div className="cw-live-dialog-body cw-scroll">
      {children??<PageContent kind={kind} nodes={nodes} act={act} en={en} title={title}/>}
    </div>
    {!!footer.length&&<footer><Form nodes={footer} act={act}/></footer>}
  </div>
}
