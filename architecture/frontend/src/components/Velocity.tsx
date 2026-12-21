import {useContext,useRef,useState,type CSSProperties} from 'react'
import {Crown,Users} from 'lucide-react'
import {motion} from 'motion/react'
import {AlignmentMotion,PreviewPane} from './AlignmentControls'
import {GlassThumb} from './GlassDrops'
import {Form,type Control,type Act} from '../liveControls'

// A two-plane illustration. Sky and terrain stay still when motion is disabled.
function Landscape({town}:{town:boolean}){
  return <svg className="cw-terrain" viewBox="0 0 180 70" aria-hidden>
    <circle cx={town?128:99} cy="32" r="23" fill="var(--sun)"/>
    <path fill="currentColor" opacity=".12" d="M0 61 24 53 42 57 77 33 83 39 90 37 103 45 140 24 154 34 180 20V70H0Z"/>
    <path fill="currentColor" opacity=".18" d="M11 68 51 53 67 55 113 36 122 43 134 40 162 52 180 43V70H11Z"/>
    <g fill="currentColor" opacity=".8">
      {town?<g>
        <path d="M69 62V46H85V62ZM65 47 77 37 89 47ZM93 59V38H112V59ZM89 39 102 27 116 39ZM114 58V43H127V58ZM111 44 120 35 130 44ZM76 40V34H79V40ZM107 33V25H110V36Z"/>
        <path d="M137 55 139 28H145L148 55ZM137 29 142 23 147 29Z"/>
        <g className="cw-vanes"><path d="M142 31 155 18 159 22 143 32 156 45 152 49 141 33 128 46 124 42 140 31 127 18 131 14Z"/></g>
        <path fill="var(--sun)" d="M75 51h3v4h-3zm23-8h3v5h-3zm7 0h3v5h-3zm13 5h2v3h-2z"/>
      </g>:<g>
        <path d="M91 59V34H102V59ZM89 35 97 20 104 35ZM106 55V24H121V55ZM103 25 113 9 124 25ZM122 55V33H134V55ZM120 34 128 19 136 34ZM85 60V44H90V47H96V43H101V46H108V42H118V46H125V43H133V47H137V43H141V59Z"/>
        <path d="M113 12V1" stroke="currentColor"/><path d="M113 1 126 3 113 6Z" fill="var(--sun)"/>
        <path d="M110 30h2v6h-2zm5 0h2v6h-2zM95 37h2v4h-2zm32 0h2v5h-2z" fill="var(--sun)"/>
      </g>}
      <path d="M9 70 37 65 50 65 77 57 96 56 119 50 136 53 145 52 180 44V70Z" opacity=".76"/>
      {[47,56,62,84,151,159,166,175].map((x,i)=><path key={x} transform={'translate('+x+' '+(x<80?63:x<90?59:55)+') scale('+(0.45+(i*7%5)*.16)+')'} d="M-7 0 -3 -8H-6L-2 -16H-4L0 -27 4 -16H2L6 -8H3L7 0Z"/>)}
    </g>
    <path className="cw-birds" fill="none" stroke="currentColor" strokeLinecap="round" d="M52 22q3 -1 5 2 2 -4 6 -4M66 16q2 0 4 2 2 -3 5 -3M69 25l3 2 3 -3"/>
  </svg>
}

