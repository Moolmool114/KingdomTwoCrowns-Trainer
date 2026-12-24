import {useDialogPresence} from "./useDialogPresence"
import { useScrollbars } from "./components/Scrollbars"
import { useEntrance } from "./components/Entrance"
import {Scene as PersonalScene,useBackground} from './components/PersonalBackground'
import {useDisplay,ScaleChoice} from './components/DisplaySettings'
import { materials } from "@/data/appearances"
import {resizeEdges, useCaption, useFrameResize, useReducedEffects, type Resize} from "./motionTools"
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import {createPortal} from "react-dom"
import { AnimatePresence, LayoutGroup, Reorder, motion } from "motion/react"
import {
  Archive,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Coins,
  Compass,
  Crown,
  Dog,
  Droplets,
  Eye,
  EyeOff,
  FastForward,
  Flame,
  Gem,
  GripVertical,
  Hammer,
  HelpCircle,
  Hourglass,
  Info,
  Languages,
  Layers,
  LayoutGrid,
  Map as MapIcon,
  Maximize2,
  Minus,
  Moon,
  MousePointer2,
  Pin,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Shield,
  ShieldCheck,
  Sparkles,
  Sun,
  Swords,
  Trees,
  Users,
  Volume2,
  VolumeX,
  Wallet,
  Wand2,
  Wrench,
  X,
  Zap,
} from "lucide-react"
import { Switch } from "@/components/ui/switch"
import { Slider } from "@/components/ui/slider"
import { GlassScene } from "@/components/GlassScene"
import {glassBase, GlassChoice, ScrollEdges} from "@/components/GlassDrops"
import { IntegratedBlur, visibleScrollBounds } from "@/components/IntegratedBlur"
import { WelcomeWizard, type AppearanceMode, type WelcomeGate } from "@/components/WelcomeWizard"
import { AlignmentMotion, ControlButton, Quantity, Receipt, wholeNumber, wording } from "@/components/AlignmentControls"

import { TABS, REALMS, APP_META, type RealmId, type TabId } from "@/data/crownwatchData"
import { tr, type UiLang } from "@/data/i18n"
import { ToolPage } from "./components/ToolPage"
import { ToolSummary, Recovery } from "./ToolSurface"
import { Form, flatten, type Act, type Control } from "./liveControls"
import {LiveSearch,type Match} from "./components/LiveSearch"
import "./live.css"
import "./finishing.css"
import {installController} from "./controllerNavigation"
import {OverlayPanel,Workbench,ActionPanel,type PreviewData} from "./components/LivePanels"
const TAB_ICONS: Record<TabId, typeof Zap> = {
  general: Zap,
  overlays: MapIcon,
  campaign: Compass,
  challenge: Swords,
  devtools: Wrench,
}
const SECTION_TRANSITION = { duration: 0.22, ease: [0.22, 1, 0.36, 1] as const }
const SECTION_VARIANTS = {
  folded: (delay: number) => ({ height: 0, opacity: 0, transition: { ...SECTION_TRANSITION, delay } }),
  unfolded: (delay: number) => ({ height: "auto", opacity: 1, transition: { ...SECTION_TRANSITION, delay } }),
}
// Clip only during the fold so the resting card can cast its full shadow.
const GLASS_SECTION_VARIANTS = {
  folded: (delay:number) => ({...SECTION_VARIANTS.folded(delay),overflow:"hidden"}),
  unfolded: (delay:number) => ({...SECTION_VARIANTS.unfolded(delay),transitionEnd:{overflow:"visible"}}),
}
const GENERAL_SECTION_ORDER = ["speed", "ruler", "resources", "defense", "supply", "wallet", "environment", "interface"]
const UI_SCALES = [80, 90, 100, 110, 115, 125, 150, 175, 200]

// A directory marker denotes the section being read, independently of the
// number of switches turned on. Keep the clicked section even if, near the
// end of the list, the browser cannot scroll its heading all the way up.
function useSectionLocation(tab:string, glass:boolean, order:string) {
  const main=useRef<HTMLElement>(null)
  const [current,setCurrent]=useState("")
  const chosen=useRef("")
  const select=(id:string)=>{
    if(!glass)return
    chosen.current=id
    setCurrent(id)
  }
  useLayoutEffect(()=>{
    const box=main.current
    if(!glass || !box)return
    chosen.current=""
    let frame=0
    const update=()=>{
      frame=0
      const list=box.querySelectorAll<HTMLElement>("[data-columns] > [data-section]")
      const {top,bottom}=box.getBoundingClientRect()
      const anchor=top+Math.min(96,(bottom-top)*.2)
      let nearest="", distance=Infinity
      for(const row of list){
        const r=row.getBoundingClientRect()
        if(r.bottom<=top || r.top>=bottom)continue
        const id=row.dataset.section!
        if(chosen.current===id)return
        const delta=Math.max(0, r.top-anchor, anchor-r.bottom)
        if(delta<distance){nearest=id;distance=delta}
      }
      if(nearest && !chosen.current)setCurrent(nearest)
    }
    const queue=()=>{if(!frame)frame=requestAnimationFrame(update)}
    const release=()=>{chosen.current=""}
    const pick=(event:Event)=>{
      const row=(event.target as Element).closest<HTMLElement>("[data-section]")
      if(row?.dataset.section)select(row.dataset.section)
      else release()
    }
    const key=(event:KeyboardEvent)=>{
      if(["PageUp","PageDown","Home","End","ArrowUp","ArrowDown"].includes(event.key))release()
    }
    const resize=new ResizeObserver(queue)
    resize.observe(box)
    if(box.firstElementChild)resize.observe(box.firstElementChild)
    box.addEventListener("scroll",queue)
    box.addEventListener("wheel",release,{passive:true})
    box.addEventListener("touchmove",release,{passive:true})
    box.addEventListener("pointerdown",pick)
    box.addEventListener("focusin",pick)
    box.addEventListener("keydown",key)
    update()
    return ()=>{
      resize.disconnect()
      cancelAnimationFrame(frame)
      box.removeEventListener("scroll",queue)
      box.removeEventListener("wheel",release)
      box.removeEventListener("touchmove",release)
      box.removeEventListener("pointerdown",pick)
      box.removeEventListener("focusin",pick)
      box.removeEventListener("keydown",key)
    }
  },[tab,glass,order])
  return {main,current,select}
}

