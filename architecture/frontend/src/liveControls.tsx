import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react"
import { Search, Inbox, Info, Check, ChevronRight, Circle, Shield, Crown, FastForward, ShieldCheck,Sparkles,Coins,Gem,Hammer,Swords,Flame,Clock,Trees,Wallet,MousePointer2,Users,Compass,Droplets,Dog,Wand2,Zap,Hourglass } from "lucide-react"

const FEATURE_ICONS: Record<string, typeof Shield> = {
  god_mode: Crown,
  infinite_stamina: FastForward,
  citizens_invulnerable: ShieldCheck,
  ruler_no_cooldown: Sparkles,
  free_spend: Coins,
  full_coins: Coins,
  full_gems: Gem,
  invulnerable_walls: Shield,
  super_build: Hammer,
  pike_durability: Swords,
  ninja_durability: Swords,
  berserker_durability: Swords,
  catapult_safe: Flame,
  day_night_pause: Clock,
  preserve_camps: Trees,
  treasury_link: Wallet,
  wallet_capacity: Wallet,
  mouse_pointer: MousePointer2,
  fast_beggars: Users,
  archers_no_queue: Compass,
  worker_courage: Hammer,
  fast_coins: Coins,
  coins_stay_dry: Droplets,
  campaign_dog_protect: Dog,
  hermit_protect: Wand2,
  companion_anti_steal: Dog,
  mount_skill_no_cd: Zap,
  skull_island_timer_freeze: Hourglass,
}
export function flatten(nodes:Control[]):Control[]{return nodes.flatMap(n=>[n,...flatten(n.children??[])])}
type Shape = { stipple?:string; px?:number;face?:string; kind: string; coordinates: number[]; fill?: string; outline?: string; width?: string; text?: string; anchor?: string; font?: string; image?: string; start?: string; extent?: string; dash?: string }
type Row = { branch?:boolean; expanded?:boolean; id: string; values: string[]; image?: string }

import {DisplaySettings,type DisplayState} from './components/DisplaySettings'

export interface Control {
  display?:DisplayState
  id: string
  type: string
  label: string
  accessibleName?:string
  report?: {title:string; subtitle:string; metrics:[string,string,string][]; groups:[string,string][]}
  description?: string
  keyhint?: string
  slots?:string[]
  spans?:{text?:string;image?:string;child?:Control;index?:string;link?:boolean;tags?:string[]}[]
  role?:string
  release?:boolean
  scroll?:boolean
  binding?:string
  hint?:string
  uncertain?:boolean
  displayOptions?:string[]
  group?:string
  lanes?:number
  items?:{key:string;title:string;accent?:string;detail?:string[];count?:number;span?:number;lane?:number}[]
  feature?: string
  active?: boolean
  recommended?:boolean
  preview?:string
  hover?:boolean
  disabled?: boolean
  readonly?: boolean
  masked?: boolean
  value?: string | number | boolean | string[]
  children?: Control[]
  action?: Control
  row?: boolean
  columns?: string[]
  rows?: Row[] | [string, string][]
  options?: string[] | [number | string, string][]
  minimum?: number
  maximum?: number
  step?: number
  bands?: [number, string][]
  shapes?: Shape[]
  width?: number
  height?: number
  offset?: [number, number]
  background?: string
  clickable?: boolean
  image?: string
}

export type Act = (id: string, action: string, value?: unknown) => Promise<unknown>

function controlKey(event: KeyboardEvent, node: Control, act: Act) {
  if(event.nativeEvent.isComposing || (event.key==="Escape" && event.currentTarget.closest("dialog,.cw-standalone")))return
  const key = event.key === "Enter" ? "Return" : event.key.replace(/^Arrow/, "")
  if(event.ctrlKey&&["s","y"].includes(key.toLowerCase())&&node.type==="canvas"){
    event.preventDefault()
    void act(node.id,"key","Control-"+key.toLowerCase())
  } else if (event.ctrlKey && key.toLowerCase() === "z") {
    event.preventDefault()
    void act(node.id, "key", "Control-z")
  } else if (["Return", "Escape", "Up", "Down", "Left", "Right", "Home", "End", "Delete"].includes(key)) {
    if (node.type !== "entry" && node.type !== "text") event.preventDefault()
    void act(node.id, "key", key)
  }
}

