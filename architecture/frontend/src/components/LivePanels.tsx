import { useContext, useRef, useState, type ReactNode } from 'react'
import { motion } from 'motion/react'
import {useDialogPresence} from '../useDialogPresence'
import { Gem, Maximize2, X, ArrowUp, Castle, Coins, Crown, Eye, Hammer, MapPinned, Radio, Shield, Sparkles, Users } from 'lucide-react'
import { AlignmentMotion, PreviewPane, ControlButton, Choices } from './AlignmentControls'
import { REALMS, type RealmId } from '@/data/crownwatchData'
import { tr, type UiLang } from '@/data/i18n'
import { Form, flatten, type Act, type Control } from '../liveControls'
import {WorkshopActions, Commerce, Inspection} from './WorkshopActions'
import {Velocity} from './Velocity'
import './livePanels.css'

type Job={uid:number;name:string;x:number;percent:number;assigned:number;queued_workers:number}
export type PreviewData={
  building:{cases:Record<string,{title:string;label:string;hp?:number;max?:number;work?:number;price?:number;level?:string;currency?:number;state?:string;hermits:string[];crew?:Record<string,number>}>;title:string;hp:number;max:number;work:number;price:number;level:string;hermits:string[];
    crew:Record<string,number>;avoid:boolean;fields:string[];material:RealmId;style:string;opacity:number}
  intelligence:{flags:Record<string,boolean>;campaign:Record<string,boolean>;mode:string;jobs:Job[];
    walls:{hp:number;peak_max_hp:number}[];markers:[string,number,string][];bounds:number[];enemies:[number,boolean,number][];camps:[number,number][];
    front:{hp:number;maximum:number;distance:number;enemies:number};facilities:{stable:boolean;count:number;capacity:number}[]}
}
type Props={nodes:Control[];act:Act;lang:UiLang}
const kids=(n?:Control)=>n?.children??[]
const leaves=(list:Control[])=>flatten(list).filter(x=>x.type!=='group')

function Bar({value,total,tone}:{value:number;total:number;tone:string}){
  return <span className="v5-bar"><i style={{width:(100*value/total)+'%',background:tone}}/></span>
}