function hexToRgba(hex: string, alpha: number) {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

interface Section {
  id: string
  label: string
  title: string
  description: string
  accent: string
  lane:number
  span:number
  open: boolean
  children: Control[] | null
}

interface Snapshot {
  ready: boolean
  welcome?:WelcomeGate
  language: string
  sample: boolean
  scope: number[]
  dialog: { id: string; title: string; kind?:string; children: Control[]; agreement?:boolean; detached?:boolean;workspace?:boolean } | null
  tabs?: { id: string; label: string }[]
  active?: TabId
  wave?:boolean
  quiet?:boolean
  material?: AppearanceMode
  library?:boolean
  integrity?:boolean
  speeds?:number[]
  opacity?:number
  preview?:PreviewData
  locked?:boolean
  columns?:number
  enabled?:{id:string;label:string;tab:TabId;section?:string}[]
  hudPolicy?:string
  hudBackend?:[string,string]
  hud_on?:boolean
  map_on?:boolean
  wheel_on?:boolean
  sections?: Section[]
  intro?: Control[]
  version?: string
  channel?: string
  rehearsal?: boolean
  detail?: boolean
  status?: string
  notice?: string
  connected?: boolean
  effect?: boolean
  sound?: boolean
  pinned?: boolean
  appearance?: string
  ui_scale?: number
  scale_auto?: boolean
  eye_enabled?: boolean
  warmth?: number
  follow_system?: boolean
  realm?: string
  realms?: { id: string; label: string; accent: string }[]
}

type Reply = {
  delta?: {fields: Partial<Snapshot>,sections: Record<string,Section>}
  pending?:boolean
  items?:Match[]
  revision?: string
  view?: Snapshot | null
  accepted?: boolean
  reason?: string
  error?: string
  ended?: number
}
type WindowApi = {
  native_call: (method: string, data?: object) => Promise<Reply>
  set_appearance: (material: string) => Promise<unknown>
  set_ontop: (pinned: boolean) => Promise<unknown>
  toggle_maximize: () => Promise<{ maximized?: boolean }>
  minimize_window: () => Promise<unknown>
  close_window: () => Promise<unknown>
  preview_mode:()=>Promise<boolean>
  move_caption:(id:number,x:number,y:number,anchor:number,top:number)=>Promise<{ok:boolean;maximized:boolean}>
  resize_window: Resize
  is_window_maximized: () => Promise<{maximized:boolean}>
}

declare global {
  interface Window {
    pywebview?: { api?: WindowApi & { open_external_url?: (url: string) => Promise<unknown> } }
  }
}

const api = () => window.pywebview?.api

function WindowEdges({maximized, setMaximized}:{maximized:boolean; setMaximized:(value:boolean)=>void}) {
  const resizeGrip=useFrameResize(api,setMaximized)
  const [modal,setModal]=useState<HTMLDialogElement|null>(null)
  useEffect(()=>{
    // A modal makes the rest of the document inert, including the frame.
    const update=(event:Event)=>{
      if(event.target instanceof HTMLDialogElement)
        setModal(document.querySelector<HTMLDialogElement>('dialog:modal'))
    }
    document.addEventListener('toggle',update,true)
    return ()=>document.removeEventListener('toggle',update,true)
  },[])
  if(maximized)return null
  const grips=resizeEdges.map(edge=>(
    <div key={edge} className="cw-live-edge" aria-hidden="true" data-no-drag {...resizeGrip(edge)} />
  ))
  return modal?.isConnected && modal.open ? createPortal(grips,modal) : grips
}

export default function LiveApp() {
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [problem, setProblem] = useState("")


  const [maximized, setMaximized] = useState(false)

  const revision = useRef("")
  const latest = useRef<Snapshot | undefined>(undefined)
  const reading = useRef(false)
  const writes = useRef<Promise<unknown>>(Promise.resolve())
  const dialog = useRef<HTMLDialogElement>(null)

  const active = snapshot?.active ?? "general"
  const sections = snapshot?.sections ?? []
  const english = snapshot?.language === "en"
  const material = snapshot?.material ?? "light"
  const copy = (zh: string, en: string) => english ? en : zh

  const stopped=useRef(false)
  const rerun=useRef(false)
  const refresh = useCallback(async () => {
    const engine = api()
    if (stopped.current||!engine?.native_call || document.hidden) return
    if(reading.current){ rerun.current=true; return }
    reading.current = true
    try {
      const base = revision.current
      const next = await engine.native_call("state", { revision: base, incremental:true })
      if (next.ended !== undefined) {
        stopped.current=true
        setProblem(next.ended ? "Crownwatch 核心启动失败。请查看运行日志。" : "Crownwatch 核心已退出。")
        return
      }
      if (next.error) {
        setProblem(next.error)
        return
      }
      if (next.delta) {
        const old=latest.current
        if(!old||base!==revision.current){revision.current="";rerun.current=true;return}
        const {fields,sections}=next.delta
        next.view={...old,...fields}
        if(Object.keys(sections).length)
          next.view.sections=old.sections?.map(s=>sections[s.id]??s)
      }
      if (next.revision) revision.current = next.revision
      if (next.view) {
        const old=latest.current
        // A replay temporarily owns input. Keep the dashboard mounted underneath
        // so the selected tab, edits and scroll position survive the round-trip.
        if(old&&next.view.welcome?.phase==='agreement'&&next.view.welcome.replay)
          next.view={...old,...next.view}
        // Retain unchanged subtrees when a status line changes.
        if(!next.delta&&next.view.active===old?.active) for (const section of next.view.sections??[]){
          const existing=old?.sections?.find(s=>s.id===section.id)
          if(existing&&JSON.stringify(existing.children)===JSON.stringify(section.children))section.children=existing.children
        }
        latest.current = next.view
        setSnapshot(next.view)

      }
    } catch {
      setProblem("暂时无法读取 Crownwatch 状态。")
    } finally {
      reading.current = false
      if (rerun.current){rerun.current=false;void refresh()}
    }
  }, [])

  const [waiting,setWaiting]=useState(false)
  const heldActions=useRef(new Set<string>())
  const send = useCallback((method: string, data: object = {}) => {
    const op=data as {id?:string;action?:string}
    const once=method==="detach"||method==="recall"||method==="tool"||method==='command'||(method==='control'&&op.action==='click')||
      (method==='welcome'&&op.action!=='language')
    const key=method+'/'+op.id+'/'+op.action
    if(once&&heldActions.current.has(key))return writes.current
    if(once)heldActions.current.add(key)
    // The last edit in a field must reach the native control before its action button.
    const run = async () => {
      const engine = api()
      if (!engine){heldActions.current.delete(key);return}
      const timer=window.setTimeout(()=>setWaiting(true),350)
      let accepted=false
      try {
        const response = await engine.native_call(method, data)
        accepted=response.accepted===true
        setProblem(response.error ?? response.reason ?? (response.pending?"操作待确认，请查看最新状态。":response.accepted === false ? "状态已变化，请查看最新内容。" : ""))
      } catch {
        setProblem("指令待确认，请查看最新状态。")
      } finally {
        clearTimeout(timer)
        setWaiting(false)
        if(once)heldActions.current.delete(key)
      }
      void refresh()
      if(method==='welcome')return accepted
    }
    writes.current = writes.current.then(run, run)
    return writes.current
  }, [refresh])

  const act = useCallback<Act>((id, action, value) => send("control", {
    id, action, value, scope: latest.current?.scope ?? [],
  }), [send])
  const [matches,setMatches]=useState<Match[]>()
  const searchDialog=useRef<HTMLDialogElement>(null)
  const results=useDialogPresence(searchDialog,matches)
  const catalog=useRef<{key:string;items:Match[]}>({key:"",items:[]})
  const lookup=useRef<{key:string;task:Promise<Match[]>}|null>(null)
  const prepare=useCallback((key:string)=>{
    if(catalog.current.key===key)return Promise.resolve(catalog.current.items)
    if(lookup.current?.key===key)return lookup.current.task
    const task=Promise.resolve(api()?.native_call('catalogue')).then(response=>{
      if(!response?.items)return []
      if(lookup.current?.key===key)catalog.current={key,items:response.items}
      return response.items
    }).catch(()=>[]).finally(()=>{if(lookup.current?.key===key)lookup.current=null})
    lookup.current={key,task}
    return task
  },[])
  const prefetch=()=>{
    const view=latest.current
    if(view?.ready&&!view.dialog)void prepare(view.language+'/'+view.realm)
  }
  const find=useCallback(async()=>{
    const view=latest.current
    const search=document.querySelector<HTMLInputElement>('.v5-search[open] input')
    if(search){search.focus();return}
    if(document.querySelector(".v5-zoom[open]"))return
    if(view?.dialog){dialog.current?.querySelector<HTMLInputElement>('input:not([readonly])')?.focus();return}
    if(!view?.ready||document.querySelector("[data-welcome],.cw-activity[open]"))return
    const key=view.language+'/'+view.realm
    const items=await prepare(key)
    const current=latest.current
    if(!current?.ready||key!==current.language+'/'+current.realm||current.dialog||document.querySelector('dialog[open],[data-welcome]'))return
    if(!items.length){setProblem("搜索目录尚未载入");return}
    setMatches(items)
  },[prepare])
  const target=useRef<Match|null>(null)
  const choose=(m:Match)=>{
    setMatches(undefined)
    target.current=m
    if(m.command){void send('command',{id:m.command});return}
    void send('tab',{id:m.tab})
    void send('jump',{id:m.section})
  }
  useEffect(()=>{
    const goal=target.current
    if(!goal||active!==goal.tab||!sections.find(n=>n.id===goal.section)?.open)return
    const t=setTimeout(()=>{
      target.current=null
      const root=document.getElementById('cw-sec-'+goal.section)
      if(!root)return
      const node=[...root.querySelectorAll<HTMLElement>('button,article,summary')].find(el=>{
        const txt=el.innerText.split('\n')[0].trim()
        return txt.length>1&&(goal.title.startsWith(txt)||txt.startsWith(goal.title.split(' [')[0]))
      })??root
      const focus=node.matches('button,[tabindex]')?node:node.querySelector<HTMLElement>('input,button,[role=button]')
      focus?.focus({preventScroll:true})
      node.scrollIntoView({block:'center'})
      if(!reduced&&latest.current?.effect)node.animate([{outline:'2px solid var(--brand-gold)'},{outline:'2px solid transparent'}],{duration:1450})
    },270)
    return ()=>clearTimeout(t)
  },[snapshot])
  const tool = useCallback((id: string) => { void send("tool", { id }) }, [send])

  useEffect(() => {
    void refresh()
    window.addEventListener("pywebviewready", refresh)
    window.addEventListener("cw-window-state",refresh)
    const timer = window.setInterval(refresh, 550)
    document.addEventListener('visibilitychange',refresh)
    return () => {
      window.clearInterval(timer);document.removeEventListener('visibilitychange',refresh)
      window.removeEventListener("pywebviewready", refresh)
      window.removeEventListener("cw-window-state",refresh)
    }
  }, [refresh])

  useEffect(() => {
    if (snapshot?.ready) void api()?.set_ontop(!!snapshot.pinned)
  }, [snapshot?.pinned, snapshot?.ready])
  useEffect(() => {
    if (!snapshot?.ready) return
    let timer = 0
    const resize = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        void send("layout", { width: window.innerWidth, height: window.innerHeight })
      }, 170)
    }
    window.addEventListener("resize", resize)
    resize()
    return () => { window.clearTimeout(timer); window.removeEventListener("resize", resize) }
  }, [snapshot?.ready, send])
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      const modal=latest.current?.dialog
      if(modal?.workspace && event.ctrlKey && ['s','y','z'].includes(event.key.toLowerCase()) && !event.defaultPrevented){
        event.preventDefault()
        void send('workspace_key',{id:modal.id,key:event.key.toLowerCase()})
        return
      }
      if (event.ctrlKey && ["k","f"].includes(event.key.toLowerCase()) && !event.repeat && !event.defaultPrevented) {
        event.preventDefault()
        void find()
      }
    }
    const focus=()=>{
      const field=document.activeElement
      const commands=['ui.commands','ui.find']
      if(field?.closest('.cw-live-table'))commands.push('ui.first','ui.last','ui.delete','ui.undo')
      if(field?.closest('.v5-search'))commands.push('ui.previous')
      if(latest.current?.dialog?.workspace)commands.push('ui.undo','ui.redo','ui.save')
      if(field?.matches('textarea'))commands.push('ui.submit')
      void api()?.native_call('typing',{active:field?.matches('input:not([type=range]),textarea,[contenteditable=true]')??false,commands})
    }
    const stop=installController()
    let scheduled=false
    const blur=()=>{
      if(!scheduled){scheduled=true;queueMicrotask(()=>{scheduled=false;focus()})}
    }
    window.addEventListener("keydown", keys)
    document.addEventListener('focusin',blur)
    document.addEventListener('focusout',blur)
    return () => {
      window.removeEventListener("keydown", keys)
      stop()
      document.removeEventListener('focusin',blur)
      document.removeEventListener('focusout',blur)
    }
  }, [find])


  const [showWelcome,setShowWelcome]=useState(false)
  const sampleIntro=useRef(false)
  const [previewBoot,setPreviewBoot]=useState(false)
  useEffect(()=>{
    let alive=true
    const open=async()=>{
      if(!alive||sampleIntro.current)return
      const preview=await api()?.preview_mode?.()
      if(alive&&preview&&!sampleIntro.current){
        sampleIntro.current=true
        setPreviewBoot(true)
        setShowWelcome(true)
      }
    }
    void open()
    window.addEventListener('pywebviewready',open)
    return ()=>{alive=false;window.removeEventListener('pywebviewready',open)}
  },[])
  const [settings,setSettings]=useState(false)
  const [drawer,setShowActiveDrawer]=useState(false)
  const concise=!snapshot?.detail
  const drawerDialog=useRef<HTMLDialogElement>(null)
  useDialogPresence(drawerDialog,drawer)
  // Keep the current welcome screen mounted while a utility (e.g. rights) is open.
  const [lastGate,setLastGate]=useState<WelcomeGate>()
  const gate=snapshot?.welcome??lastGate
  const cancelling=useRef(false)
  const [opening,setOpening]=useState(false)
  const replayButton=useRef<HTMLButtonElement>(null)
  const welcomeAction=(action:string,values:object={})=>{
    if(!gate||opening)return
    if(action==='cancel')cancelling.current=true
    // Native acknowledgement and the first complete home state arrive
    // separately. Hold entry through both, but allow a failed save to retry.
    const entering=action==='enter'||action==='finish'||
      (action==='confirm'&&gate.phase==='agreement'&&gate.canReview)
    if(entering)setOpening(true)
    const sent=send('welcome',{id:gate.id,action,language:lang,version:gate.phase==='agreement'?gate.document.version:undefined,...values})
    if(entering)void sent.then(accepted=>{
      if(!accepted){entrance.release();setOpening(false)}
    })
  }
  const [language,setLanguage]=useState<UiLang>('zh')
  const [direction,setDirection]=useState(1)
  const [sectionDelay,setSectionDelay]=useState<Record<string,number>>({})
  const [message,notify]=useState('')
  const [first,setFirst]=useState<Partial<Snapshot>>({})
  const detached=snapshot?.dialog?.detached?snapshot.dialog:null
  const modal=detached?null:snapshot?.dialog
  const sheet=useDialogPresence(dialog,modal)
  const lang:UiLang=snapshot?.ready ? (english?'en':'zh') : language
  const activeTab=active
  const currentTabMeta=TABS.find(t=>t.id===activeTab)??TABS[0]
  const realmId=(snapshot?.realm??'medieval') as RealmId
  const realm=REALMS[realmId]??REALMS.medieval
  const appearance=snapshot?.ready?material:first.material??gate?.preferences.material??'light'
  const isLight=appearance==='light', isGlass=appearance==='glass'
  const integrated=appearance==='light'||appearance==='classic'
  const [focused,setFocused]=useState(true)
  const reduced=useReducedEffects()
  const motionEnabled=snapshot?.ready?snapshot.effect!==false:first.effect??gate?.preferences.effect??true
  const awake=!((gate?.preferences.quiet??snapshot?.quiet) && !focused)&&!reduced
  const motionRich=!!motionEnabled&&awake
  const entrance=useEntrance(motionRich,showWelcome)
  const homePrepared=!showWelcome||entrance.prepared
  const rails=useScrollbars(lang==='en',!!snapshot)
  const booting=!snapshot?.ready&&!showWelcome&&!modal&&!gate
  useLayoutEffect(()=>{
    const dawn=document.getElementById('cw-dawn')
    if(!dawn)return
    if(!booting || problem){dawn.remove();return}
    const status=dawn.querySelector('span')
    if(status)status.textContent=lang==='en'?'Loading Crownwatch…':'正在载入 Crownwatch…'
  },[booting,problem,lang])
  // Only acknowledge a grant after the native log confirms a balance.
  const previousNotice=useRef<string|undefined>(undefined)
  useEffect(()=>{
    const receipt=snapshot?.notice
    const last=previousNotice.current
    previousNotice.current=receipt
    if(!motionRich||!receipt||last===undefined||last===receipt)return
    const grant=receipt.match(/(?:已领取|Added)\s*(\d+)\s*(?:枚|颗|units)?\s*(金币|宝石|coins|gems)[；;]\s*(?:当前余额|Balance)\s*\d+/i)
    if(!grant||/待确认|pending/i.test(receipt))return
    const coins=/金币|coins/i.test(grant[2])
    const glyph=document.querySelector<HTMLElement>(coins?'[data-feature=full_coins] .v5-glyph':'[data-feature=full_gems] .v5-glyph')
    if(!glyph)return
    const token=document.createElement('b')
    token.className='cw-receipt'
    token.textContent='+'+grant[1]
    token.setAttribute('aria-hidden','true')
    glyph.appendChild(token)
    const animation=token.animate([{opacity:0,transform:'translateY(6px) scale(.94)'},{opacity:1,offset:.14,transform:'translateY(0)'},{opacity:1,offset:.74,transform:'translateY(-3px)'},{opacity:0,transform:'translateY(-11px)'}],{duration:980,easing:'ease-out'})
    animation.onfinish=()=>token.remove()
    return ()=>{animation.cancel();token.remove()}
  },[snapshot?.notice,motionRich])
  const waveActive=!!snapshot?.wave&&awake
  const sectionWave=waveActive
  // The player engine starts muted. Only a deliberate choice enables audio.
  const soundEnabled=!!(snapshot?.ready?snapshot.sound:first.sound??gate?.preferences.sound)
  const ontop=!!(snapshot?.ready?snapshot.pinned:first.pinned??gate?.preferences.pinned)
  const isMaximized=maximized
  const connected=!!snapshot?.connected
  const pendingBuild=!connected && snapshot?.status?.startsWith('已识别，待适配')
  useDisplay(snapshot??undefined,true,setProblem)
  const background=useBackground(!!snapshot?.ready,setProblem)
  useEffect(()=>{
    if(!snapshot?.follow_system)return
    const media=window.matchMedia('(prefers-color-scheme: dark)')
    const sync=()=>void send('system_appearance')
    media.addEventListener('change',sync)
    window.addEventListener('focus',sync)
    return ()=>{media.removeEventListener('change',sync);window.removeEventListener('focus',sync)}
  },[snapshot?.follow_system,send])
  const [rulerSpeed,npcSpeed]=snapshot?.speeds??[1,1]
  const enabled=snapshot?.enabled??[]
  const tabCounts=Object.fromEntries(TABS.map(t=>[t.id,enabled.filter(e=>e.tab===t.id).length]))
  tabCounts.general+=Number(rulerSpeed!==1)+Number(npcSpeed!==1)
  tabCounts.overlays=[snapshot?.hud_on,snapshot?.map_on,snapshot?.wheel_on].filter(Boolean).length
  const totalActiveCount=Object.values(tabCounts).reduce((a,b)=>a+b,0)
  const orderedSectionsForTab=sections.map(s=>({...s,short:s.label,subtitle:s.description}))
  const openSections=Object.fromEntries(sections.map(s=>[s.id,s.open]))
  const sectionActiveCount=(id:string)=>id==='speed'?Number(rulerSpeed!==1)+Number(npcSpeed!==1):
    id==='hud'?Number(snapshot?.hud_on):id==='navigation'?Number(snapshot?.map_on):id==='wheel'?Number(snapshot?.wheel_on):
    flatten(sections.find(s=>s.id===id)?.children??[]).filter(n=>n.type==='feature'&&n.active).length
  const setActiveTab=(id:TabId)=>{setDirection(TABS.findIndex(t=>t.id===id)<TABS.findIndex(t=>t.id===activeTab)?-1:1);void send('tab',{id});setSectionDelay({});setShowActiveDrawer(false)}
  const activeEntries=[...enabled]
  if(rulerSpeed!==1)activeEntries.push({id:'ruler-speed',tab:'general',section:'speed',label:copy('君主坐骑','Mount')+' · '+rulerSpeed+'×'})
  if(npcSpeed!==1)activeEntries.push({id:'npc-speed',tab:'general',section:'speed',label:copy('友方 NPC','Allies')+' · '+npcSpeed+'×'})
  for(const [i,on] of [snapshot?.hud_on,snapshot?.map_on,snapshot?.wheel_on].entries()){
    if(on)activeEntries.push({id:'overlay-'+i,tab:'overlays',section:['hud','navigation','wheel'][i],label:['HUD',copy('地图','Map'),copy('轮盘','Wheel')][i]})
  }
  const setRealmId=(id:RealmId)=>void send('theme',{id})
  const handleToggleAllSections=(open:boolean)=>{
    setSectionDelay(Object.fromEntries(sections.map((s,i)=>[s.id,Math.min(.16,(open?i:sections.length-1-i)*.026)])))
    void send('fold_all',{open})
  }
  const setLang=(v:UiLang)=>snapshot?.ready ? (v!==lang&&tool('language')):setLanguage(v)
  const setOpt=(id:string,key:keyof Snapshot,v:boolean)=>snapshot?.ready?tool(id):setFirst(x=>({...x,[key]:v}))
  const setMotionRich=(v:boolean)=>setOpt('motion','effect',v)
  const setSoundEnabled=(v:boolean)=>setOpt('sound','sound',v)
  const handleToggleOntop=(v:boolean)=>setOpt('pin','pinned',v)
  const applyAppearance=(mode:AppearanceMode)=>snapshot?.ready?void send('material',{value:mode}):setFirst(x=>({...x,material:mode}))
  const caption=useCaption(api,setMaximized)
  const handleMinimize=()=>void api()?.minimize_window()
  const handleToggleMaximize=async()=>setMaximized(!!(await api()?.toggle_maximize())?.maximized)
  const handleCloseWindow=()=>void api()?.close_window()
  const {main,current,select}=useSectionLocation(activeTab,isGlass,sections.map(s=>s.id).join("/"))
  const jumpToSection=(_:string,id:string)=>{
    select(id)
    void send('jump',{id})
    document.getElementById('cw-sec-'+id)?.scrollIntoView({block:'start',behavior:motionRich?'smooth':'instant'})
  }
  const closeDialog=()=>{ if(modal)void send('dialog_close',{id:modal.id}) }
  const shown=useRef(false)
  const positions=useRef<Record<string,number>>({})
  const sectionKey=sections.filter(s=>s.open).map(s=>s.id).join('/')
  const scopeKey=snapshot?.scope?.join('/')
  useEffect(()=>{
    const box=main.current
    const supply=activeTab==='general'&&sections.some(s=>s.id==='supply'&&s.open)&&connected
    if(!box||snapshot?.dialog||(!supply&&!['devtools','overlays'].includes(activeTab)))return
    let timer=0,last=''
    const observe=()=>{
      clearTimeout(timer)
      timer=window.setTimeout(()=>{
        if(document.hidden)return
        const bounds=visibleScrollBounds(box)
        if(supply){
          const r=document.getElementById('cw-sec-supply')?.getBoundingClientRect()
          if(!r||r.bottom<bounds.top+48||r.top>bounds.bottom-48){last='';return}
          if(!last){
            last='supply'
            void api()?.native_call('viewport',{id:last,tab:activeTab,scope:snapshot?.scope})
          }
          return
        }
        const candidates=sections.filter(s=>s.open).map(s=>{
          const r=document.getElementById('cw-sec-'+s.id)?.getBoundingClientRect()
          return {id:s.id,size:r?Math.max(0,Math.min(r.bottom,bounds.bottom)-Math.max(r.top,bounds.top)):0}
        }).sort((a,b)=>b.size-a.size)
        const top=candidates[0]
        if(!top||!top.size||top.id===last)return
        last=top.id
        void api()?.native_call('viewport',{id:last,tab:activeTab})
      },140)
    }
    box.addEventListener('scroll',observe,{passive:true})
    document.addEventListener('visibilitychange',observe)
    observe()
    return ()=>{box.removeEventListener('scroll',observe);document.removeEventListener('visibilitychange',observe);clearTimeout(timer)}
  },[activeTab,sectionKey,modal?.id,integrated,scopeKey,connected])
  useEffect(()=>{
    const off=()=>setFocused(false),on=()=>setFocused(true)
    window.addEventListener('focus',on);window.addEventListener('blur',off)
    return ()=>{window.removeEventListener('focus',on);window.removeEventListener('blur',off)}
  },[])
  useLayoutEffect(()=>{document.documentElement.dataset.appearance=appearance},[appearance])
  useEffect(()=>{void api()?.set_appearance?.(appearance)},[appearance])
  useEffect(()=>{if(message){const t=setTimeout(()=>notify(''),2400);return ()=>clearTimeout(t)}},[message])
  useLayoutEffect(()=>{
    if(snapshot?.welcome){
      setLastGate(snapshot.welcome)
      if(!shown.current){
        const gate=snapshot.welcome
        cancelling.current=false
        if(gate.phase==='advisory')setFirst({pinned:gate.preferences.pinned,sound:gate.preferences.sound})
        else setFirst({})
        setLanguage(english?'en':'zh')
        shown.current=true
        setShowWelcome(true)
      }
    }
    if(!snapshot?.ready||(!shown.current&&!previewBoot))return
    if(previewBoot){
      setPreviewBoot(false)
      if(language!==snapshot.language)tool('language')
    }else{
      shown.current=false
      setOpening(false)
      if(!cancelling.current)entrance.begin()
      setShowWelcome(false)
      setFirst({})
      if(lastGate?.phase==='agreement'&&lastGate.replay&&cancelling.current)return
    }
    if(first.material)void send('material',{value:first.material})
    for(const [key,id] of [['pinned','pin'],['sound','sound'],['effect','motion']] as const)
      if(first[key]!=null&&snapshot[key]!==first[key])tool(id)
  },[snapshot?.ready,snapshot?.welcome,previewBoot])
  useLayoutEffect(()=>{
    if(showWelcome||entrance.playing||snapshot?.welcome||!lastGate)return
    if(lastGate.phase==='agreement'&&lastGate.replay)
      requestAnimationFrame(()=>replayButton.current?.focus({preventScroll:true}))
    setLastGate(undefined)
  },[showWelcome,entrance.playing,snapshot?.welcome,lastGate])
  useLayoutEffect(()=>{
    if(!modal)return
    dialog.current?.querySelector<HTMLElement>(modal.kind==='commands'?'.cw-tool input':'.cw-tool h2')?.focus({preventScroll:true})
  },[modal?.id])
  useEffect(()=>{if(main.current)main.current.scrollTop=positions.current[activeTab]??0},[activeTab])
  useEffect(()=>{
    const esc=(e:KeyboardEvent)=>{
      if(e.key==='Escape'&&!e.defaultPrevented&&!document.querySelector('dialog[open]')){
        setSettings(false);setShowActiveDrawer(false)
      }
    }
    window.addEventListener('keydown',esc);return()=>window.removeEventListener('keydown',esc)
  },[])
  const renderSectionContent=(sec:Section)=>{
    const props={nodes:sec.children??[],act,lang,id:sec.id}
    if(activeTab==='overlays'&&snapshot?.preview)return <OverlayPanel {...props} master={!!snapshot.hud_on} data={snapshot.preview}/>
    if(['arena','buildings'].includes(sec.id))return <Workbench {...props}/>
    if(sec.id==='voyage'&&!sec.children?.length)return <div className="cw-live-row">
      <button className="cw-live-button" onClick={()=>choose({tab:'general',section:'supply',title:''})}>{copy('跨岛补给与骑士免伤 · 通用','Supplies and protection')}</button>
      <button className="cw-live-button" onClick={()=>choose({tab:'devtools',section:'unlocks',title:''})}>{copy('神像解锁与祝福 · 工坊','Shrines and blessings')}</button>
      <button className="cw-live-button" onClick={()=>tool('archive')}>{copy('跨岛档案','Archive')}</button></div>
    return <div className="v5-form" data-panel={sec.id}><ActionPanel {...props} glass={isGlass}/></div>
  }
  const introNodes=(snapshot?.intro??[]).slice()
  const introButtons=snapshot?.locked?[]:flatten(introNodes.slice(0,1)).filter(n=>n.type==='button')
  const activate=(node?:Control)=>{ if(node)void act(node.id,'click') }
  const [editingLayout,setEditingLayout]=useState(false)
  const [order,setOrder]=useState<string[]>([])
  const sorted=editingLayout?order.map(id=>orderedSectionsForTab.find(s=>s.id===id)!).filter(Boolean):orderedSectionsForTab
  useEffect(()=>setEditingLayout(false),[activeTab])
  const primaryTabs=(
    <LayoutGroup id="cw-rail-tabs">
      <nav className="space-y-1">
        {TABS.map((t) => {
          const Icon = TAB_ICONS[t.id]
          const active = activeTab === t.id
          const count = tabCounts[t.id] ?? 0
          return (
            <button
              key={t.id}
              type="button"
              aria-current={active?"page":undefined} onClick={() => setActiveTab(t.id)}
              className="relative flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-[12.5px] font-semibold transition cursor-pointer"
              style={{
                color: active ? (isGlass ? "var(--brand-gold)" : "var(--ink)") : "var(--ink-secondary)",
              }}
            >
              {active && !isGlass && (
                <motion.span
                  layoutId="cw-rail-active-bg"
                  transition={
                    motionRich
                      ? { type: "spring", stiffness: 420, damping: 32 }
                      : { duration: 0.06 }
                  }
                  className="absolute inset-0 rounded-xl"
                  style={{
                    background: isLight
                      ? "#ffffff"
                      : hexToRgba(t.accent, 0.16),
                    border: `1px solid ${
                      isLight ? "rgba(15,23,42,0.08)" : hexToRgba(t.accent, 0.42)
                    }`,
                    boxShadow: isLight ? "0 2px 8px -2px rgba(15,23,42,0.08)" : undefined,
                  }}
                />
              )}
              <span className="relative z-10 flex items-center gap-2.5 min-w-0">
                <Icon
                  className="size-4 shrink-0"
                  style={{ color: active ? (isGlass ? "var(--brand-gold)" : t.accent) : "var(--ink-muted)" }}
                />
                <span className="min-w-0 whitespace-normal break-words leading-tight">{tr(t.label, lang)}</span>
              </span>
              {count > 0 && (
                <span
                  className="relative z-10 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums"
                  style={{
                    background: active
                      ? isGlass ? "var(--pill-bg)" : "rgba(16, 185, 129, 0.18)"
                      : "var(--pill-bg)",
                    color: active ? "var(--accent-emerald)" : "var(--ink-muted)",
                  }}
                >
                  {count}
                </span>
              )}
            </button>
          )
        })}
        {isGlass && homePrepared && <GlassChoice axis="y" active={activeTab} motion={motionRich}/>}
      </nav>
    </LayoutGroup>
  )
  const statusLine=waiting?<div className="v5-status" role="status">{copy("正在处理…","Working…")}</div>:(problem||message||snapshot?.notice)&&<div key={problem||message||snapshot?.notice} role="status" className="v5-status" data-error={!!problem}>{problem||message||snapshot?.notice}</div>
  const footer=(
    <footer {...caption.events}
      className="relative z-20 flex h-8 shrink-0 items-center justify-between gap-3 border-t px-4 text-[11px]"
      style={{
        background: integrated ? undefined : "var(--masthead-bg)",
        borderColor: "var(--divider)",
        color: "var(--ink-muted)",
      }}
    >
      <div className="flex items-center gap-3 truncate tabular-nums">
        <span className="shrink-0">
          {lang === "zh"
            ? `君主 ${rulerSpeed.toFixed(1)}× · 子民 ${npcSpeed.toFixed(1)}×`
            : `Monarch ${rulerSpeed.toFixed(1)}× · Citizens ${npcSpeed.toFixed(1)}×`}
        </span>
        {!isGlass && <>
          <span className="hidden md:inline opacity-40">|</span>
          <span className="hidden lg:inline truncate">
            {tr("按住顶栏/底栏空白处拖动窗口 · 八边自由缩放", lang)}
          </span>
        </>}
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        <span className="cw-kbd">F5 {copy('招募','Recruit')}</span>
        <span className="cw-kbd">F6 {copy('买弓','Bow')}</span>
        <span className="cw-kbd">F10 {copy('国库','Bank')}</span>
        <span className="cw-kbd hidden xl:inline">Alt+1–9 · Ctrl+1–9</span>

        <span className="cw-kbd">F11 HUD</span>
        <span className="cw-kbd">Alt+Q</span>
      </div>
    </footer>
  )
  return (
    <AlignmentMotion.Provider value={motionRich}>
    <div
      ref={entrance.root} inert={entrance.playing} data-crossing={entrance.playing||undefined}
      data-ui data-compact={concise} className="relative flex h-screen w-screen flex-col overflow-hidden select-none"
      data-appearance-motion={motionRich ? "on" : "off"}
      style={{
        background: "var(--canvas-bg)",
        color: "var(--ink)",
      }}
    >
      {rails.prompt}
      <WindowEdges maximized={isMaximized} setMaximized={setMaximized} />

      {snapshot?.rehearsal&&<div className="cw-rehearsal">首次体验 · 独立临时资料 · 不连接游戏</div>}
      {background&&!showWelcome ? <PersonalScene media={background} play={awake&&!entrance.playing}/> :
        isGlass ? (!showWelcome && <GlassScene motion={motionRich&&!entrance.playing} />) : <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 z-0 transition-all duration-700"
        style={{
          background: isLight
              ? `radial-gradient(48% 36% at 25% 0%, ${hexToRgba(realm.accent, 0.10)}, transparent 72%), radial-gradient(45% 36% at 90% 100%, rgba(59,130,246,0.07), transparent 72%)`
              : `radial-gradient(56% 44% at 26% 0%, ${realm.glow}, transparent 72%), radial-gradient(44% 36% at 88% 100%, rgba(59,130,246,0.09), transparent 72%)`,
        }}
      />}

      {/* ====================================================================
       * 6-Step Welcome Wizard (Silky Blur-Scale Exit Choreography!)
       * ==================================================================== */}
      <AnimatePresence initial={false}>
        {(showWelcome||entrance.playing) && (
          <WelcomeWizard
            key="cw-welcome-veil"
            lang={lang}
            onChangeLang={v=>{setLang(v);if(gate)welcomeAction('language',{language:v})}}
            appearance={appearance}
            onChangeAppearance={applyAppearance}
            motionRich={motionRich}
            motionEnabled={motionEnabled}
            onChangeMotion={setMotionRich}
            ontop={ontop}
            onChangeOntop={handleToggleOntop}
            sound={soundEnabled}
            onChangeSound={setSoundEnabled}
            onOpenRightsToolbox={()=>gate?welcomeAction('rights'):tool('rights')}
            onOpenAuthorHome={() => window.pywebview?.api?.open_external_url?.(APP_META.authorHomeUrl)}
            caption={caption}
            onMinimize={handleMinimize}
            onClose={handleCloseWindow}
            onFinish={()=>{if(!gate){entrance.begin();setShowWelcome(false)}}}
            preview={snapshot?.sample}
            onPrepare={entrance.prepare} onLaunch={entrance.launch} onLeave={entrance.release}
            crossing={entrance.playing}
            modalOpen={!!modal||entrance.playing} gate={gate} onGate={welcomeAction}
            issue={problem} busy={waiting||opening}
          />
        )}
      </AnimatePresence>

      {/* ====================================================================
       * Main Application Shell (Coordinated Reveal As Welcome Veil Lifts!)
       * ==================================================================== */}
      <motion.div
        data-home="" data-primed={entrance.prepared||undefined} inert={showWelcome||!snapshot?.ready||!!detached}
        initial={false}
        animate={
          showWelcome
            ? {
                opacity: snapshot?.ready ? 0.25 : 0,
                scale: motionRich ? 0.972 : 1,
                filter: motionRich ? "blur(10px)" : "blur(0px)",
              }
            : {
                opacity: 1,
                scale: 1,
                filter: "none",
                // Motion can leave blur(0px) after interpolation. WebView2
                // then isolates backdrop filters from the scrolling content.
                transitionEnd: {filter:"none"},
              }
        }
        transition={entrance.playing ? {duration:0} :
          motionRich
            ? { duration: 0.58, ease: [0.22, 1, 0.36, 1] }
            : { duration: 0.12 }
        }
        className={"relative z-10 flex h-full w-full flex-col overflow-hidden" + (integrated ? " cw-integrated" : "")}
      >
        {/* ------------------------------------------------------------------
         * 1. QUIET SINGLE-ROW BORDERLESS TOP BAR (48px — Grab Anywhere Empty)
         * ------------------------------------------------------------------ */}
        <header ref={isGlass && homePrepared ? glassBase : undefined} {...caption.events} onDoubleClick={e=>{
          if(!caption.isControl(e.target))void handleToggleMaximize()
        }}
          className={`cw-shell-header relative z-20 flex h-12 shrink-0 items-center justify-between gap-3 px-4 ${
            isGlass ? "mx-3 mt-2.5 rounded-3xl glass-surface cw-lens-base" : ""
          }`}
        >
          {/* Brand and sample state */}
          <div className="cw-shell-identity flex items-center gap-3 min-w-0">
            <div className="flex items-center gap-2 shrink-0">
              <div
                className="flex size-7 items-center justify-center rounded-xl"
                style={{
                  background: isGlass ? "var(--gold-fill)" : hexToRgba(realm.accent, isLight ? 0.16 : 0.20),
                  color: isGlass ? "var(--brand-gold)" : isLight ? "#b45309" : realm.accent,
                }}
              >
                <Crown className="size-4" />
              </div>
              <span className="font-brand text-[13.5px] font-bold tracking-[0.09em]" style={{ color: "var(--ink)" }}>
                CROWNWATCH
              </span>
              <span className="hidden sm:inline font-mono text-[10px]" style={{ color: "var(--ink-muted)" }}>
                {snapshot?.version??APP_META.version}{lang==='en'?' · Source':' · 源码版'}
              </span>
            </div>

            <button
              type="button"
              onClick={()=>tool("diagnostics")}
              className="cw-shell-connection hidden md:inline-flex min-w-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] font-medium transition cursor-pointer"
              style={{
                background: isGlass ? "var(--gold-fill)" : connected ? "rgba(16, 185, 129, 0.13)" : "rgba(245, 158, 11, 0.14)",
                color: isGlass ? "var(--brand-gold)" : connected ? "var(--accent-emerald)" : "#f59e0b",
              }}
              title={snapshot?.status}
              aria-label={pendingBuild?snapshot?.status:undefined}
            >
              <span className="relative flex size-2">
                {connected && motionRich && (
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-65" style={isGlass?{background:"var(--brand-gold)"}:undefined} />
                )}
                <span
                  className="relative inline-flex size-2 rounded-full"
                  style={{ backgroundColor: isGlass ? "var(--brand-gold)" : connected ? "#10b981" : "#f59e0b" }}
                />
              </span>
              <span className="truncate">
                {snapshot?.sample?copy("样本","Sample"):pendingBuild?"待适配":snapshot?.status??copy("启动中…","Starting…")}
              </span>
            </button>
          </div>

          {/* Center: Calm Raycast-style Search Anchor */}
          <button
            type="button"
            onClick={() => {
              void find()
            }}
            aria-label={wording(lang, "搜索功能或打开跨页指令", "Find a feature or open commands")}
            onPointerEnter={prefetch} onFocus={prefetch} className="cw-shell-search hidden sm:flex h-8 min-w-0 w-full max-w-[300px] items-center justify-between gap-2 rounded-xl px-3 text-xs transition cursor-pointer"
            style={{
              background: "var(--inset-bg)",
              border: "1px solid var(--edge)",
              color: "var(--ink-muted)",
            }}
          >
            <span className="flex items-center gap-2 truncate">
              <Search className="size-3.5 shrink-0" />
              <span className="cw-shell-search-label truncate">{wording(lang, "搜索功能、地标或热键…", "Find features, sites, or shortcuts…")}</span>
            </span>
            <span className="cw-kbd">Ctrl+K</span>
          </button>

          <span className="cw-grip" aria-hidden="true"><GripVertical size={15}/></span>
          {/* Right: 3-Segment Material Switcher + Active Emerald Pill + Window Controls */}
          <div className="cw-shell-header-actions flex items-center gap-2 shrink-0">
            <LayoutGroup id="cw-material-switcher">
              <div
                data-no-drag={isGlass ? "" : undefined}
                className="cw-shell-material flex items-center gap-0.5 rounded-xl p-0.5"
                style={{ background: "var(--inset-bg)", border: "1px solid var(--edge)" }}
              >
                {materials.map((m) => {
                  const Icon = m.icon
                  const active = appearance === m.id
                  return (
                    <button
                      key={m.id}
                      type="button"
                      data-material={m.id}
                      aria-pressed={active}
                      title={snapshot?.follow_system&&active?'正在跟随系统，点击固定为'+tr(m.label,lang):tr(m.label, lang)}
                      aria-label={tr(m.label, lang)}
                      onClick={() => {
                        applyAppearance(m.id)
                        notify(
                          `${tr("材质已切换：", lang)}${tr(
                            m.title,
                            lang
                          )}`
                        )
                      }}
                      className="relative flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition cursor-pointer"
                      style={{ color: active ? (isGlass ? "var(--brand-gold)" : "var(--ink)") : "var(--ink-muted)" }}
                    >
                      {active && !isGlass && (
                        <motion.span
                          layoutId="cw-appearance-pill"
                          transition={
                            motionRich
                              ? { type: "spring", stiffness: 460, damping: 34 }
                              : { duration: 0.05 }
                          }
                          className="absolute inset-0 rounded-lg"
                          style={{
                            background: isLight ? "#ffffff" : "rgba(255, 255, 255, 0.14)",
                            boxShadow: isLight ? "0 1px 4px rgba(15,23,42,0.10)" : undefined,
                          }}
                        />
                      )}
                      <Icon className="relative z-10 size-3" />
                      <span className="relative z-10 hidden md:inline">{tr(m.label, lang)}</span>
                    </button>
                  )
                })}
                {isGlass && homePrepared && <GlassChoice axis="x" active={appearance} motion={motionRich}/>}
              </div>
            </LayoutGroup>

            {/* Active count */}
            <button
              type="button"
              aria-label={copy("已开启","Active")} aria-expanded={drawer} onClick={() => setShowActiveDrawer(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-xl px-2.5 text-xs font-semibold transition cursor-pointer tabular-nums"
              style={{
                background:
                  totalActiveCount > 0 ? isGlass ? "var(--gold-fill)" : "rgba(16, 185, 129, 0.15)" : "var(--pill-bg)",
                color: totalActiveCount > 0 ? "var(--accent-emerald)" : "var(--ink-muted)",
                border: `1px solid ${totalActiveCount > 0 ? isGlass ? "var(--gold-edge)" : "rgba(16, 185, 129, 0.36)" : "transparent"}`,
              }}
            >
              <Layers className="size-3.5" />
              <span>{totalActiveCount}</span>
              <span className="hidden xl:inline">{lang === "zh" ? "项生效" : "On"}</span>
            </button>

            <span className="h-4 w-[1px]" style={{ background: "var(--divider)" }} />

            {/* Minimalist Frameless Window Controls */}
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={() => handleToggleOntop(!ontop)}
                className="flex size-7 items-center justify-center rounded-lg transition cursor-pointer"
                style={{
                  background: ontop ? "rgba(240,180,41,0.2)" : "transparent",
                  color: ontop ? "var(--brand-gold)" : "var(--ink-muted)",
                }}
                title={tr("窗口置顶", lang)}
              >
                <Pin className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={handleMinimize}
                className="flex size-7 items-center justify-center rounded-lg transition hover:bg-[var(--pill-bg)] cursor-pointer"
                style={{ color: "var(--ink-muted)" }}
                title={tr("最小化", lang)}
              >
                <Minus className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => void handleToggleMaximize()}
                className="flex size-7 items-center justify-center rounded-lg transition hover:bg-[var(--pill-bg)] cursor-pointer"
                style={{ color: "var(--ink-muted)" }}
                title={isMaximized ? tr("向下还原", lang) : tr("最大化", lang)}
              >
                <Maximize2 className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={handleCloseWindow}
                className="flex size-7 items-center justify-center rounded-lg transition hover:bg-rose-500/20 hover:text-rose-400 cursor-pointer"
                style={{ color: "var(--ink-muted)" }}
                title={tr("关闭", lang)}
              >
                <X className="size-3.5" />
              </button>
            </div>
          </div>
        </header>

        {/* ------------------------------------------------------------------
         * 2. SPATIAL TWO-COLUMN BODY (Calm Left Rail + Prioritized Canvas)
         * ------------------------------------------------------------------ */}
        <div className={`flex flex-1 min-h-0 overflow-hidden ${isGlass ? "gap-3 p-3 cw-glass-body" : "cw-veil-body"}`}>
          {/* LEFT SPATIAL NAVIGATION RAIL (224px) */}
          <aside
            className={isGlass ? "w-[224px] shrink-0 overflow-hidden rounded-2xl cw-glass-rail" :
              "flex w-[224px] shrink-0 flex-col justify-between overflow-y-auto cw-scroll p-3 border-r"}
          >
            {isGlass && <div ref={homePrepared ? glassBase : undefined} aria-hidden="true" className="cw-rail-base glass-surface cw-lens-base"/>}
            {isGlass && primaryTabs}
            <div className={isGlass ? "cw-rail-scroll cw-scroll flex min-h-0 flex-col justify-between overflow-y-auto" : "contents"}>
              <div className="space-y-5">
                {!isGlass && primaryTabs}

                {/* Contextual Outline: Sections of Current Zone */}
                <div className="space-y-1 pt-3 border-t" style={{ borderColor: "var(--divider)" }}>
                  <div className="flex items-center justify-between px-2.5 pb-1">
                    <span className="text-[11px] font-semibold" style={{ color: "var(--ink-muted)" }}>
                      {tr("当前专区目录", lang)}
                    </span>
                    <div className="flex items-center gap-1 text-[10.5px]">
                      <button
                        type="button"
                        onClick={() => handleToggleAllSections(true)}
                        className="cursor-pointer hover:underline"
                        style={{ color: "var(--ink-muted)" }}
                      >
                        {tr("展开", lang)}
                      </button>
                      <span style={{ color: "var(--ink-low)" }}>/</span>
                      <button
                        type="button"
                        onClick={() => handleToggleAllSections(false)}
                        className="cursor-pointer hover:underline"
                        style={{ color: "var(--ink-muted)" }}
                      >
                        {tr("收起", lang)}
                      </button>
                    </div>
                  </div>
                  {orderedSectionsForTab.map((s) => {
                    const secOn = sectionActiveCount(s.id)
                    const isOpen = openSections[s.id] ?? true
                    return (
                      <button
                        key={s.id}
                        type="button"
                        data-directory={s.id}
                        aria-current={isGlass && current===s.id ? "location" : undefined}
                        onClick={() => jumpToSection(activeTab, s.id)}
                        className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition hover:bg-[var(--pill-bg)] cursor-pointer"
                        style={{
                          color: isOpen ? "var(--ink-secondary)" : "var(--ink-muted)",
                        }}
                      >
                        <span className="flex items-center gap-2 truncate">
                          <span
                            className="cw-directory-dot size-1.5 shrink-0 rounded-full"
                            style={isGlass ? undefined : {
                              backgroundColor: secOn > 0 ? "#10b981" : s.accent,
                              opacity: secOn > 0 ? 1 : 0.45,
                            }}
                          />
                          <span className="whitespace-normal break-words">{tr(s.short, lang)}</span>
                        </span>
                        {secOn > 0 && (
                          <span className="font-mono text-[10px] font-semibold" style={{ color: "var(--accent-emerald)" }}>
                            {secOn}
                          </span>
                        )}
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* Bottom of Rail: 6-Realm Swatches + Secondary Utility Dock */}
              <div className="mt-4 space-y-3 pt-3 border-t" style={{ borderColor: "var(--divider)" }}>
                {/* Compact 6-Realm Atmosphere Switcher */}
                <div>
                  <div className="mb-1.5 flex items-center justify-between px-1">
                    <span className="text-[11px] font-semibold" style={{ color: "var(--ink-muted)" }}>
                      {copy("王国文明","Realm")} · {snapshot?.sample?copy("样本","Demo"):copy("自动","Auto")}
                    </span>
                    <span className="text-[10.5px] font-medium" style={{ color: isGlass ? "var(--brand-gold)" : isLight ? "#b45309" : realm.accent }}>
                      {tr(realm.short, lang)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    {(Object.keys(REALMS) as RealmId[]).map((rKey) => {
                      const r = REALMS[rKey]
                      const active = realmId === rKey
                      return (
                        <button
                          key={rKey}
                          type="button"
                          disabled={!snapshot?.sample} title={snapshot?.sample?copy('切换示例文明','Change example'):copy('由当前游戏自动识别','Detected from the game')} onClick={() => setRealmId(rKey)}
                          className="flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] font-medium transition cursor-pointer"
                          style={{
                            background: active ? (isGlass ? "var(--gold-fill)" : hexToRgba(r.accent, isLight ? 0.16 : 0.20)) : "transparent",
                            color: active ? "var(--ink)" : "var(--ink-muted)",
                            border: `1px solid ${active ? (isGlass ? "var(--gold-edge)" : hexToRgba(r.accent, 0.42)) : "transparent"}`,
                          }}
                        >
                          <span className="size-1.5 shrink-0 rounded-full" style={{ backgroundColor: isGlass ? (active ? "var(--brand-gold)" : "rgba(255,255,255,.22)") : r.accent }} />
                          <span className="whitespace-normal break-words">{tr(r.short, lang)}</span>
                        </button>
                      )
                    })}
                  </div>
                </div>

                {/* 6 Secondary Window Utilities (Quiet 2×3 Grid) */}
                <div className="grid grid-cols-2 gap-1 pt-2 border-t" style={{ borderColor: "var(--divider)" }}>
                  {(
                    [
                      { id: "archive" as const, label: "档案", icon: Archive },
                      { id: "memory" as const, label: "记忆", icon: Save },
                      { id: "diagnostics" as const, label: "排查", icon: Wrench },
                      { id: "audio" as const, label: "音效", icon: soundEnabled ? Volume2 : VolumeX },
                      { id: "manual" as const, label: "说明书", icon: BookOpen },
                      { id: "about" as const, label: "关于", icon: Info },
                    ] as const
                  ).map((item) => {
                    const Icon = item.icon
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={()=>tool(item.id)}
                        className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-[11.5px] font-medium transition hover:bg-[var(--pill-bg)] cursor-pointer"
                        style={{ color: "var(--ink-secondary)" }}
                      >
                        <Icon className="size-3.5 shrink-0" style={{ color: "var(--ink-muted)" }} />
                        <span className="truncate">{tr(item.label, lang)}</span>
                      </button>
                    )
                  })}
                </div>

                {snapshot?.library&&<div className="cw-live-row"><button className="cw-live-button" onClick={()=>tool('codex')}>{copy("图鉴","Codex")}</button><button className="cw-live-button" onClick={()=>tool('guide')}>{copy("攻略","Guides")}</button></div>}
                {/* Tiny Bottom Footer inside Rail: Language + Welcome Replay */}
                <div className="flex items-center justify-between gap-1 pt-1">
                  <button
                    type="button"
                    onClick={() => setLang(lang==="zh"?"en":"zh")}
                    className="cw-ghost text-[11px] cursor-pointer"
                  >
                    <Languages className="size-3" />
                    <span>{lang === "zh" ? "English" : "简体中文"}</span>
                  </button>
                  <button
                    type="button"
                    ref={replayButton}
                    onClick={() => {
                      setSettings(false)
                      if(snapshot?.sample)setShowWelcome(true)
                      else void send('welcome',{action:'replay'})
                    }}
                    className="cw-ghost text-[11px] cursor-pointer"
                  >
                    <Wand2 className="size-3" />
                    <span>{tr("欢迎页", lang)}</span>
                  </button>
                </div>
              </div>
            </div>
            {isGlass && homePrepared && <ScrollEdges region="rail" view={activeTab}/>}
          </aside>

          {/* RIGHT MAIN WORKSPACE CANVAS */}
          <main ref={main} onScroll={e=>positions.current[activeTab]=e.currentTarget.scrollTop}
            className="cw-scroll flex-1 overflow-y-auto px-6 py-5"
          >
            <motion.div
              key={activeTab}
              initial={motionRich ? { opacity: .46, y: 12*direction } : false}
              animate={{ opacity: 1, y: 0 }}
              transition={motionRich?{ type:"spring",stiffness:390,damping:33 }:{duration:0}}
              className="mx-auto max-w-5xl space-y-6" style={{zoom:(snapshot?.ui_scale??100)/100}}
            >
              {/* Calm Editorial Zone Header (Title + ONE Primary CTA — Zero Visual Noise) */}
              <div className="cw-heading flex flex-wrap items-center justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--divider)" }}>
                <div className="space-y-1 min-w-0">
                  <h1 className="text-[21px] font-bold tracking-[-0.02em]" style={{ color: "var(--ink)" }}>
                    {tr(currentTabMeta.label, lang)}
                  </h1>
                  <p className="text-xs leading-relaxed" style={{ color: "var(--ink-muted)" }}>
                    {tr(currentTabMeta.introSummary, lang)}

                  </p>
                </div>
                <div className="cw-live-row">
                  {introButtons.map((node,i)=><button key={node.id} type="button" className="cw-live-button" data-primary={i===0} disabled={node.disabled} onClick={()=>activate(node)}>{node.label}</button>)}
                  <button className="cw-live-button" aria-expanded={settings} onClick={()=>setSettings(!settings)}><LayoutGrid size={15}/>{copy('界面设置','Interface settings')}</button>
                  <button className="cw-live-button" onClick={()=>{if(editingLayout)void send('arrange',{tab:activeTab,ids:order});else setOrder(sections.map(s=>s.id));setEditingLayout(!editingLayout)}}>{editingLayout?copy('保存排序','Save order'):copy('排序','Reorder')}</button>
                </div>
              </div>
              <AnimatePresence initial={false}>
              {settings&&<motion.div key="preferences" className="v5-panel cw-preferences glass-surface"
                initial={motionRich?{opacity:0,y:-6}:false}
                animate={{opacity:1,y:0,pointerEvents:"auto"}}
                exit={{opacity:0,y:-6,pointerEvents:"none",transition:{duration:motionRich ? .15:0}}}
                transition={{duration:motionRich ? .2:0,ease:"easeOut"}}>
                <section>
                  <h3><LayoutGrid size={16}/>{copy('显示与布局','Display & layout')}</h3>
                  <label>{copy('界面缩放','Scale')}
                    <ScaleChoice en={english} value={snapshot?.ui_scale??100} auto={snapshot?.scale_auto} onSelect={value=>void send('scale',{value})}/>
                  </label>
                  <button className="cw-live-button" role="switch" aria-checked={!concise} onClick={()=>void send('detail',{value:concise})}>{copy('常显功能说明','Always show details')}<span className="cw-switch-track"/></button>
                  <button className="cw-live-button" onClick={()=>tool('workspace')}>{copy('编辑布局','Edit layout')}<ChevronRight size={15}/></button>
                </section>
                <section>
                  <h3><Sparkles size={16}/>{copy('动效','Motion')}</h3>
                  {([['motion','界面动效','Motion',motionEnabled],['wave','区块波纹','Wave',snapshot?.wave],['quiet','失焦暂停','Pause on blur',snapshot?.quiet]] as const).map(([id,zh,en,v])=><button key={id} className="cw-live-button" role="switch" aria-checked={!!v} onClick={()=>tool(id)}>{copy(zh,en)}<span className="cw-switch-track"/></button>)}
                </section>
                <section>
                  <h3><Layers size={16}/>{copy('声音与输入','Audio & input')}</h3>
                  <button className="cw-live-button" role="switch" aria-checked={soundEnabled} onClick={()=>tool('sound')}>{copy('软件音效','Sound')}<span className="cw-switch-track"/></button>
                  <button className="cw-live-button" onClick={()=>tool('audio')}>{copy('音效设置','Sound settings')}<ChevronRight size={15}/></button>
                  <button className="cw-live-button" onClick={()=>tool('controller')}>{copy('手柄快捷键','Controller')}<ChevronRight size={15}/></button>
                </section>
                {rails.setting}
                <Recovery policy={snapshot?.hudPolicy??'auto'} current={snapshot?.hudBackend?.[0]??'off'} reason={snapshot?.hudBackend?.[1]??''} en={english} onChange={value=>void send('hud_policy',{value})}/>
              </motion.div>}
              </AnimatePresence>
              {snapshot?.integrity===false&&<button className="cw-live-button" onClick={()=>tool('rights')}>{copy('检测到软件完整性异常 · 打开维权工具箱','Integrity issue · View details')}</button>}
              {snapshot?.locked||activeTab==='devtools'?<div className="v5-panel glass-surface"><Form nodes={introNodes} act={act}/></div>:<Form nodes={introNodes.slice(1)} act={act}/>}
              <Reorder.Group axis="y" values={sorted.map(s=>s.id)} onReorder={setOrder} className="space-y-6" data-columns={snapshot?.columns}>
                {sorted.map((sec) => {
                  const isOpen=sec.open
                  const isHidden=false
                  const secOn = sectionActiveCount(sec.id)
                  const waveDelay = sectionWave ? sectionDelay[sec.id] ?? 0 : 0
                  const foldMotion=motionRich||sectionWave&&sec.id in sectionDelay

                  return (
                    <Reorder.Item
                      key={sec.id}
                      value={sec.id}
                      layout='position'
                      dragListener={editingLayout}
                      id={`cw-sec-${sec.id}`}
                      data-section={sec.id}
                      className={`transition ${isHidden ? "opacity-40" : ""} ${
                        editingLayout
                          ? "rounded-2xl border border-dashed p-3"
                          : ""
                      }`}
                      style={{borderColor:editingLayout?"var(--edge-strong)":undefined,gridColumn:sec.span===2?"1 / -1":String(sec.lane+1)}}
                    >
                      {/* Clean Architectural Section Header Row */}
                      <div
                        onClick={() => {
                          setSectionDelay({})
                          void send('fold',{id:sec.id,open:!isOpen})
                        }}
                        role="button" aria-expanded={isOpen} tabIndex={0} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();e.currentTarget.click()}}} className="group mb-3 flex items-center justify-between gap-3 cursor-pointer"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          {editingLayout && (
                            <GripVertical
                              className="size-4 shrink-0 cursor-grab"
                              style={{ color: "var(--ink-muted)" }}
                            />
                          )}
                          <span
                            className="size-2 shrink-0 rounded-full"
                            style={{ backgroundColor: sec.accent }}
                          />
                          <h2
                            className="text-[14.5px] font-bold tracking-[-0.01em]"
                            style={{ color: "var(--ink)" }}
                          >
                            {tr(sec.title, lang)}
                          </h2>
                          <span className="hidden sm:inline text-xs" style={{ color: "var(--ink-muted)" }}>
                            {tr(sec.subtitle, lang)}
                          </span>
                          {secOn > 0 && (
                            <span
                              className="rounded-full px-2 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums"
                              style={{
                                background: isGlass ? "var(--gold-fill)" : "rgba(16, 185, 129, 0.14)",
                                color: "var(--accent-emerald)",
                              }}
                            >
                              {lang === "zh" ? `${secOn} 项已开` : `${secOn} on`}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          {isOpen&&!editingLayout&&['arena','buildings'].includes(sec.id)&&<button type="button" className="cw-live-button" onKeyDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();void send('detach',{id:sec.id})}}>{copy('独立窗口','Separate window')}</button>}
                          {!isOpen && (
                            <span className="text-[11px]" style={{ color: "var(--ink-muted)" }}>
                              {tr("点击展开", lang)}
                            </span>
                          )}

                          <motion.span
                            animate={{ rotate: isOpen ? 0 : -90 }}
                            transition={{ duration: foldMotion?.18:0 }}
                            className="rounded-lg p-1 transition group-hover:bg-[var(--pill-bg)]"
                            style={{ color: "var(--ink-muted)" }}
                          >
                            <ChevronDown className="size-4" />
                          </motion.span>
                        </div>
                      </div>

                      {/* Section Body */}
                      <AnimatePresence initial={false} custom={waveDelay}>
                        {isOpen && (
                          <motion.div
                            custom={waveDelay}
                            variants={isGlass ? GLASS_SECTION_VARIANTS : SECTION_VARIANTS}
                            initial={foldMotion ? "folded" : false}
                            animate={foldMotion ? "unfolded" : { height: "auto", opacity: 1, overflow:isGlass?"visible":"hidden", transition: { duration: 0 } }}
                            exit={foldMotion ? "folded" : undefined}
                            data-wave-delay={waveDelay}
                            className="overflow-hidden"
                          >
                            <div className="pb-1">{detached?.id===sec.id?<small>{copy('正在独立窗口中编辑','Editing in separate window')}</small>:renderSectionContent(sec)}</div>
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </Reorder.Item>
                  )
                })}
              </Reorder.Group>
            </motion.div>
          </main>
          {isGlass && homePrepared && <ScrollEdges region="main" view={activeTab}/>}
        </div>

        {/* ------------------------------------------------------------------
         * 3. ULTRA-SLIM BORDERLESS FOOTER TELEMETRY & DRAG STRIP (30px)
         * ------------------------------------------------------------------ */}
        {isGlass
          ? <div ref={homePrepared ? glassBase : undefined} className="cw-dock glass-surface cw-lens-base">{statusLine}{footer}</div>
          : <div className="cw-veil-foot">{statusLine}{footer}</div>}
        {integrated && homePrepared && <IntegratedBlur view={activeTab}/>}
      </motion.div>
      {results&&<LiveSearch pop={searchDialog} items={results} lang={lang} close={()=>setMatches(undefined)} choose={choose}/>}
      <dialog className="cw-activity" ref={drawerDialog} onCancel={e=>{e.preventDefault();setShowActiveDrawer(false)}} onClick={e=>{if(e.target===drawerDialog.current)setShowActiveDrawer(false)}}>
        <aside className="v5-drawer" onClick={e=>e.stopPropagation()}>
          <div className="cw-live-dialog-title"><h2>{copy("已开启","Active")}</h2><button aria-label={copy("关闭","Close")} onClick={()=>setShowActiveDrawer(false)}><X size={17}/></button></div>
          {!totalActiveCount&&<p className="cw-empty">{copy('暂时没有开启的功能。','No active features.')}</p>}
          {TABS.map(t=>{
            const items=activeEntries.filter(n=>n.tab===t.id)
            return items.length?<section key={t.id}>
              <h3>{tr(t.label,lang)} <small>{items.length}</small></h3>
              {items.map(n=><button key={n.id} onClick={()=>{
                setShowActiveDrawer(false)
                if(n.section)choose({tab:t.id,section:n.section,title:n.label})
                else setActiveTab(t.id)
              }}><Check size={14}/><span>{n.label}</span><ChevronRight size={15}/></button>)}
            </section>:null
          })}
        </aside></dialog>
      {booting&&<div className="v5-shade cw-boot-controls" data-error={!!problem} style={{alignItems:'center',justifyContent:'center',flexDirection:'column',gap:18,background:'var(--canvas-bg)'}}>
        {problem&&<><Crown size={32} color="var(--brand-gold)"/><strong role="alert">{problem}</strong></>}
        <button className="cw-live-button" onClick={handleCloseWindow}>{copy('关闭','Close')}</button></div>}
      {detached&&<ToolSummary sheet={detached} english={english} animate={motionRich} notice={snapshot?.notice} recall={()=>void send("recall")}/>}
      <dialog ref={dialog} aria-label={sheet?.title} data-agreement={sheet?.agreement} className="cw-live-dialog cw-scroll" onCancel={e=>{e.preventDefault();closeDialog()}}
        onScroll={e=>{const el=e.currentTarget;if(sheet?.agreement&&el.scrollTop+el.clientHeight>=el.scrollHeight-2)void send('read_end',{id:sheet.id})}}>
        {sheet&&!sheet.agreement&&<ToolPage key={sheet.id} sheet={sheet} en={lang==='en'} act={act}
          scale={snapshot?.ui_scale} close={closeDialog} notice={problem||undefined}
          swap={snapshot?.ready?()=>void send('detach',{id:sheet.id}):undefined}/>}
        {sheet?.agreement&&<div key={sheet.id}>
          <div className="cw-live-dialog-title"><h2>{sheet.title}</h2>
            <div className="cw-live-actions">
              {snapshot?.ready&&<button className="cw-live-button" onClick={()=>void send('detach',{id:sheet.id})}>{copy('独立窗口','Separate window')}</button>}
              <button className="cw-live-button" title="Esc" onClick={closeDialog}><X size={16}/></button></div></div>
          {problem&&<div className="v5-status">{problem}</div>}
          <div className="cw-live-dialog-body">{<Form nodes={sheet.children} act={act}/>}</div>
        </div>}
      </dialog>
    </div>
    </AlignmentMotion.Provider>
  )
}