function NativeField({ node, act }: { node: Control; act: Act }) {
  const canonical = String(node.value ?? "")
  const [draft, setDraft] = useState(canonical)
  const pending = useRef(canonical)
  const composing = useRef(false)
  const editing = useRef(false)
  useEffect(() => {
    if (!editing.current) {
      setDraft(canonical)
      pending.current = canonical
    }
  }, [canonical])
  const send = (next: string) => {
    if(composing.current)return
    if (next !== pending.current) {
      pending.current = next
      return act(node.id, "set", next)
    }
  }
  useEffect(() => {
    if (!editing.current || draft === pending.current) return
    const timer = window.setTimeout(() => { void send(draft) }, 90)
    return () => window.clearTimeout(timer)
  // The value being edited is local until the native control accepts it.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft])
  const props = {
    "aria-label": node.accessibleName || node.hint || node.label || undefined,
    placeholder:node.hint,
    className: "cw-live-field",
    value: draft,
    readOnly: node.readonly || node.disabled,
    onFocus: () => { editing.current = true },
    onCompositionStart:()=>{composing.current=true},
    onCompositionEnd:(event:React.CompositionEvent<HTMLInputElement|HTMLTextAreaElement>)=>{composing.current=false;void send(event.currentTarget.value)},
    onBlur: (event:React.FocusEvent<HTMLInputElement|HTMLTextAreaElement>) => { composing.current=false; editing.current = false; void send(event.currentTarget.value) },
    onKeyDown: (event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if(composing.current || event.nativeEvent.isComposing)return
      if(event.key==='Escape'&&node.hint&&draft){
        event.stopPropagation()
        event.preventDefault()
        setDraft('')
        void send('')
      }else if(event.ctrlKey && event.key==='Enter' && node.type==='text'){
        event.preventDefault()
        void Promise.resolve(send(draft)).then(()=>act(node.id,'key','Control-Return'))
      } else if (event.key === "Enter" && node.type === "entry") {
        event.preventDefault()
        void Promise.resolve(send(draft)).then(() => act(node.id, "key", "Return"))
      } else if (event.key === "Escape" || /^Arrow(Up|Down)$/.test(event.key)) {
        if(node.hint)void send(draft)
        controlKey(event, node, act)
      }
    },
  }
  return node.type === "text"
    ? <textarea {...props} rows={node.disabled ? 10 : 4} onChange={event => {setDraft(event.target.value);void send(event.target.value)}} />
    : <input {...props} type={node.masked ? "password" : "text"} onChange={event => {
        setDraft(event.target.value)
        // Search-as-you-type is coalesced by the timer. Other edits keep their
        // original ordering relative to the next command.
        if(!node.hint||!editing.current)void send(event.target.value)
      }}/>
}

function NativeRange({ node, act }: { node: Control; act: Act }) {
  const [value, setValue] = useState(Number(node.value))
  const editing = useRef(false)
  useEffect(() => { if (!editing.current) setValue(Number(node.value)) }, [node.value])
  return <label className="cw-live-range" data-range={node.role}>
    {node.label && <span>{node.label}</span>}
    <input type="range" aria-valuetext={node.role==='volume'?(node.options as [number,string][])[value]?.[1]:undefined} aria-label={node.accessibleName||node.label||undefined} min={node.minimum} max={node.maximum} step={node.step}
      value={value} disabled={node.disabled} onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId);editing.current = true }}
      onChange={event => {
        const amount = Number(event.target.value)
        setValue(amount)
        if (!editing.current) void act(node.id, "set", amount)
      }}
      onPointerUp={event => {
        if(!editing.current)return
        editing.current = false
        void act(node.id, "set", Number(event.currentTarget.value))
      }}
      onPointerCancel={() => { editing.current = false; setValue(Number(node.value)) }}
      onLostPointerCapture={()=>{if(editing.current){editing.current=false;setValue(Number(node.value))}}} />
    <output className="tabular-nums">{node.role==='volume'?(node.options as [number,string][])[value]?.[1]:value}</output>
  </label>
}