export function Velocity({heading,slider,presets,act,npc,en,glass}:{heading:Control;slider:Control;presets:Control[];act:Act;npc:boolean;en:boolean;glass:boolean}){
  const enabled=useContext(AlignmentMotion)
  const [draft,setDraft]=useState<number|null>(null)
  const confirmed=Number(slider.value)
  const amount=draft??confirmed
  const held=useRef(false)
  const ignorePointer=useRef(false)
  const snapped=useRef<number|null>(null)
  const min=slider.minimum??.5,max=slider.maximum??20
  const label=heading.children?.[0]?.label??''
  const notes=heading.children?.slice(1).filter(n=>n.label)??[]
  const result=notes[0]?.label??''
  const level=notes.length===1&&result.match(/^\[?\s*当前倍速[:：]\s*[\d.]+x\s*[（(]([^）)]+)[）)]\s*\]?$/)?.[1]
  const stops=presets.map(n=>parseFloat(n.label)).filter(Number.isFinite)
  const cancel=()=>{held.current=false;snapped.current=null;setDraft(null)}
  const commit=(n:number)=>{
    cancel()
    if(n!==confirmed)void act(slider.id,'set',n)
  }
  const trackValue=glass?confirmed:amount
  const style={'--pos':(trackValue-min)/(max-min)*100+'%','--flow-duration':Math.max(.3,2.2/trackValue)+'s'} as CSSProperties
  return <PreviewPane accent={glass?'#F5B952':npc?'#26ae9d':'#5085fc'}>
    <section className="cw-tempo" data-person={npc?'npc':'ruler'} style={style}>
      <div className="cw-speed-title">
        {!glass && <Landscape town={npc}/>}
        <strong>{npc?<Users size={16}/>:<Crown size={16}/>}{label}</strong>
        <output aria-label={label} data-editing={draft!=null}>
          <motion.span key={draft===null?confirmed:'drag'} initial={enabled?{y:4,opacity:.6}:false}
            animate={{y:0,opacity:1}} transition={{type:'spring',stiffness:520,damping:29}}>{amount.toFixed(1)}</motion.span>×
        </output>
        <span className="cw-speed-note">{draft!==null?(en?'Release to apply':'松手应用'):npc?'Ctrl + 1–9':'Alt + 1–9'}</span>
        {draft==null&&level&&<span className="cw-grade" title={result} aria-label={result}>{level}</span>}
      </div>
      {!level&&notes.map(n=><div className="cw-readback" key={n.id}><Form nodes={[n]} act={act}/></div>)}
      <div className="cw-slider">
        <span><i className={trackValue!==1&&enabled?'cw-velocity-bar':''}/></span>
        <input type="range" aria-label={label} value={amount} min={min} max={max} step={slider.step} disabled={slider.disabled}
          aria-valuetext={amount+'×'} onPointerDown={e=>{if(e.button!==0)return;ignorePointer.current=false;held.current=true;e.currentTarget.setPointerCapture(e.pointerId)}}
          onChange={e=>{
            if(ignorePointer.current)return
            const n=Number(e.target.value)
            if(!held.current){commit(n);return}
            const prev=snapped.current
            snapped.current=prev!=null&&Math.abs(n-prev)<.24?prev:stops.find(x=>Math.abs(n-x)<.11)??null
            setDraft(snapped.current??n)
          }}
          onPointerUp={e=>{ignorePointer.current=false;if(held.current)commit(snapped.current??Number(e.currentTarget.value))}}
          onPointerCancel={cancel} onLostPointerCapture={()=>{ignorePointer.current=false;cancel()}} onBlur={()=>{if(held.current)ignorePointer.current=true;cancel()}}
          onKeyDown={e=>{if(e.key==='Escape'&&held.current){e.preventDefault();ignorePointer.current=true;cancel()}}}/>
        {glass && <GlassThumb fraction={(amount-min)/Math.max(.001,max-min)} motion={enabled}/>}
      </div>
      <div className="v5-steps" role="group" aria-label={label}>
        {presets.map((n,index)=>{
          const active=parseFloat(n.label)===confirmed
          return <button key={n.id} disabled={n.disabled} aria-pressed={active} title={n.keyhint} onClick={()=>void act(n.id,'click')}>
            {active&&<motion.i layoutId={'velocity-'+slider.id} transition={enabled?{type:'spring',stiffness:510,damping:36}:{duration:0}}/>}
            <span>{n.label}</span><kbd>{n.keyhint||((npc?'Ctrl+':'Alt+')+(index+1))}</kbd>
          </button>
        })}
      </div>
    </section>
  </PreviewPane>
}
