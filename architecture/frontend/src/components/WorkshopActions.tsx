import { useLayoutEffect, useRef, useState } from 'react'
import {ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, FastForward, Pause, Rewind, RotateCcw, Snowflake, Bookmark, Camera, Clock3, Crosshair, Hammer, LandPlot, MapPinned, Search, Shield, Sun, X} from 'lucide-react'
import {Form, flatten, type Act, type Control} from '../liveControls'
import {PreviewPane} from './AlignmentControls'

type Props={nodes:Control[];act:Act;id:string;en:boolean}
const unwrap=(n:Control):Control=>n.type==='group'&&!n.role&&!n.label&&n.children?.length===1?unwrap(n.children[0]):n

// Separate independent actions from forms. Keep quantities, menus and
// confirmation controls in their original group and order.
function isAction(n:Control){
  const item=unwrap(n)
  return item.type==='button'&&item.label&&!item.image&&!item.release&&!item.role
}

function Action({node,act,transport}:{node:Control;act:Act;transport:boolean}){
  const match=node.label.match(/^(.*?)\s+【([^】]+)】$/s)
  const caption=match?.[1]||node.label
  const state=match?.[2]
  const Symbol=([
    [/镜头平移快退|pan.*fast.*left/i,ChevronsLeft],[/镜头平移慢退|pan.*slow.*left/i,ChevronLeft],
    [/镜头平移慢进|pan.*slow.*right/i,ChevronRight],[/镜头平移快进|pan.*fast.*right/i,ChevronsRight],
    [/^暂停游戏|^Pause game/i,Pause],[/^向前快进|^Fast.forward/i,FastForward],
    [/^向后放慢|^Slow down/i,Rewind],[/^恢复 1|^Reset.*speed/i,RotateCcw],[/^冻结游戏时间|^Freeze game time/i,Snowflake],
  ] as const).find(([test])=>test.test(caption))?.[1]
  const caution=/^(执行衰败模拟|直接轰塌|瞬间摧毁|摧毁最近|全岛树木秒伐|全图魔物瞬间秒杀|清空君主|Demolish|Destroy)/i.test(caption)
  return <button type="button" className="cw-live-button cw-direct" disabled={node.disabled}
    data-binding={node.binding} data-intent={caution?'danger':undefined}
    onClick={()=>void act(node.id,'click')}>
    {transport&&Symbol&&<Symbol size={18} strokeWidth={2}/>}<span>{caption}</span>{state&&<small>{state}</small>}
    {node.keyhint&&!node.label.includes(node.keyhint)&&<kbd>{node.keyhint}</kbd>}
  </button>
}

function ActionGrid({items,act,id,en,search}:{items:Control[];act:Act;id:string;en:boolean;search:boolean}){
  const categories=id==='director'?[
    [/昼夜|时间|小时|永夜|day|night|time|hour/i,'时间','Time'],
    [/魔物|血月|greed|blood moon|monster/i,'敌袭','Raids'],
    [/门|魔窟|portal|cave/i,'传送门与魔窟','Portals & caves'],
  ] as const:id==='olympus'?[
    [/木马|巨蛇|horse|serpent/i,'木马与巨蛇','Horse & serpent'],
    [/山|解救|mount|free |rescue/i,'神山','Olympus'],
  ] as const:[]
  const [chosen,setChosen]=useState(0)
  const buttons=(list:Control[])=> <div className="cw-action-grid">{list.map(n=><Action key={n.id} node={n} act={act} transport={id==='timecam'}/>)}</div>
  if(!categories.length||items.length<10||search)return buttons(items)
  const sections=[...categories.map(([,zh,english])=>en?english:zh),en?'Other actions':'岛屿与其他'].map(label=>({label,actions:[] as Control[]}))
  for(const n of items){
    const index=categories.findIndex(([test])=>test.test(n.label))
    sections[index<0?sections.length-1:index].actions.push(n)
  }
  const groups=sections.filter(group=>group.actions.length)
  if(groups.length<2)return buttons(items)
  const current=groups[chosen]??groups[0]
  return <div className="cw-browse">
    <nav>{groups.map((g,i)=><button key={g.label} className="cw-live-button" type="button" aria-pressed={g===current} onClick={()=>setChosen(i)}>{g.label}<small>{g.actions.length}</small></button>)}</nav>
    {buttons(current.actions)}
  </div>
}