function MenuPicker({node,act}:{node:Control;act:Act}){
  const options=node.options as [number,string][]
  const index=options.findIndex(([,text])=>text===node.label)
  const current=options[index]?.[0]
  if(node.role==='volume'&&index>=0){
    return <NativeRange node={{...node,type:'range',label:'',value:index,minimum:0,maximum:options.length-1,step:1}}
      act={(id,_action,amount)=>act(id,'menu',options[Number(amount)][0])}/>
  }
  return <select className="cw-live-field cw-picker" aria-label={node.accessibleName||node.label} title={node.label}
      value={current??''} disabled={node.disabled||!options.length}
      onChange={e=>void act(node.id,'menu',Number(e.currentTarget.value))}>
    {current===undefined&&<option disabled value="">{node.label||'—'}</option>}
    {options.map(([key,text])=><option key={key} value={key}>{text}</option>)}
  </select>
}

function NativeCanvas({ node, act }: { node: Control; act: Act }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const pendingMove = useRef(0)
  useEffect(()=>()=>cancelAnimationFrame(pendingMove.current),[])
  const width = node.width ?? 1
  const height = node.height ?? 1
  useEffect(() => {
    const context = ref.current?.getContext("2d")
    if (!context) return
    let stopped = false
    const assets = new Map<string, HTMLImageElement>()
    const images = [...new Set((node.shapes ?? []).map(shape => shape.image).filter(Boolean) as string[])]
    const drawing = () => {
      if (stopped) return
      context.setTransform(1, 0, 0, 1, 0, 0)
      context.fillStyle = node.background || "#141b28"
      context.fillRect(0, 0, width, height)
      context.translate(-(node.offset?.[0] ?? 0), -(node.offset?.[1] ?? 0))
      for (const shape of node.shapes ?? []) {
        const [x, y, x2, y2] = shape.coordinates
        const color = shape.fill || "#d7e1ef"
        context.beginPath()
        context.fillStyle = color
        context.strokeStyle = shape.outline || color
        context.lineWidth = Number(shape.width) || 1
        context.setLineDash((shape.dash ?? "").split(" ").map(Number).filter(Number.isFinite).filter(value => value > 0))
        if (shape.kind === "text") {
          const size = shape.px || Math.abs(Number(shape.font?.match(/(?:^|\s)(-?\d+)(?:\s|$)/)?.[1])) || 13
          context.font = `${shape.font?.includes("bold") ? 600 : 400} ${size}px "${shape.face??"Microsoft YaHei UI"}","Microsoft YaHei UI", sans-serif`
          context.textBaseline = shape.anchor?.startsWith("n") ? "top" : shape.anchor?.startsWith("s") ? "bottom" : "middle"
          context.textAlign = shape.anchor?.endsWith("w") ? "start" : shape.anchor?.endsWith("e") ? "end" : "center"
          for (const [line, value] of (shape.text ?? "").split("\n").entries()) context.fillText(value, x, y + line * size * 1.2)
          continue
        }
        if (shape.kind === "image") {
          const image = assets.get(shape.image ?? "")
          if (image) {
            const a = shape.anchor ?? "center"
            context.drawImage(image, x - (a.endsWith("w") ? 0 : a.endsWith("e") ? image.width : image.width / 2),
              y - (a.startsWith("n") ? 0 : a.startsWith("s") ? image.height : image.height / 2))
          }
          continue
        }
        if (shape.kind === "rectangle") context.rect(x, y, x2 - x, y2 - y)
        else if (shape.kind === "oval" || shape.kind === "arc") {
          const angle = -Number(shape.start || 0) * Math.PI / 180
          const extent = Number(shape.extent || 360) * Math.PI / 180
          context.ellipse((x + x2) / 2, (y + y2) / 2, Math.abs(x2 - x) / 2, Math.abs(y2 - y) / 2, 0, angle, angle - extent, true)
        } else {
          context.moveTo(x, y)
          for (let i = 2; i + 1 < shape.coordinates.length; i += 2) context.lineTo(shape.coordinates[i], shape.coordinates[i + 1])
          if (shape.kind === "polygon") context.closePath()
        }
        if (shape.fill && shape.kind !== "line") {
          context.globalAlpha=shape.stipple?.startsWith("gray")?Number(shape.stipple.slice(4))/100:1
          context.fill()
          context.globalAlpha=1
        }
        if (shape.outline || shape.kind === "line") context.stroke()
      }
    }
    if (!images.length) drawing()
    else void Promise.all(images.map(source => new Promise<void>(resolve => {
      const image = new Image()
      image.onload = () => { assets.set(source, image); resolve() }
      image.onerror = () => resolve()
      image.src = source
    }))).then(drawing)
    return () => { stopped = true }
  }, [node, width, height])
  const pointer = (event: PointerEvent<HTMLCanvasElement>, type: string) => {
    const rect = event.currentTarget.getBoundingClientRect()
    const unit = (value: number) => Math.min(1, Math.max(0, value))
    const point = [type, unit((event.clientX - rect.left) / rect.width), unit((event.clientY - rect.top) / rect.height)]
    if (type === "B1-Motion" || type==="Motion") {
      cancelAnimationFrame(pendingMove.current)
      pendingMove.current = requestAnimationFrame(() => { pendingMove.current=0; void act(node.id, "pointer", point) })
    } else {
      cancelAnimationFrame(pendingMove.current)
      if(type==='ButtonRelease-1'&&pendingMove.current&&event.type==='pointerup'&&event.currentTarget.closest('[data-page=layout]')){
        void act(node.id,'pointer',['B1-Motion',point[1],point[2]])
      }
      pendingMove.current=0
      void act(node.id, "pointer", point)
    }
  }
  if (width < 8 || height < 8) return null
  return <canvas ref={ref} width={width} height={height} className="cw-live-canvas" data-preview={node.preview}
    onWheel={node.scroll?e=>{e.stopPropagation();void act(node.id,'scroll',e.deltaY<0?1:-1)}:undefined}
    onPointerEnter={node.hover ? e=>pointer(e,'Enter'):undefined}
    onPointerLeave={node.hover ? e=>pointer(e,'Leave'):undefined}
    aria-label={node.accessibleName||node.label||undefined} tabIndex={node.clickable ? 0 : undefined}
    onPointerDown={node.clickable ? event => {
      event.currentTarget.setPointerCapture(event.pointerId)
      event.currentTarget.focus()
      pointer(event, "Button-1")
    } : undefined}
    onPointerMove={node.clickable ? event => { pointer(event,event.buttons===1?"B1-Motion":"Motion") } : undefined}
    onPointerUp={node.clickable ? event => pointer(event,'ButtonRelease-1') : undefined}
    onPointerCancel={node.clickable ? event=>pointer(event,'ButtonRelease-1'):undefined}
    onKeyDown={node.clickable ? event => controlKey(event, node, act) : undefined} />
}