// The card composes the same examples as the gallery. No preview operation
// writes a gameplay option or changes the selected campaign.
function Building({data,lang,master,actual}:{data:PreviewData['building'];lang:UiLang;master:boolean;actual:ReactNode}){
  const realm=REALMS[data.material]??REALMS.medieval
  const [hover,setHover]=useState(false)
  const [tilt,setTilt]=useState([0,0])
  const [mode,setMode]=useState('fields')
  const animated=useContext(AlignmentMotion)
  const [scenario,setScenario]=useState('combined')
  const card=data.cases[scenario]??data.cases.combined
  const available:Record<string,boolean>={
    title:!!card.title,durability:!!card.max,work:card.work!=null,upgrade:!!card.level,
    cost:card.price!=null,hermit:!!card.hermits.length,garrison:!!card.crew
  }
  const field=(name:string)=>available[name]&&data.fields.includes(name)
  const visible=data.fields.some(field)
  const hidden=hover&&data.avoid
  const percent=Math.floor((card.hp??0)*100/(card.max||1))
  const health=percent<30?'#ff766f':percent<60?'#eebe67':'#8bd39c'
  const zh=lang==='zh'
  const options=[['fields',zh?'字段示例':'Fields'],['hud',zh?'游戏效果':'In game']] as const
  return <>
    <Choices choices={options} label={zh?'建筑卡预览':'Card preview'} selected={mode} onSelect={setMode}/>
    {mode==='fields'&&<label className="v5-line v5-state-select">
      <span>{zh?'示例状态':'Example'}</span>
      <select className="cw-live-field" value={scenario} onChange={e=>setScenario(e.target.value)}>
        {Object.entries(data.cases).map(([key,sample])=><option value={key} key={key}>{sample.label}</option>)}
      </select>
    </label>}
    {mode==='hud'?actual:<div className="v5-scene" style={{background:`radial-gradient(ellipse at top right,${realm.glow},transparent 60%),linear-gradient(${realm.skyTop},${realm.skyMid} 63%,#36482e 63%,#202f24 71%,#514032 71%,#30231d)`}}
      onMouseEnter={()=>setHover(true)} onMouseLeave={()=>{setHover(false);setTilt([0,0])}}
      onMouseMove={animated?e=>{const b=e.currentTarget.getBoundingClientRect();setTilt([((e.clientY-b.y)/b.height-.5)*-9,((e.clientX-b.x)/b.width-.5)*11])}:undefined}>
      <svg viewBox="0 0 320 60" preserveAspectRatio="none" className="v5-ridge" aria-hidden>
        <path fill="#152431" opacity=".48" d="M0 11h11v8h9v7h8v5h20V19h19v-8h10v-6h9v10h10v8h14v9h50v8h50v-8h25v-6h11v-6h11v-7h12v-8h10v10h14v7h13V14h14v46H0Z"/>
        <path fill="#1e3024" d="M0 60V36h4V20h5V10h5v10h5v16h5v14h14v-7h12v9h35v4h168v-6h15v-5h13V28h6v-8h5v8h5v18h4V32h5V12h5v20h5v12h4v16Z"/>
      </svg>
      {master&&!hidden&&visible&&<motion.div className="pixel-plaque v5-plaque" animate={{rotateX:tilt[0],rotateY:tilt[1]}}
        transition={{type:"spring",stiffness:260,damping:22}} style={{backgroundColor:realm.plaqueBg+Math.round(2.55*data.opacity).toString(16).padStart(2,'0'),borderColor:data.opacity?realm.plaqueBorder:'transparent'}}>
        {(field('title')||field('durability'))&&<div className="v5-line">
          {field('title')&&<strong style={{color:realm.plaqueTitle}}>{card.title}</strong>}
          {field('durability')&&<b>{card.hp} / {card.max} · {percent}%</b>}
        </div>}
        {field('durability')&&<Bar value={card.hp??0} total={card.max??1} tone={health}/>}
        {field('work')&&<div className="v5-line" style={{color:'#fbd289'}}><Hammer size={14}/>{zh?'施工':'Work'} {card.work!}% <Bar value={card.work!} total={100} tone="#e9ac53"/></div>}
        <div className="v5-line v5-facts">
          {field('upgrade')&&<span style={{color:'#ade799'}}><ArrowUp size={14}/>{card.level}</span>}
          {field('cost')&&<span style={{color:card.currency?'#7ee4ff':'#ffd585'}}>{card.currency?<Gem size={14}/>:<Coins size={14}/>}{card.price} {card.currency?(zh?'宝石':'gems'):''}</span>}
          {field('cost')&&card.state&&card.state!=='ready'&&<span style={{color:'#ffab88'}}>{card.label}</span>}
          {field('hermit')&&<span style={{color:'#e2b6ff'}}><Sparkles size={13}/>{card.hermits.join(' · ')}</span>}
        </div>
        {field('garrison')&&<div className="v5-line v5-facts"><Shield size={13}/>{['archers','pikemen','leaders'].map((k,i)=><span key={k}>{(zh?['弓','长兵','队长']:['Archers','Pikes','Leaders'])[i]} {card.crew!['near_'+k]}/{card.crew![k]}</span>)}</div>}
      </motion.div>}
      {(!master||hidden||!visible)&&<span className="v5-muted-stage">{!master?(zh?'HUD 已关闭':'HUD off'):hidden?(zh?'交互避让中':'Hidden during interaction'):(zh?'此状态没有已勾选的字段':'No selected fields for this example')}</span>}
    </div>}
  </>
}