function lines(nodes:Control[]){
  const result:{items:Control[];actions:boolean}[]=[]
  for(const n of nodes){
    if(isAction(n)){
      const prior=result.at(-1)
      if(prior?.actions)prior.items.push(unwrap(n))
      else result.push({items:[unwrap(n)],actions:true})
    }else if(n.row&&!n.label&&!n.role&&n.children?.length&&n.children.every(isAction)){
      result.push({items:n.children.map(unwrap),actions:true})
    }else result.push({items:[n],actions:false})
  }
  return result
}

export function WorkshopActions({nodes,act,id,en}:Props){
  const [filter,setFilter]=useState('')
  const q=filter.trim().toLowerCase()
  const [intro,...groups]=nodes
  const title=flatten([intro]).find(n=>n.type==='label')?.label
  const parts=title?.match(/^【([^】]+)】\s*(.+)$/)
  const Icon=({timecam:Camera,visuals:Sun,teleport:MapPinned,unlocks:LandPlot,director:Clock3,decay:Shield,olympus:Crosshair} as Record<string,typeof Camera>)[id]??Hammer
  const sections=groups.map(n=>({node:n,rows:lines(n.type==='group'&&!n.label&&!n.role&&(!n.row||id==='director')?n.children??[]:[n])}))
  const targets=sections.flatMap(section=>section.rows.filter(row=>row.actions).flatMap(row=>row.items))
  const matches=(n:Control)=>!q||[n.label,n.keyhint].join(' ').toLowerCase().includes(q)
  const hits=targets.filter(matches).length
  const [area,setArea]=useState(0)
  return <div className="v5-board v5-toolkit cw-actions-panel" data-kit={id}>
    <div className="cw-action-tools">
      <Icon size={17}/>{parts?<div><span>{parts[2]}</span></div>:<Form nodes={[intro]} act={act}/>}
      {targets.length>=10&&<label>
        <Search size={15}/>
        <input value={filter} placeholder={en?'Filter actions':'筛选操作'} aria-label={en?'Filter actions':'筛选操作'}
          onChange={e=>setFilter(e.target.value)}
          onKeyDown={e=>{if(e.key==='Escape'&&filter){e.preventDefault();e.stopPropagation();setFilter('')}}}/>
        <span>{filter&&hits+' / '}{targets.length}</span>
        {filter&&<button type="button" aria-label={en?'Clear':'清空'} onClick={()=>setFilter('')}><X size={14}/></button>}
      </label>}
    </div>
    {q&&!hits&&<div className="cw-empty">{en?'No matching actions.':'没有匹配的操作。'} <button type="button" className="cw-live-button" onClick={()=>setFilter('')}>{en?'Show all':'显示全部'}</button></div>}
    {sections.map(({node,rows})=>{
      // The search only narrows stand-alone shortcuts. Keep each form intact,
      // including its help, status messages and risk notices.
      if(q&&rows.some(row=>row.actions)&&rows.every(row=>!row.actions||!row.items.some(matches)))return null
      if(node.type==='label')return <Form key={node.id} nodes={[node]} act={act}/>
      const destinations=id==='teleport'&&rows.length>2&&rows.every((row,i)=>i%2?row.actions:row.items[0].type==='label')?rows.filter(r=>!r.actions):[]
      return <PreviewPane key={node.id}>
        {destinations.length>0&&!q&&<div className="cw-browse">
          <nav>{destinations.map(({items},i)=><button key={items[0].id} type="button" className="cw-live-button" aria-pressed={i===area} onClick={()=>setArea(i)}>{items[0].label}<small>{rows[i*2+1]?.items.length}</small></button>)}</nav>
        </div>}
        {rows.map(({items,actions},i)=>{
          const first=items[0]
          if(destinations.length>0&&!q&&(!actions||Math.floor(i/2)!==area))return null
          if(destinations.length&&q&&!actions&&!rows[i+1]?.items.some(matches))return null
          if(!actions&&id==='director'&&first.children?.some(n=>flatten([n]).some(f=>f.type==='entry'))){
            return <div key={first.id} className="cw-calendar"><Form nodes={first.children} act={act}/></div>
          }
          if(actions){
            const visible=items.filter(matches)
            return visible.length?<ActionGrid key={first.id} id={id} items={visible} en={en} act={act} search={!!q}/>:null
          }
          if(first.type==='label'&&!first.image&&first.label.length<35&&(i===0||rows[i+1]?.actions)){
            return <h4 key={first.id}>{i===0&&id==='timecam'&&node===groups.at(-1)&&<Bookmark size={15}/>}{first.label}</h4>
          }
          return <Form key={first.id} nodes={items} act={act}/>
        })}
      </PreviewPane>
    })}
  </div>
}