function NativeTable({ node, act }: { node: Control; act: Act }) {
  const rows: Row[] = (node.rows ?? []).map(row => Array.isArray(row) ? { id: row[0], values: [row[1]] } : row)
  const select=node.role==='wheelList'||node.role==='archiveList'?'pick':'select'
  const selected = Array.isArray(node.value) ? node.value : []
  const table=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const box=table.current
    const item=box?.querySelector('tr[aria-selected="true"]')
    if(box&&item){
      const r=item.getBoundingClientRect(),b=box.getBoundingClientRect()
      if(r.top<b.top||r.bottom>b.bottom)box.scrollTop+=r.top-b.top-box.clientHeight/2
    }
  },[selected[0]])
  const current=rows.find(row=>selected.includes(row.id))?.id??rows[0]?.id
  if(!rows.length && !node.columns?.length && node.role!=='archiveList')return null
  return <div ref={table} className="cw-live-table cw-scroll" data-list={node.role} onKeyDown={event => {
    if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)&&rows.length){
      event.preventDefault()
      const buttons=table.current!.querySelectorAll<HTMLButtonElement>('button[data-record]')
      const index=Array.from(buttons).indexOf(document.activeElement as HTMLButtonElement)
      const at=event.key==='Home'?0:event.key==='End'?rows.length-1:Math.min(rows.length-1,Math.max(0,index+(event.key==='ArrowDown'?1:-1)))
      buttons[at]?.focus({preventScroll:true})
      void act(node.id,select,rows[at].id)
    } else if(event.key==='Enter'&&event.currentTarget.closest('[data-page=commands]')){
      event.preventDefault()
      void act(node.id,'key','Return')
    } else if(event.key!=="Enter"||!(event.target instanceof HTMLButtonElement))controlKey(event,node,act)
  }}>
    {!rows.length&&node.role==='archiveList'&&<div className="cw-empty"><Inbox size={24}/><span lang="zh">尚无记录</span><span lang="en">No records yet</span></div>}
    <table>
      {node.columns?.some(Boolean) && <thead><tr>{node.columns.map((col, index) => <th key={index}>
        <button type="button" onClick={() => void act(node.id, "sort", index)}>{col}</button>
      </th>)}</tr></thead>}
      <tbody>{rows.map(row => <tr key={row.id} aria-selected={selected.includes(row.id)}
        onClick={e=>{if(!(e.target as HTMLElement).closest('button'))void act(node.id,select,row.id)}}
        onDoubleClick={() => void act(node.id, "key", "Return")}>
        {row.values.map((cell, index) => <td key={index}>
          {index===0&&row.branch&&<button type="button" aria-expanded={row.expanded} onClick={()=>void act(node.id,"open",row.id)}>{row.expanded?"▾":"▸"}</button>}
          {index === 0 ? <button type="button" data-record={row.id} tabIndex={row.id===current?0:-1} onClick={() => void act(node.id, select, row.id)}>
            {row.image && <img src={row.image} alt="" />}{cell}
          </button> : <span>{cell}</span>}
        </td>)}
      </tr>)}</tbody>
    </table>
  </div>
}