function Intel({data,lang,actual}:{data:PreviewData['intelligence'];lang:UiLang;actual:ReactNode}){
  const [view,setView]=useState('summary')
  const zh=lang==='zh'
  const {front,jobs,facilities,flags}=data
  const [pulse,setPulse]=useState(0)
  return <>
    <Choices choices={[[ 'summary',zh?'完整示例':'Full example'],['live',zh?'按开关预览':'As configured']]} label={zh?'情报预览':'Preview'} selected={view} onSelect={setView}/>
    {view==='live'?actual:<div className="v5-intel">
      <div className="v5-front">
        <div className="v5-line"><b><Shield size={15}/>{zh?'右侧前沿':'Right flank'}</b><b>{front.hp} / {front.maximum}</b></div>
        <Bar value={front.hp} total={front.maximum} tone="#ff986d"/>
        <div className="v5-line">{zh?`敌群 ${front.enemies} · 距离 ${front.distance}`:`${front.enemies} enemies · ${front.distance} away`}
          <button onClick={()=>setPulse(t=>t+1)}><Radio size={14}/>{zh?'预警波':'Pulse'}</button>
        </div>
        {pulse>0&&<i className="v5-warning" key={pulse}/>}
      </div>
      <b><Hammer size={14}/>{zh?'施工与工匠':'Construction'}</b>
      {jobs.map((job,i)=><div key={job.uid}>
        <div className="v5-line"><span>{i===0?(zh?'视野内':'Visible'):job.x<0?'←':'→'} {tr(job.name,lang)}</span>
          <span>{job.percent}%</span>
          <span style={{color:job.assigned?'#a1dfb3':'#ffc178'}}><Users size={13}/>{job.assigned}{job.queued_workers?` + ${job.queued_workers} ${zh?'在途':'incoming'}`:''}</span>
        </div>
        <Bar value={job.percent} total={100} tone="#eac17c"/>
      </div>)}
      <div className="v5-line">{facilities.map(f=><span key={String(f.stable)}><Castle size={14}/>{f.stable?tr('马厩',lang):tr('农庄',lang)} {f.count}/{f.capacity}</span>)}</div>
      <div className="v5-line"><span>{zh?'坐骑技能':'Mount'}</span><span style={{color:'#9de7bd'}}>{zh?'就绪':'Ready'}</span><span>{zh?'冷却中':'Cooldown'}</span></div>
      <div className="v5-forecast">
        <b><MapPinned size={14}/>{zh?'岛屿地标与敌情':'Landmarks and threats'}</b>
        <div className="v5-coast">{data.markers.map(([name,x,color])=><span key={x} style={{left:((x-data.bounds[0])/(data.bounds[1]-data.bounds[0])*100)+'%',borderColor:color}}>
          {name}{data.camps.find(([at])=>x===at)?.[1]}</span>)}
          {data.enemies.map(([x,large])=><i key={x} style={{left:((x-data.bounds[0])/(data.bounds[1]-data.bounds[0])*100)+'%',scale:large?1.5:1}}/>)}
        </div>
        <div className="v5-line">{data.walls.map((wall,i)=><span key={i}>{i?'→':'←'} {wall.hp}/{wall.peak_max_hp}</span>)}</div>
      </div>
      <div className="v5-report">
        <div className="v5-line"><b>{zh?'第 1 岛 · 第 18 天':'Island 1 · Day 18'}</b><span>{zh?'夜战结束 · 74 秒':'Battle ended · 74s'}</span></div>
        <div>{zh?'峰值 9 · 击杀 9 · 弓手阵亡 1':'Peak 9 · Kills 9 · 1 archer lost'}</div>
        <div><Sparkles size={14}/>{zh?'弓箭手祝福 · 剩余 2 天':'Archer blessing · 2 days left'}</div>
      </div>
      <small>{zh?'仅展示示例，不会改变游戏设置':'Example only. Game settings are unchanged.'}</small>
    </div>}
    {view==='live'&&!Object.values(flags).some(Boolean)&&<p className="v5-hint">{zh?'开启左侧项目可预览对应情报。':'Enable a layer to see it in the preview.'}</p>}
  </>
}