function Reveal({open,children,className}:{open:boolean;children:React.ReactNode;className:string}){
  const element=useRef<HTMLDivElement>(null)
  const prior=useRef(open)
  useLayoutEffect(()=>{
    if(open&&!prior.current){
      const el=element.current
      const animate=el?.closest('[data-appearance-motion=on]')&&!matchMedia('(prefers-reduced-motion:reduce)').matches
      el?.scrollIntoView({block:'nearest',behavior:animate?'smooth':'instant'})
    }
    prior.current=open
  },[open])
  return open?<div ref={element} className={className}>{children}</div>:null
}

export function Commerce({nodes,act}:{nodes:Control[];act:Act}){
  const last=nodes.at(-1)
  const hasTrade=!!last&&flatten([last]).some(n=>n.type==='tree')&&flatten([last]).some(n=>n.role==='choices')
  const items=hasTrade?nodes.slice(0,-1):nodes
  return <>
    <div className="cw-supply-actions"><Form nodes={items} act={act}/></div>
    <Reveal open={hasTrade} className="cw-trade"><Form nodes={last?[last]:[]} act={act}/></Reveal>
  </>
}

export function Inspection({nodes,act,id,en}:Props){
  const [subject,...body]=nodes
  if(!subject?.children||!subject.row)return <Form nodes={nodes} act={act}/>
  const fields=subject.children
  const title=flatten(fields).find(n=>n.type==='group'&&n.children?.some(c=>c.type==='label'))?.children?.[0]?.label
  const isArena=id==='arena'
  const [amount,points,group,...receipt]=body
  const controls=amount?.children
  const hasMap=group&&flatten([group]).some(n=>n.type==='canvas')
  const lineup=hasMap?receipt[0]:group
  return <div className="cw-inspector">
    <div className="cw-selection" key={title||subject.id}>
      <Form nodes={[subject]} act={act}/>
    </div>
    {isArena&&controls?.[1]?.type==='quantity'&&controls.length===6&&points&&group?<>
      <div className="cw-spawn">
        <Form nodes={controls.slice(0,3)} act={act}/>
      </div>
      <div className="cw-group-tools">
        <Form nodes={controls.slice(4)} act={act}/>
        <Form nodes={[controls[3]]} act={act}/>
      </div>
      <div className="cw-targets"><Form nodes={[points]} act={act}/></div>
      <Reveal open={!!hasMap} className="cw-point-picker"><Form nodes={[group]} act={act}/></Reveal>
      {lineup&&<div className="cw-group-status"><Form nodes={[lineup]} act={act}/></div>}
      <Form nodes={hasMap?receipt.slice(1):receipt} act={act}/>
    </>:<div className="cw-edit-controls">
      <Form nodes={body} act={act}/>
    </div>}
    <span className="sr-only" aria-live="polite">{title&&(en?'Selected ':'已选中 ')+title}</span>
  </div>
}