export function Form({ nodes, act }: { nodes: Control[]; act: Act }) {
  return <>{nodes.map(node => <NativeControl key={node.id} node={node} act={act} />)}</>
}

function WorkspaceList({node,act}:{node:Control;act:Act}){
  const source=useRef<string|null>(null)
  const items=node.items??[]
  const choose=(key:string)=>void act(node.id,'arrange',{key,group:node.group})
  return <div data-workspace={node.role} data-lanes={node.lanes} className="v5-lanes cw-scroll">
    {node.label}
    {items.map((item,i)=><button type="button" key={item.key} aria-pressed={item.key===node.value}
      style={{borderLeftColor:item.accent,gridColumn:node.lanes===2?(item.span===2?'1/-1':String((item.lane??0)+1)):undefined}}
      onClick={()=>choose(item.key)}
      draggable onDragStart={e=>{source.current=item.key;e.dataTransfer.setData('text/plain',item.title)}}
      onDragEnd={()=>{source.current=null}}
      onDragOver={e=>{if(source.current)e.preventDefault()}}
      onDrop={e=>{
        e.preventDefault()
        const key=source.current
        if(!key||key===item.key)return
        const box=e.currentTarget.getBoundingClientRect()
        const before=e.clientY<box.y+box.height/2?item.key:items[i+1]?.key??null
        void act(node.id,'arrange',{group:node.group,key,before,lane:item.lane})
        source.current=null
      }}
      onKeyDown={e=>{
        if(!['ArrowUp','ArrowDown'].includes(e.key))return
        e.preventDefault()
        const delta=e.key==='ArrowDown'?1:-1
        const target=items[i+delta]
        if(target){
          const sibling=delta===1?e.currentTarget.nextElementSibling:e.currentTarget.previousElementSibling
          ;(sibling as HTMLElement)?.focus()
          choose(target.key)
        }
      }}>
      <strong>{item.title}</strong>
      {item.count!=null&&<small>{item.count}</small>}
      {item.detail?.map((text,j)=><span key={j}>{text}</span>)}
    </button>)}
  </div>
}

function Report({data}:{data:NonNullable<Control['report']>}){
  const {title,subtitle,metrics,groups}=data
  return <section className="cw-report cw-scroll" key={title}>
    <h3>{title}</h3>{subtitle&&<p>{subtitle}</p>}
    {!!metrics.length&&<dl>{metrics.map(([name,value,color],i)=><div key={i}><dt>{name}</dt><dd><i style={{backgroundColor:color}}/>{value}</dd></div>)}</dl>}
    {groups.map(([name,value],i)=><section key={i}><h4>{name}</h4><p>{value}</p></section>)}
  </section>
}