function GamePreview({canvas,act,lang}:{canvas:Control;act:Act;lang:UiLang}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [open,setOpen]=useState(false)
  const present=useDialogPresence(dialog,open)
  return <div className="v5-game-sample">
    <Form nodes={[canvas]} act={act}/>
    <button className="cw-live-button" onClick={()=>setOpen(true)}>
      <Maximize2 size={13}/>{lang==='zh'?'放大预览':'Enlarge'}
    </button>
    <dialog className="cw-live-dialog v5-zoom" ref={dialog} onCancel={e=>{e.preventDefault();setOpen(false)}} onClick={e=>{if(e.target===dialog.current)setOpen(false)}}>
      {present&&<>
        <div className="cw-live-dialog-title">
          <h2>{lang==='zh'?'游戏效果示例':'In-game preview'}</h2>
          <button className="cw-live-button" onClick={()=>setOpen(false)}><X size={15}/>Esc</button>
        </div>
        <Form nodes={[canvas]} act={act}/>
      </>}
    </dialog>
  </div>
}

function Group({nodes,act}:{nodes:Control[];act:Act}){
  const visible=leaves(nodes)
  const heading=visible.filter(n=>n.type==='label')
  const items=visible.filter(n=>n.type!=='label')
  if(!items.length)return <Form nodes={nodes} act={act}/>
  return <div className="v5-layer glass-surface">
    {!!heading.length&&<div className="v5-legend"><Form nodes={heading} act={act}/></div>}
    <div className="v5-layer-options"><Form nodes={items} act={act}/></div>
  </div>
}
function Groups({nodes,act}:{nodes:Control[];act:Act}){
  const result:ReactNode[]=[]
  for(let i=0;i<nodes.length;i++){
    const a=nodes[i],b=nodes[i+1]
    const A=leaves([a]),B=b?leaves([b]):[]
    if(A.some(x=>x.type==='label')&&A.every(x=>x.type==='label'||x.type==='button')&&B.some(x=>x.type==='toggle')&&!B.some(x=>x.type==='label')){
      result.push(<Group key={a.id} nodes={[a,b]} act={act}/>);i++
    }else if(A.some(x=>x.type==='toggle')&&A.every(x=>x.type==='toggle'||x.type==='label'||x.type==='button')){
      result.push(<Group key={a.id} nodes={[a]} act={act}/>)
    }else result.push(<Form key={a.id} nodes={[a]} act={act}/>)
  }
  return <div className="v5-groups">{result}</div>
}

export function OverlayPanel({id,nodes,act,lang,data,master}:{id:string;data:PreviewData;master:boolean}&Props){
  const last=nodes.at(-1)
  const [left,right]=kids(last)
  const head=nodes.slice(0,-1)
  const zh=lang==='zh'
  if(!left||!right||kids(last).length!==2)return <Form nodes={nodes} act={act}/>
  if(id==='wheel')return <div className="v5-board">
    <div className="v5-strip"><Form nodes={head} act={act}/></div>
    <div className="v5-columns v5-wheel-zone">
      <PreviewPane><Form nodes={kids(left)} act={act}/></PreviewPane>
      <PreviewPane><Form nodes={kids(right)} act={act}/></PreviewPane>
    </div>
  </div>
  const canvas=leaves([right]).find(n=>n.preview===id)
  if(!canvas)return <Form nodes={nodes} act={act}/>
  const pane=kids(right).length===1?kids(kids(right)[0]):kids(right)
  const ix=pane.findIndex(n=>n.id===canvas.id)
  if(ix===-1)return <Form nodes={nodes} act={act}/>
  const actual=<GamePreview canvas={canvas} act={act} lang={lang}/>
  const packs=(n:Control)=>leaves([n]).filter(x=>x.role==='iconPack')
  return <div className="v5-board" data-layer={id}>
    {!!head.length&&<div className="v5-strip"><Form nodes={head.slice(0,1)} act={act}/></div>}
    {head.length>1&&<div className="v5-substrip"><Form nodes={head.slice(1).reverse()} act={act}/></div>}
    <div className="v5-columns">
      <Groups nodes={kids(left)} act={act}/>
      <PreviewPane>
        <div className="v5-pane-heading"><Form nodes={pane.slice(0,ix)} act={act}/></div>
        {id==='hud'?<Building data={data.building} lang={lang} master={master} actual={actual}/>:
         id==='intelligence'?<Intel data={data.intelligence} lang={lang} actual={actual}/>:actual}
        {pane.slice(ix+1).map(n=>{
          if(id==='navigation'&&packs(n).length>1)return <div key={n.id} className="v5-packs"><strong>{zh?'图标画风':'Icon style'}</strong><div><Form nodes={packs(n)} act={act}/></div>
          <Form nodes={kids(n).slice(-1)} act={act}/></div>
          return <Form nodes={[n]} act={act} key={n.id}/>
        })}
      </PreviewPane>
    </div>
  </div>
}

export function Workbench({id,nodes,act,lang}:{id:string}&Props){
  const zh=lang==='zh'
  const outer=kids(nodes[0]), list=kids(outer[0])
  if(list.length!==2||!leaves([list[0]]).some(x=>x.type==='tree'))return <Form nodes={nodes} act={act}/>
  return <div className="v5-board cw-workbench" data-workbench={id}>
    <div className="cw-align-workspace">
      <PreviewPane data-library><div className="v5-label"><MapPinned size={15}/>{id==='arena'?(zh?'单位库':'Unit library'):(zh?'本岛建筑':'On this island')}</div><Form nodes={[list[0]]} act={act}/></PreviewPane>
      <PreviewPane><div className="v5-label">{id==='arena'?<Users size={15}/>:<Hammer size={15}/>}{id==='arena'?(zh?'生成与编组':'Spawn and groups'):(zh?'建筑详情':'Building details')}</div><Inspection id={id} en={!zh} nodes={kids(list[1])} act={act}/></PreviewPane>
    </div>
    <Form nodes={[...outer.slice(1),...nodes.slice(1)]} act={act}/>
  </div>
}


export function ActionPanel({id,nodes,act,lang,glass=false}:{id:string;glass?:boolean}&Props){
  if(id==='pharaoh'&&nodes.length===1&&kids(nodes[0]).length===8){
    const [hint,...islands]=kids(nodes[0])
    return <div className="v5-board">
      <div className="v5-label"><MapPinned size={16}/><Form nodes={[hint]} act={act}/></div>
      <div className="v5-islands">{islands.map(n=><div key={n.id} className="glass-surface">
        <Form nodes={kids(n)} act={act}/>
      </div>)}</div>
    </div>
  }
  if(id==='speed'&&nodes.length===6&&[1,4].every(i=>nodes[i].type==='range')){
    return <div className="v5-board"><div className="v5-columns v5-speeds">
      {[0,3].map(i=><Velocity key={(glass?'glass:':'')+nodes[i].id} heading={nodes[i]} slider={nodes[i+1]}
        presets={kids(nodes[i+2])} act={act} npc={i===3} en={lang==='en'} glass={glass}/>)}
    </div></div>
  }
  if(id==='supply'){
    const last=nodes.findLastIndex(n=>n.type==='feature')
    if(last>=0&&last<nodes.length-1)return <>
      <Form nodes={nodes.slice(0,last+1)} act={act}/>
      <div className="v5-board v5-shop"><PreviewPane>
        <div className="v5-label"><Coins size={16}/><Form nodes={[nodes[last+1]]} act={act}/></div>
        <Commerce nodes={nodes.slice(last+2)} act={act}/>
      </PreviewPane></div>
    </>
  }
  if(['timecam','visuals','teleport','unlocks','director','decay','olympus'].includes(id)&&nodes.length===1&&kids(nodes[0]).length>1){
    return <WorkshopActions nodes={kids(nodes[0])} id={id} act={act} en={lang==='en'}/>
  }
  return <Form nodes={nodes} act={act}/>
}