function tabKey(e:KeyboardEvent<HTMLDivElement>){
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return
  const tabs=Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('button:enabled'))
  if(!tabs.length)return
  e.preventDefault()
  const from=tabs.indexOf(e.target as HTMLButtonElement)
  const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(from+(e.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length
  tabs[next].focus()
  tabs[next].click()
}

function NativeControl({ node, act }: { node: Control; act: Act }) {
  const click = (e:React.MouseEvent<HTMLButtonElement>) => {
    if(node.role==='searchFocus'){
      e.currentTarget.parentElement?.querySelector<HTMLInputElement>('input')?.focus()
      return
    }
    void act(node.id, node.release?"release":"click")
  }
  const [details,setDetails]=useState(false)
  switch (node.type) {
    case 'display':return <DisplaySettings node={node} act={act}/>
    case "feature": {
      const Icon=FEATURE_ICONS[node.feature??'']??Zap
      const resource=node.feature==='full_coins'||node.feature==='full_gems'

      return <article className="cw-live-feature glass-surface" data-feature={node.feature} data-active={node.active} data-details={details} data-critical={resource||!!node.action?.disabled||!!node.uncertain||/冲突|互斥|不可逆|慎用|警告|风险|限制|无法|incompatible|conflict|cannot|warning|risk/i.test(node.description??'')}>
        <span className="v5-glyph"><Icon size={16}/></span>
        <div className="cw-live-feature-copy">
          <div className="cw-live-feature-title">{node.label}{node.keyhint && <kbd>{node.keyhint}</kbd>}{node.recommended&&<em>{/[一-龥]/.test(node.label)?"推荐":"Top"}</em>}</div>
          {node.description && <><button type="button" className="cw-detail-toggle" aria-label={node.label+(/[一-龥]/.test(node.label)?'说明':' details')} aria-expanded={details} onClick={()=>setDetails(v=>!v)}><Info size={15}/></button><div className="cw-explain"><p>{node.description}</p></div></>}
        </div>
        <div className="cw-live-actions"><Form nodes={node.children ?? []} act={act} />
          {node.action && !resource && !node.uncertain && !node.action.disabled ? <button type="button" role="switch" className="v5-switch" aria-checked={node.active} aria-label={node.label} title={node.action.label} onClick={()=>void act(node.action!.id,'click')}><span/></button> :
          node.action && <button type="button" className="cw-live-button" data-primary={!!node.children?.length}
            disabled={node.action.disabled} onClick={() => void act(node.action!.id, "click")}>{node.action.label}</button>}
        </div>
      </article>
    }
    case 'report':
      return node.report?<Report data={node.report}/>:null
    case "group":
    case "quantity":
      if(!node.role&&!node.label&&node.children?.length===1&&node.children[0].type!=='label')return <Form nodes={node.children} act={act}/>
      return <div data-role={node.role} role={node.role==='tabs'?'group':undefined} onKeyDown={node.role==='tabs'?tabKey:undefined} className={`${node.type === "quantity" ? "cw-live-quantity" : node.row ? "cw-live-row" : "cw-live-stack"}${node.role === "panel" ? " glass-surface" : ""}`}>
        {node.label && <strong>{node.label}</strong>}
        <Form nodes={node.children ?? []} act={act} />
      </div>
    case "label":
      return node.image ? <img className="cw-live-image" src={node.image} alt={node.label} /> : <p className="cw-live-label">{node.label}</p>
    case "button": {
      const shortcut=node.binding?.startsWith('remote_')&&node.keyhint&&node.label.startsWith(node.keyhint+' ')?node.keyhint:''
      return <button type="button" className="cw-live-button" onClick={click} data-cw-tip={node.label==='全岛'?'1× 按固定地标显示全岛。放大后跟随君主，拖动约 8 秒后恢复跟随，切换倍率可立即恢复。':undefined} title={node.hint} aria-label={node.hint||undefined}
        data-action={node.role==='walletConfirm'?node.role:undefined} data-release={node.release||undefined} data-binding={node.binding} disabled={node.disabled} data-active={node.active} aria-pressed={node.role==='segment'?node.active:undefined}
        data-intent={node.role==='walletConfirm'?'primary':/^(恢复整份存档|重置编号|撤销施工|移除已生成|Restore entire save|Remove spawned)/i.test(node.label)?'danger':
          /^(应用|应用布局|确认切换|生成所选|生成编组|打开所选|保存组合|试听|检查更新|Apply|Apply layout|Save combo|Preview|Play|Spawn selected|Spawn group|Check for updates|Open selected)$/i.test(node.label)?'primary':undefined}>
        {node.role==='searchFocus'?<Search size={15}/>:node.image&&<img className="cw-live-image" alt="" src={node.image}/>}
        {shortcut?<><span>{node.label.slice(shortcut.length).trim()}</span><kbd>{shortcut}</kbd></>:<>{node.label}{node.keyhint && !node.label.includes(node.keyhint) && <kbd>{node.keyhint}</kbd>}</>}
      </button>
    }
    case "toggle":
      return <button type="button" role={node.role==='radio'?'radio':'switch'} aria-checked={Boolean(node.value)} disabled={node.disabled}
        className="cw-live-button cw-live-toggle" data-active={Boolean(node.value)} onClick={click}>
        {node.role!=='radio'&&<span className="cw-switch-track" aria-hidden="true"/>}{node.value ? <Check size={14} /> : <Circle size={12} />}{node.label}{node.keyhint&&<kbd>{node.keyhint}</kbd>}
      </button>
    case "entry":
    case "text":
      return <NativeField node={node} act={act} />
    case "range":
      return <NativeRange node={node} act={act} />
    case "choice":
      return <select className="cw-live-field" aria-label={node.accessibleName||node.label||undefined} value={String(node.value ?? "")} disabled={node.disabled}
        onChange={event => void act(node.id, "set", event.target.value)}>
        {!node.value&&!(node.options as string[]).includes('')&&<option value="" disabled>—</option>}
        {(node.options as string[]).map((option,i) => <option value={option} key={option}>{(node.displayOptions?.[i]??option)||'—'}</option>)}
      </select>
    case "menu":
      if(node.role==='dropdown'||node.role==='volume')return <MenuPicker node={node} act={act}/>
      if(node.disabled)return <button className="cw-live-button" disabled>{node.label}</button>
      return <details className="cw-live-menu" onToggle={e=>{if(e.currentTarget.open)e.currentTarget.scrollIntoView({block:'nearest'})}}><summary className="cw-live-button">{node.label}<ChevronRight size={12} /></summary>
        <div className="cw-live-menu-content">{(node.options as [number, string][]).map(([id, label]) =>
          <button type="button" className="cw-live-button" key={id} onClick={event => {
            event.currentTarget.closest("details")?.removeAttribute("open")
            void act(node.id, "menu", id)
          }}>{label}</button>
        )}</div>
      </details>
    case "notebook":
      return <div className="cw-live-stack">
        <div className="cw-live-row">{(node.options as [string, string][]).map(([id, title]) =>
          <button type="button" aria-pressed={id === node.value} className="cw-live-button" key={id}
            onClick={() => void act(node.id, "select", id)}>{title}</button>
        )}</div>
        <Form nodes={node.children ?? []} act={act} />
      </div>
    case 'workspace':return <WorkspaceList node={node} act={act}/>
    case 'wheel':
      return <div className="v5-dial">
        <svg viewBox="0 0 320 320">
          <circle cx={160} cy={160} r={111} fill="none" stroke="var(--edge-strong)" strokeDasharray="3 4" />
          <circle cx={160} cy={160} r={46} fill="var(--inset-bg)" stroke="var(--edge-strong)" />
          <text x={160} y={166} fontWeight="650" fill="var(--brand-gold)" textAnchor="middle">{Number(node.value)+1} / 8</text>
        </svg>
        {node.slots?.map((caption,i)=><button key={i} aria-pressed={i===node.value}
          style={{left:(50+Math.sin(i*Math.PI/4)*35)+'%',top:(50-Math.cos(i*Math.PI/4)*35)+'%'}}
          onClick={()=>void act(node.id,'slot',i)}><small>{i+1}</small>{caption}</button>)}
      </div>
    case 'article':
      return <article className="v5-article" key={node.spans?.find(s=>s.text?.trim())?.text?.slice(0,70)}>{node.spans?.map((span,i)=>span.image?<img key={i} src={span.image} alt=""/>:
        span.child?<NativeControl key={i} node={span.child} act={act}/>:span.link?
        <button key={i} onClick={()=>void act(node.id,'link',span.index)}>{span.text}</button>:
        <span key={i} data-tags={span.tags?.join(' ')}>{span.text}</span>)}</article>
    case "tree":
    case "list":
      return <NativeTable node={node} act={act} />
    case "canvas":
      return <NativeCanvas node={node} act={act} />
    case "meter":
      return <div className="cw-live-meter" role="meter" aria-valuenow={Math.round((node.bands ?? []).reduce((sum, part) => sum + part[0], 0) * 100)}>
        {(node.bands ?? []).map(([part, color], index) => <span key={index} style={{ width: `${Math.max(0, part * 100)}%`, background: color || "var(--brand-gold)" }} />)}
      </div>
    default:
      return null
  }
}
