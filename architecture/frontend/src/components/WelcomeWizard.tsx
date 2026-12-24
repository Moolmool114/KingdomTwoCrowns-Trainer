import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { AnimatePresence, motion, type Variants } from "motion/react"
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  Check,
  Copy,
  Crown,
  Download,
  ExternalLink,
  Minus,
  Pin,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Volume2,
  X,
} from "lucide-react"
import {
  AGREEMENT_PHRASES,
  AGREEMENT_SECTIONS,
  APP_META,
  PLAY_ADVISORY,
} from "@/data/crownwatchData"
import { tr } from "@/data/i18n"

import { GlassScene } from "@/components/GlassScene"
import { materials, materialOrder, type AppearanceMode } from "@/data/appearances"
export type { AppearanceMode } from "@/data/appearances"

export type WelcomeGate = {
  id:string
  preferences:{effect:boolean;material:AppearanceMode;pinned:boolean;sound:boolean;quiet:boolean}
} & ({
  phase:"agreement"
  required:boolean
  replay:boolean
  canEnter:boolean
  canReview:boolean
  reached:number
  document:{
    version:string
    language:"zh"|"en"
    confirmation_phrase:string
    author_line:string
    sections:typeof AGREEMENT_SECTIONS
  }
  signature:"verified"|"failed"|"development"|"unknown"
  diagnostics:boolean
  optIn:boolean
  noRemind:boolean
  noHome:boolean
} | {phase:"advisory";seconds:number})

interface WelcomeWizardProps {
  lang: "zh" | "en"
  onChangeLang: (lang: "zh" | "en") => void
  appearance: AppearanceMode
  onChangeAppearance: (mode: AppearanceMode) => void
  motionRich: boolean
  motionEnabled?: boolean
  onChangeMotion: (v: boolean) => void
  ontop: boolean
  onChangeOntop: (v: boolean) => void
  sound: boolean
  onChangeSound: (v: boolean) => void
  onOpenRightsToolbox: () => void
  onOpenAuthorHome: () => void
  onStartDrag?:()=>void
  caption?: ReturnType<typeof import("../motionTools").useCaption>
  onMinimize: () => void
  onClose: () => void
  onFinish: () => void
  onPrepare?:(prime?:boolean)=>void
  onLaunch?:()=>void
  onLeave?:()=>void
  preview?:boolean
  crossing?: boolean
  modalOpen?: boolean
  gate?:WelcomeGate
  issue?:string
  busy?:boolean
  onGate?:(action:string, values?:object)=>void
}

/**
 * 6 Luminous Fluid Palettes (drawn strictly from Crownwatch's own accent colors, morphing on every step)
 * Step 0: Hello (Gold + Sky + Cobalt)
 * Step 1: Language (Sky + Mint + Warm Gold)
 * Step 2: Appearance (Rose + Royal Gold + Violet)
 * Step 3: Feel (Violet + Mint + Sky)
 * Step 4: User Agreement (Royal Gold + Teal + Sapphire)
 * Step 5: Before You Play Advisory (Warm Amber + Emerald + Rose Petal)
 */
const LIGHT_PALETTES = [
  { base: "#f5f7fc", a: "#f5c142", b: "#58a6ff", c: "#38bdf8", d: "#f7a8b8" },
  { base: "#f2f8fa", a: "#38bdf8", b: "#34d399", c: "#60a5fa", d: "#f5c451" },
  { base: "#faf4f7", a: "#f4728c", b: "#f0b429", c: "#a78bfa", d: "#38bdf8" },
  { base: "#f4f5fc", a: "#a78bfa", b: "#2dd496", c: "#38bdf8", d: "#f0b429" },
  { base: "#f7f7fb", a: "#eab308", b: "#2dd4bf", c: "#60a5fa", d: "#c084fc" },
  { base: "#faf7f2", a: "#f0b429", b: "#34d399", c: "#fb923c", d: "#f4728c" },
]

const DARK_PALETTES = [
  { base: "#0a0f1c", a: "#f0b429", b: "#3b82f6", c: "#38bdf8", d: "#f06478" },
  { base: "#08111c", a: "#38bdf8", b: "#2dd496", c: "#60a5fa", d: "#f0b429" },
  { base: "#120c1b", a: "#f06478", b: "#f0b429", c: "#a78bfa", d: "#38bdf8" },
  { base: "#0c0e1f", a: "#a78bfa", b: "#2dd496", c: "#38bdf8", d: "#f0b429" },
  { base: "#0b101d", a: "#f0b429", b: "#2dd4bf", c: "#3b82f6", d: "#8b5cf6" },
  { base: "#101219", a: "#f0b429", b: "#22b07d", c: "#f59e0b", d: "#ef6073" },
]

const COPY = {
  zh: {
    skip: "跳过",
    helloWords: ["你好，", "君主"],
    welcomeWords: ["欢迎来到", "Crownwatch"],
    subWords: ["王国：两位君主", "· 多功能辅助工具"],
    step1Title: "选择界面语言",
    step2Title: "外观与材质",
    step2Auto: "自动轮换预览中 · 点选即刻生效",
    step2Locked: "已实时切换材质 · 顶栏可随时更改",
    step3Title: "定制游玩手感",
    step3Sub: "点选即刻生效",
    step4Title: "用户协议与免责声明",
    step5Title: "开始游玩前",
    mMotion: "界面动效",
    mMotionSub: "弹簧切页、折射光影与平滑折叠",
    mOntop: "窗口置顶",
    mOntopSub: "单屏游玩时保持悬浮在最前",
    mSound: "软件音效",
    mSoundSub: "开关确认与突袭预警音频反馈",
    on: "开启",
    off: "关闭",
    freeTag: "免费发布 · 请勿付费购买",
    sigVerified: "发行完整性校验通过",
    scrollHint: "请向下滚动至协议末尾",
    scrollDone: "已读至协议末尾",
    inputPlaceholder: "在此粘贴或输入上方确认语…",
    phraseMatched: "确认文字正确",
    phraseMismatch: "确认文字与上方不一致",
    copy: "复制",
    copied: "已复制",
    fill: "一键填入",
    noRemind: "下次不再提醒协议",
    noHome: "下次不再打开作者主页",
    uxPlan: "参加体验改善计划 · 自动发送简明诊断",
    rightsBox: "维权工具箱",
    authorHome: "作者主页",
    exportAgreement: "导出协议",
    contactAuthor: "联系方式 · B站私信",
    advisoryWait: "请阅读上方提示",
    advisoryReady: "阅读完成",
  },
  en: {
    skip: "Skip",
    helloWords: ["Hello,", "Monarch"],
    welcomeWords: ["Welcome to", "Crownwatch"],
    subWords: ["Kingdom Two Crowns", "· Companion Console"],
    step1Title: "Choose Language",
    step2Title: "Appearance & Material",
    step2Auto: "Auto-cycling styles · click to apply live",
    step2Locked: "Applied live · switch anytime on top bar",
    step3Title: "Tune Your Feel",
    step3Sub: "Changes take effect immediately",
    step4Title: "User Agreement & Disclaimer",
    step5Title: "Before you play",
    mMotion: "Interface Motion",
    mMotionSub: "Spring transitions, specular light & smooth folds",
    mOntop: "Always on Top",
    mOntopSub: "Float above single-monitor gameplay",
    mSound: "Audio Cues",
    mSoundSub: "Tactile chimes & directional raid alerts",
    on: "On",
    off: "Off",
    freeTag: "Free Release · Never Pay Resellers",
    sigVerified: "Release Integrity Verified",
    scrollHint: "Scroll to the end of the agreement",
    scrollDone: "Reached end of agreement",
    inputPlaceholder: "Paste or type the confirmation phrase above…",
    phraseMatched: "Confirmation phrase verified",
    phraseMismatch: "Phrase does not match above",
    copy: "Copy",
    copied: "Copied",
    fill: "Fill",
    noRemind: "Don’t remind me about this agreement",
    noHome: "Do not open author homepage next time",
    uxPlan: "Join UX Improvement Plan · Brief diagnostics",
    rightsBox: "Anti-Reseller Toolbox",
    authorHome: "Author Page",
    exportAgreement: "Export Agreement",
    contactAuthor: "Contact · Bilibili DM",
    advisoryWait: "Please read the note above",
    advisoryReady: "Ready to enter",
  },
} as const

/**
 * Character-by-character spring entrance (right -> left with spring overshoot rebound)
 * and right -> left exit when advancing forward (mirrored when going back).
 */
const charVariants: Variants = {
  enter: (custom: { getDir: () => number; idx: number; baseDelay: number; instant: boolean }) =>
    custom.instant
      ? { x: 0, opacity: 1, filter: "blur(0px)" }
      : {
          x: custom.getDir() >= 0 ? 74 : -74,
          opacity: 0,
          filter: "blur(6px)",
        },
  center: (custom: { getDir: () => number; idx: number; baseDelay: number; instant: boolean }) => ({
    x: 0,
    opacity: 1,
    filter: "blur(0px)",
    transition: custom.instant
      ? { duration: 0.01 }
      : {
          x: {
            type: "spring",
            stiffness: 235,
            damping: 12.2,
            mass: 0.86,
            delay: custom.baseDelay + custom.idx * 0.028,
          },
          opacity: { duration: 0.2, delay: custom.baseDelay + custom.idx * 0.028 },
          filter: { duration: 0.24, delay: custom.baseDelay + custom.idx * 0.028 },
        },
  }),
  exit: (custom: { getDir: () => number; idx: number; baseDelay: number; instant: boolean }) => ({
    x: custom.instant ? 0 : custom.getDir() >= 0 ? -70 : 70,
    opacity: 0,
    filter: custom.instant ? "blur(0px)" : "blur(5px)",
    transition: custom.instant
      ? { duration: 0.01 }
      : {
          duration: 0.21,
          delay: custom.idx * 0.012,
          ease: [0.4, 0, 0.2, 1],
        },
  }),
}

const blockVariants: Variants = {
  enter: (custom: { getDir: () => number; delay: number; instant: boolean }) =>
    custom.instant ? { opacity: 1, x: 0, y: 0 } : { opacity: 0, x: custom.getDir() >= 0 ? 54 : -54, y: 4 },
  center: (custom: { getDir: () => number; delay: number; instant: boolean }) => ({
    opacity: 1,
    x: 0,
    y: 0,
    transition: custom.instant
      ? { duration: 0.01 }
      : {
          type: "spring",
          stiffness: 255,
          damping: 21,
          delay: custom.delay,
        },
  }),
  exit: (custom: { getDir: () => number; delay: number; instant: boolean }) => ({
    opacity: 0,
    x: custom.instant ? 0 : custom.getDir() >= 0 ? -48 : 48,
    transition: custom.instant ? { duration: 0.01 } : { duration: 0.2, ease: [0.4, 0, 0.2, 1] },
  }),
}

/**
 * Key fix: `KineticSpringText` animates characters on slide mount, NOT re-flying from +-74px
 * when `lang` is toggled in-place on Slide 1!
 */
function KineticSpringText({
  text,
  getDir,
  instant,
  className = "",
  baseDelay = 0,
}: {
  text: string
  getDir: () => number
  instant: boolean
  className?: string
  baseDelay?: number
}) {
  const mountedRef = useRef(false)
  useEffect(() => {
    mountedRef.current = true
  }, [])
  const chars = Array.from(text)
  const skipFly = instant || mountedRef.current

  return (
    <span className={`inline-flex flex-wrap justify-center ${className}`} aria-label={text}>
      {chars.map((ch, idx) => (
        <motion.span
          key={idx}
          custom={{ getDir, idx, baseDelay, instant: skipFly }}
          variants={charVariants}
          initial="enter"
          animate="center"
          exit="exit"
          className="inline-block whitespace-pre"
        >
          {ch}
        </motion.span>
      ))}
    </span>
  )
}

/**
 * Pure Borderless Bold Naked Arrow ("不要按钮，只要一个箭头就好，让箭头变粗一点，省略旁边的 next/back")
 */
function NakedBoldArrow({
  direction,
  onClick,
  ariaLabel,
  color,
  sizeClass = "size-7",
  disabled = false,
  motionRich = true,
  accentGlow = false,
}: {
  direction: "left" | "right"
  onClick: () => void
  ariaLabel: string
  color: string
  sizeClass?: string
  disabled?: boolean
  motionRich?: boolean
  accentGlow?: boolean
}) {
  const Icon = direction === "left" ? ArrowLeft : ArrowRight
  const nudge = direction === "left" ? -5 : 5
  return (
    <motion.button
      type="button"
      aria-label={ariaLabel}
      data-enter={ariaLabel==='Enter Crownwatch' ? '' : undefined}
      disabled={disabled}
      onClick={onClick}
      whileHover={!disabled && motionRich ? { x: nudge, scale: 1.12 } : undefined}
      whileTap={!disabled && motionRich ? { scale: 0.9 } : undefined}
      transition={{ type: "spring", stiffness: 380, damping: 20 }}
      className={`group relative inline-flex items-center justify-center p-3 bg-transparent border-0 outline-none focus:outline-none transition-opacity ${
        disabled ? "opacity-30 cursor-not-allowed" : "opacity-85 hover:opacity-100 cursor-pointer"
      }`}
      style={{
        color,
        filter: accentGlow && !disabled ? "drop-shadow(0 0 12px rgba(240, 180, 41, 0.55))" : undefined,
      }}
    >
      <Icon className={sizeClass} strokeWidth={2.9} />
    </motion.button>
  )
}

function TypewriterGreeting({ dark }: { dark: boolean }) {
  const phrases = [
    "选择你偏好的语言 · 即刻全局生效",
    "Choose your language · instant live switch",
    "简体中文  /  English",
  ]
  const [pIdx, setPIdx] = useState(0)
  const [count, setCount] = useState(0)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    const target = phrases[pIdx]
    let timer: ReturnType<typeof setTimeout>
    if (!deleting && count < target.length) {
      timer = setTimeout(() => setCount((c) => c + 1), 54)
    } else if (!deleting && count === target.length) {
      timer = setTimeout(() => setDeleting(true), 1400)
    } else if (deleting && count > 0) {
      timer = setTimeout(() => setCount((c) => c - 1), 22)
    } else {
      setDeleting(false)
      setPIdx((i) => (i + 1) % phrases.length)
    }
    return () => clearTimeout(timer)
  }, [count, deleting, pIdx])

  return (
    <div
      className="h-6 flex items-center justify-center text-sm font-medium"
      style={{ color: dark ? "rgba(235,242,255,0.74)" : "rgba(30,41,59,0.68)" }}
    >
      <span>{phrases[pIdx].slice(0, count)}</span>
      <span className="ml-0.5 inline-block h-4 w-[2px] animate-pulse bg-[#e5a620]" />
    </div>
  )
}

function AppearanceLiveMock({ mode, lang, glassBackdrop, motionRich }: { mode: AppearanceMode; lang: "zh" | "en"; glassBackdrop: boolean; motionRich: boolean }) {
  const isLight = mode === "light"
  const isGlass = mode === "glass"

  return (
    <motion.div
      data-preview={mode}
      initial={motionRich ? { opacity: 0, scale: 0.96, y: 6 } : false}
      animate={{ opacity: 1, scale: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.97, y: -4 }}
      transition={{ duration: motionRich ? 0.28 : 0, ease: [0.22, 1, 0.36, 1] }}
      className="relative mx-auto w-full max-w-[400px] overflow-hidden rounded-2xl p-4 shadow-[0_20px_48px_-16px_rgba(15,23,42,0.26)]"
      style={{
        background: isLight
          ? "rgba(255, 255, 255, 0.90)"
          : isGlass
            ? "transparent"
            : "linear-gradient(145deg, #10172a 0%, #0b0f19 100%)",
        border: isLight
          ? "1px solid rgba(15,23,42,0.06)"
          : isGlass
            ? "none"
            : "1px solid rgba(148,175,224,0.16)",
      }}
    >
      {isGlass && !glassBackdrop && <GlassScene motion={false} preview />}
      <div className="relative z-10 space-y-2.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <Crown className="size-3.5 text-[#eab308]" style={isGlass?{color:"#F5B952"}:undefined} />
            <span
              className="font-brand text-xs font-bold tracking-wider"
              style={{ color: isGlass ? "#F5B952" : isLight ? "#b45309" : "#f4c14b" }}
            >
              Crownwatch
            </span>
          </div>
          <span
            className="rounded-full px-2 py-0.5 text-[10px] font-medium"
            style={{
              background: isGlass ? "rgba(245,185,82,.18)" : isLight ? "rgba(16,185,129,0.12)" : "rgba(45,212,150,0.20)",
              color: isGlass ? "#ffe1a6" : isLight ? "#047857" : "#6ee7b7",
            }}
          >
            ● {lang === "zh" ? "欧洲经典 · 第 12 天" : "Classic · Day 12"}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          {[
            { name: lang === "zh" ? "君主绝对无敌" : "God Mode", key: "F1" },
            { name: lang === "zh" ? "免费消费建造" : "Free Spend", key: "F3" },
          ].map((r) => (
            <div
              key={r.name}
                className={`flex items-center justify-between rounded-xl px-3 py-2 ${isGlass ? "glass-surface" : ""}`}
              style={{
                background: isLight
                  ? "#f4f7fb"
                  : isGlass
                      ? undefined
                    : "rgba(24, 34, 58, 0.85)",
              }}
            >
              <div>
                <div
                  className="text-[11.5px] font-semibold"
                  style={{ color: isLight ? "#0f172a" : "#ffffff" }}
                >
                  {r.name}
                </div>
                <div
                  className="font-mono text-[9.5px]"
                  style={{ color: isLight ? "#64748b" : "rgba(226,232,240,0.70)" }}
                >
                  {r.key}
                </div>
              </div>
              <div className="flex h-4 w-7 justify-end rounded-full bg-[#2dd496] p-0.5" style={isGlass?{background:"#F5B952"}:undefined}>
                <div className="size-3 rounded-full bg-white shadow" />
              </div>
            </div>
          ))}
        </div>
      </div>
    </motion.div>
  )
}

export function WelcomeWizard({
  lang,
  onChangeLang,
  appearance,
  onChangeAppearance,
  motionRich,
  motionEnabled=motionRich,
  onChangeMotion,
  ontop,
  onChangeOntop,
  sound,
  onChangeSound,
  onOpenRightsToolbox,
  onOpenAuthorHome,
  caption,onStartDrag,
  onMinimize,
  onClose,
  onFinish, onPrepare, onLaunch, onLeave, preview=false,
  gate, onGate, issue, busy=false, crossing=false,
  modalOpen = false,
}: WelcomeWizardProps) {
  const agreement=gate?.phase==="agreement"?gate:undefined
  const advisory=gate?.phase==="advisory"
  const returning=!!agreement?.canEnter && !agreement.required
  const reviewing=!!agreement?.canReview && !agreement.required
  const translated=!agreement || agreement.document.language===lang
  const enterLabel=agreement?.replay ? (lang==='zh'?'返回主界面':'Back to dashboard') :
    (lang==='zh'?'进入主界面':'Open dashboard')
  const [step, setStep] = useState(advisory?5:reviewing&&!returning?4:0)
  const ordered = !!agreement && !returning
  const reached = agreement?.reached ?? 0
  const dirRef = useRef(1)
  const getDir = () => dirRef.current

  const [autoCycle, setAutoCycle] = useState(true)
  const [userPickedAppearance, setUserPickedAppearance] = useState(false)
  const [demo, setDemo] = useState<AppearanceMode>(appearance)
  const previewMode = autoCycle && motionRich ? demo : appearance

  // Step 4: User Agreement State (`startup_agreement.py` v2026-11-21.1)
  const agreementScrollRef = useRef<HTMLDivElement>(null)
  const agreementInputRef = useRef<HTMLInputElement>(null)
  const [scrollProgress, setScrollProgress] = useState(0)
  const [readToEnd, setReadToEnd] = useState(false)
  const [confirmInput, setConfirmInput] = useState("")
  const [copiedPhrase, setCopiedPhrase] = useState(false)
  const noRemind = true
  const [noHome, setNoHome] = useState(agreement?.noHome??true)
  const [uxPlan, setUxPlan] = useState(agreement?.optIn??false)
  const [agreementShake, setAgreementShake] = useState(0)
  const [agreementErrorHint, setAgreementErrorHint] = useState<string | null>(null)

  // Step 5: Before You Play reading timer (`release_advisory.py`)
  const ADVISORY_SECONDS = gate?.phase==='advisory'?gate.seconds:(lang==='zh'?26:15)
  const [advisoryRemaining, setAdvisoryRemaining] = useState(reviewing?0:ADVISORY_SECONDS)

  const totalSteps = 6
  const t = COPY[lang]
  const targetPhrase = agreement?.document.confirmation_phrase??AGREEMENT_PHRASES[lang]
  const version=agreement?.document.version??APP_META.agreementVersion
  const requiresPhrase=agreement?.required??true
  const phraseMatched = confirmInput.trim() === targetPhrase
  const agreementReady = (!requiresPhrase || (readToEnd && phraseMatched)) && translated
  // Mandatory reading starts only after the backend changes phase. A player
  // who has finished it can still visit every step using the usual arrows.
  const canBrowseAdvisory = !gate ? agreementReady :
    reviewing && translated && (returning || step === 4 || step === 5)
  const [credits,setCredits]=useState(false)
  const note=useRef<HTMLDivElement>(null)
  const manualPage=useRef(false)
  const advisoryReady = advisoryRemaining <= 0
  useEffect(()=>{
    if(step!==5 || manualPage.current || credits)return
    // The entry timer and automatic page turn are independent. A long first
    // page stays put until its final lines have actually been in view.
    const earliest=lang==='zh'?20000:10000
    let elapsed=0,still=0,last=performance.now()
    const stop=()=>{still=0}
    const box=note.current
    box?.addEventListener('scroll',stop,{passive:true})
    const timer=window.setInterval(()=>{
      const now=performance.now(),dt=Math.min(350,now-last)
      last=now
      const current=note.current
      if(!current||document.hidden||manualPage.current||!window.getSelection()?.isCollapsed||
         current.matches(':active')||current.scrollTop+current.clientHeight<current.scrollHeight-3){
        still=0
        if(!document.hidden)elapsed+=dt
        return
      }
      still+=dt
      elapsed+=dt
      if(elapsed>=earliest&&still>=5500)setCredits(true)
    },250)
    return ()=>{clearInterval(timer);box?.removeEventListener('scroll',stop)}
  },[step,lang,credits,ADVISORY_SECONDS])
  useLayoutEffect(()=>{if(note.current)note.current.scrollTop=0},[credits])
  useEffect(()=>{
    if(step!==5){onLeave?.();return}
    if(!onPrepare || !motionRich || crossing)return
    const timer=window.setTimeout(()=>onPrepare(),60)
    const warm=advisoryReady?window.setTimeout(()=>onPrepare(true),advisory?400:1520):0
    return ()=>{window.clearTimeout(timer);window.clearTimeout(warm)}
  },[step,onPrepare,onLeave,crossing,motionRich,advisory,advisoryReady])

  // Live visual theme: starts sunlit pearl; adapts immediately if user selects Classic Dark or Glass!
  const activeVisualTheme: AppearanceMode = userPickedAppearance || gate ? appearance : "light"
  const isDarkCanvas = activeVisualTheme === "classic"
  const isGlassCanvas = activeVisualTheme === "glass"
  const palette = isDarkCanvas ? DARK_PALETTES[step] : LIGHT_PALETTES[step]

  const gold = isGlassCanvas ? "var(--brand-gold)" : "#c98a10"
  const highlight = isGlassCanvas ? gold : "#d99b18"
  const inkPrimary = isDarkCanvas || isGlassCanvas ? "#ffffff" : "#0f172a"
  const inkMuted =
    isGlassCanvas ? "#e0edff" : isDarkCanvas ? "rgba(232, 240, 255, 0.72)" : "rgba(30, 41, 59, 0.64)"
  const hairline =
    isDarkCanvas || isGlassCanvas ? "rgba(255, 255, 255, 0.12)" : "rgba(15, 23, 42, 0.09)"
  const softPane =
    isDarkCanvas || isGlassCanvas ? "rgba(255, 255, 255, 0.08)" : "rgba(255, 255, 255, 0.56)"

  // Reset confirmation phrase if language changes before completion
  useEffect(() => {
    setConfirmInput("")
    setAgreementErrorHint(null)
    setReadToEnd(false)
    setScrollProgress(0)
    if(agreementScrollRef.current)agreementScrollRef.current.scrollTop=0
  }, [lang])

  useEffect(()=>{
    if(advisory){dirRef.current=1;setStep(5)}
  },[advisory])

  // Only the current setup session can unlock the next unvisited page.
  useEffect(()=>{
    if(ordered && reached > step){dirRef.current=1;setStep(reached)}
  },[ordered,reached])

  useEffect(()=>{
    if(agreement?.required && agreement.document.language===lang && readToEnd)onGate?.('read')
  },[agreement?.id,agreement?.document.language,readToEnd,lang])

  // Auto-cycle appearance demo on Step 2
  useEffect(() => {
    if (step !== 2 || !autoCycle || !motionRich) return
    const order = materialOrder
    const timer = setInterval(() => {
      setDemo((cur) => order[(order.indexOf(cur) + 1) % order.length])
    }, 2400)
    return () => clearInterval(timer)
  }, [step, autoCycle,motionRich])

  // Check initial scroll height on Step 4 mount
  useEffect(() => {
    if (step !== 4) return
    // AnimatePresence waits for the previous panel to leave before mounting this one.
    const observer=new ResizeObserver(()=>{
      const el=agreementScrollRef.current
      if(el && el.clientHeight>0 && el.scrollHeight<=el.clientHeight+1)handleAgreementScroll()
    })
    let frame=0
    const connect=()=>{
      if(agreementScrollRef.current)observer.observe(agreementScrollRef.current)
      else frame=requestAnimationFrame(connect)
    }
    connect()
    return ()=>{cancelAnimationFrame(frame);observer.disconnect()}
  }, [step, lang])

  // Smooth reading countdown on Step 5 (`release_advisory.py`)
  useEffect(() => {
    if (step !== 5) return
    if (advisoryRemaining <= 0) return
    const started = performance.now()
    const initial = advisoryRemaining
    let timer = 0
    const tick = () => {
      const elapsed = (performance.now() - started) / 1000
      const next = Math.max(0, initial - elapsed)
      setAdvisoryRemaining(next)
      if (next > 0) {
        timer = window.setTimeout(tick, Math.min(next*1000, motionRich?100:500))
      }
    }
    tick()
    return () => clearTimeout(timer)
  }, [step])

  function go(next: number) {
    if(busy || modalOpen || advisory)return
    if(next===5 && !canBrowseAdvisory)return
    if (next === step || next < 0 || next >= totalSteps) return
    if (ordered && next <= 4 && next > reached) {
      if (next === step+1 && translated) onGate?.('advance',{step:next})
      return
    }
    dirRef.current = next > step ? 1 : -1
    setStep(next)
  }

  function commit(action:'confirm'|'enter') {
    if(!agreement || busy || modalOpen || !translated || (action==='enter' && !returning))return
    onGate?.(action,{noRemind,noHome,optIn:uxPlan,phrase:confirmInput,motion:motionEnabled,
      material:appearance,pinned:ontop,sound})
  }

  function tryAdvance() {
    if(busy||modalOpen)return
    if (step === 4) {
      if (!agreementReady) {
        setAgreementShake((s) => s + 1)
        if (!readToEnd) {
          setAgreementErrorHint(t.scrollHint)
          agreementScrollRef.current?.scrollBy({ top: 240, behavior: motionRich ? "smooth" : "instant" })
        } else if (!phraseMatched) {
          setAgreementErrorHint(confirmInput.trim() ? t.phraseMismatch : t.inputPlaceholder)
          agreementInputRef.current?.focus()
        }
        return
      }
      setAgreementErrorHint(null)
      if(agreement && !returning)commit('confirm')
      else go(5)
      return
    }
    if (step === 5) {
      if (!advisoryReady) return
      onLaunch?.()
      if(advisory)onGate?.('finish')
      else if(reviewing)commit(returning?'enter':'confirm')
      else onFinish()
      return
    }
    if (step < totalSteps - 1) {
      go(step + 1)
    }
  }

  // Guarded keyboard navigation: NEVER double-fires on buttons or hijacks typing inside inputs!
  useEffect(() => {
    if (modalOpen) return
    const onKey = (e: KeyboardEvent) => {
      if(e.repeat||e.isComposing||e.ctrlKey||e.altKey||e.metaKey)return
      if(e.key==='Escape' && agreement?.replay && !busy){
        e.preventDefault()
        onGate?.('cancel')
        return
      }
      const active = document.activeElement as HTMLElement | null
      const tag = active?.tagName
      if (tag === "INPUT" || tag === "TEXTAREA" || active?.isContentEditable) {
        return
      }
      if (e.key === "Enter" && tag === "BUTTON") {
        return
      }
      if (e.key === "ArrowRight" || e.key === "Enter") {
        e.preventDefault()
        tryAdvance()
      } else if (e.key === "ArrowLeft" && step > 0) {
        e.preventDefault()
        go(step - 1)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  })

  function pickAppearance(mode: AppearanceMode) {
    setAutoCycle(false)
    setUserPickedAppearance(true)
    onChangeAppearance(mode)
  }

  function handleAgreementScroll() {
    const el = agreementScrollRef.current
    if (!el) return
    const max = Math.max(1, el.scrollHeight - el.clientHeight)
    const ratio = Math.min(1, Math.max(0, el.scrollTop / max))
    setScrollProgress(ratio)
    if (el.clientHeight>0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 2) {
      if (!readToEnd) setReadToEnd(true)
      if (agreementErrorHint === t.scrollHint) setAgreementErrorHint(null)
    }
  }

  async function handleCopyPhrase(autoFill = false) {
    if(autoFill){
      setConfirmInput(targetPhrase)
      setAgreementErrorHint(null)
      agreementInputRef.current?.focus()
      return
    }
    try {
      await navigator.clipboard.writeText(targetPhrase)
    } catch {
      setAgreementErrorHint(lang==='zh'?'复制失败，请选择一键填入。':'Copy failed. Use Fill instead.')
      return
    }
    setCopiedPhrase(true)
    setTimeout(() => setCopiedPhrase(false), 1400)
    agreementInputRef.current?.focus()
  }

  function handleExportAgreement() {
    if(agreement){onGate?.('export');return}
    const payload = {
      schema: 1,
      product: APP_META.name,
      version: APP_META.version,
      agreement_version: APP_META.agreementVersion,
      language: lang,
      author: APP_META.authorLine,
      confirmation_phrase: targetPhrase,
      preview: true,
      exported_at_utc: new Date().toISOString(),
      sections: AGREEMENT_SECTIONS.map((s) => ({
        title: tr(s.title, lang),
        paragraphs: s.paragraphs.map((p) => tr(p, lang)),
      })),
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `Crownwatch_Agreement_${APP_META.agreementVersion}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const advisoryProgress = 1 - Math.min(1, Math.max(0, advisoryRemaining / ADVISORY_SECONDS))
  const ringCircumference = 2 * Math.PI * 23

  return (
    <motion.div
      data-welcome={step}
      data-route={advisory?'advisory':agreement?.replay?'replay':returning?'returning':agreement?'setup':'preview'}
      key="cw-welcome-wizard-veil"
      initial={motionRich ? { opacity: 0, scale: 1.02, filter: "blur(10px)" } : false}
      animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
      exit={crossing ? {opacity:0,transition:{duration:0}} :
        motionRich
          ? {
              opacity: 0,
              scale: 1.045,
              filter: "blur(18px)",
              transition: { duration: 0.56, ease: [0.22, 1, 0.36, 1] },
            }
          : { opacity: 0, transition: { duration: 0.14 } }
      }
      transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
      className="fixed inset-0 z-50 flex flex-col justify-between overflow-hidden select-none transition-colors duration-700"
      style={{
        backgroundColor: isGlassCanvas ? "#131f34" : palette.base,
        color: inkPrimary,
      }}
    >
      {isGlassCanvas && <GlassScene motion={motionRich} />}
      {/* ====================================================================
       * LUMINOUS FLUID SILK + GAUSSIAN BLUR + CAUSTIC RIBBONS
       * ==================================================================== */}
      <div hidden={isGlassCanvas} className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        <motion.div
          animate={
            motionRich
              ? {
                  backgroundColor: palette.a,
                  x: ["-10%", "22%", "-6%", "-10%"],
                  y: ["-12%", "12%", "-4%", "-12%"],
                  scale: [1, 1.24, 0.94, 1],
                  rotate: [0, 35, -20, 0],
                }
              : { backgroundColor: palette.a }
          }
          transition={{
            backgroundColor: { duration: 0.85, ease: "easeInOut" },
            x: { duration: 10, repeat: Infinity, ease: "easeInOut" },
            y: { duration: 12, repeat: Infinity, ease: "easeInOut" },
            scale: { duration: 9, repeat: Infinity, ease: "easeInOut" },
            rotate: { duration: 16, repeat: Infinity, ease: "easeInOut" },
          }}
          className="absolute -left-24 -top-24 h-[520px] w-[620px] rounded-[46%_54%_62%_38%/44%_56%_44%_56%] blur-[78px]"
          style={{ opacity: isGlassCanvas ? 0.34 : isDarkCanvas ? 0.40 : 0.52 }}
        />

        <motion.div
          animate={
            motionRich
              ? {
                  backgroundColor: palette.b,
                  x: ["12%", "-24%", "8%", "12%"],
                  y: ["8%", "-18%", "14%", "8%"],
                  scale: [1.08, 0.92, 1.22, 1.08],
                  rotate: [0, -40, 25, 0],
                }
              : { backgroundColor: palette.b }
          }
          transition={{
            backgroundColor: { duration: 0.85, ease: "easeInOut" },
            x: { duration: 11, repeat: Infinity, ease: "easeInOut" },
            y: { duration: 9.5, repeat: Infinity, ease: "easeInOut" },
            scale: { duration: 10.5, repeat: Infinity, ease: "easeInOut" },
            rotate: { duration: 18, repeat: Infinity, ease: "easeInOut" },
          }}
          className="absolute -right-20 top-[8%] h-[500px] w-[580px] rounded-[58%_42%_38%_62%/52%_48%_52%_48%] blur-[82px]"
          style={{ opacity: isGlassCanvas ? 0.32 : isDarkCanvas ? 0.36 : 0.48 }}
        />

        <motion.div
          animate={
            motionRich
              ? {
                  backgroundColor: palette.c,
                  x: ["-8%", "18%", "-14%", "-8%"],
                  y: ["10%", "-16%", "4%", "10%"],
                  scale: [0.96, 1.2, 1.02, 0.96],
                }
              : { backgroundColor: palette.c }
          }
          transition={{
            backgroundColor: { duration: 0.85, ease: "easeInOut" },
            x: { duration: 13, repeat: Infinity, ease: "easeInOut" },
            y: { duration: 10, repeat: Infinity, ease: "easeInOut" },
            scale: { duration: 11, repeat: Infinity, ease: "easeInOut" },
          }}
          className="absolute -bottom-28 left-[18%] h-[440px] w-[600px] rounded-[42%_58%_54%_46%/58%_42%_58%_42%] blur-[84px]"
          style={{ opacity: isGlassCanvas ? 0.28 : isDarkCanvas ? 0.34 : 0.46 }}
        />

        <motion.div
          animate={
            motionRich
              ? {
                  backgroundColor: palette.d,
                  x: ["0%", "-20%", "20%", "0%"],
                  y: ["0%", "18%", "-12%", "0%"],
                  scale: [0.9, 1.18, 0.95, 0.9],
                }
              : { backgroundColor: palette.d }
          }
          transition={{
            backgroundColor: { duration: 0.85, ease: "easeInOut" },
            x: { duration: 8.5, repeat: Infinity, ease: "easeInOut" },
            y: { duration: 11.5, repeat: Infinity, ease: "easeInOut" },
            scale: { duration: 8, repeat: Infinity, ease: "easeInOut" },
          }}
          className="absolute left-[38%] top-[28%] h-[300px] w-[380px] rounded-full blur-[72px]"
          style={{ opacity: isGlassCanvas ? 0.24 : isDarkCanvas ? 0.26 : 0.36 }}
        />

        <svg
          viewBox="0 0 1200 720"
          preserveAspectRatio="none"
          className="absolute inset-0 h-full w-full"
          style={{ opacity: isDarkCanvas || isGlassCanvas ? 0.20 : 0.30 }}
        >
          <defs>
            <linearGradient id="cw-silk-a" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor={palette.a} stopOpacity="0" />
              <stop offset="45%" stopColor={palette.a} stopOpacity="0.82" />
              <stop offset="100%" stopColor={palette.b} stopOpacity="0" />
            </linearGradient>
            <linearGradient id="cw-silk-b" x1="100%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor={palette.c} stopOpacity="0" />
              <stop offset="50%" stopColor="#ffffff" stopOpacity="0.9" />
              <stop offset="100%" stopColor={palette.d} stopOpacity="0" />
            </linearGradient>
          </defs>
          <motion.path
            d="M -100 540 C 260 360, 540 660, 920 420 C 1100 310, 1220 380, 1340 320"
            fill="none"
            stroke="url(#cw-silk-a)"
            strokeWidth="3"
            animate={motionRich ? { y: [0, -26, 12, 0] } : undefined}
            transition={{ duration: 9, repeat: Infinity, ease: "easeInOut" }}
          />
          <motion.path
            d="M -100 220 C 220 340, 620 120, 960 280 C 1140 360, 1240 240, 1340 260"
            fill="none"
            stroke="url(#cw-silk-b)"
            strokeWidth="2"
            animate={motionRich ? { y: [0, 22, -14, 0] } : undefined}
            transition={{ duration: 11, repeat: Infinity, ease: "easeInOut" }}
          />
        </svg>
      </div>

      {/* ====================================================================
       * BORDERLESS TOP DRAG BAR (Grab empty space anywhere here to move window)
       * ==================================================================== */}
      <div {...(caption?.events??{onMouseDown:onStartDrag})}
        className="cw-welcome-caption relative z-20 flex h-11 shrink-0 items-center justify-between px-6"
      >
        <div className="flex items-center gap-2 opacity-75 pointer-events-none">
          <Crown className="size-4" style={{color:highlight}} />
          <span
            className="font-brand text-xs font-bold tracking-[0.16em]"
            style={{ color: inkPrimary }}
          >
            CROWNWATCH
          </span>
        </div>

        <div className="flex items-center gap-2.5">
          {(returning || (preview && !gate))&&<button data-skip=""
            type="button"
            disabled={busy||modalOpen||(returning&&!translated)}
            onClick={()=>returning?commit('enter'):onFinish()}
            className="px-3 py-2 text-sm font-medium rounded-full opacity-75 hover:opacity-100 hover:bg-white/25 focus-visible:ring-2 cursor-pointer disabled:opacity-50 disabled:cursor-progress transition"
            style={{ color: inkPrimary }}
          >
            {t.skip}
          </button>}
          <button
            type="button"
            onClick={onMinimize}
            aria-label="Minimize"
            className="flex size-7 items-center justify-center rounded-full transition hover:bg-black/10 cursor-pointer bg-transparent border-0"
            style={{ color: inkMuted }}
          >
            <Minus className="size-3.5" />
          </button>
          <button
            type="button"
            onClick={()=>agreement?.replay?onGate?.('cancel'):onClose()}
            aria-label="Close"
            className="flex size-7 items-center justify-center rounded-full transition hover:text-rose-500 cursor-pointer bg-transparent border-0"
            style={{ color: inkMuted }}
          >
            <X className="size-3.5" />
          </button>
        </div>
      </div>

      {/* ====================================================================
       * CENTER BORDERLESS STAGE (6 Steps)
       * ==================================================================== */}
      <div className="relative z-10 flex flex-1 min-h-0 items-center justify-center px-8 py-2">
        <AnimatePresence mode="wait">
          {/* STEP 0: 欢迎首页 — 逐词语从上到下渐入 + 无界加粗纯箭头（无按钮外框、无文字） */}
          {step === 0 && (
            <motion.div
              key="step-0"
              variants={{
                enter: { opacity: 0 },
                center: { opacity: 1 },
                exit: () => ({
                  x: dirRef.current >= 0 ? -72 : 72,
                  opacity: 0,
                  filter: "blur(6px)",
                  transition: { duration: 0.24, ease: [0.4, 0, 0.2, 1] },
                }),
              }}
              initial={motionRich?"enter":false}
              animate="center"
              exit={motionRich?"exit":undefined}
              className="flex max-w-xl flex-col items-center text-center"
            >
              <motion.div
                initial={motionRich ? { opacity: 0, y: 12, scale: 0.9, filter: "blur(6px)" } : false}
                animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }}
                transition={{ duration: 0.6, delay: 0.06, ease: [0.22, 1, 0.36, 1] }}
                className="mb-5"
              >
                <Crown style={{color:highlight}} className="size-9 drop-shadow-[0_6px_20px_rgba(240,180,41,0.35)]" strokeWidth={2.1} />
              </motion.div>

              <div
                className="flex items-center gap-1.5 text-lg font-medium tracking-wide"
                style={{ color: inkMuted }}
              >
                {t.helloWords.map((word, idx) => (
                  <motion.span
                    key={word}
                    initial={motionRich ? { opacity: 0, y: 14, filter: "blur(6px)" } : false}
                    animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    transition={{ duration: 0.52, delay: 0.28 + idx * 0.2, ease: [0.22, 1, 0.36, 1] }}
                  >
                    {word}
                  </motion.span>
                ))}
              </div>

              <h1
                className="mt-2.5 flex flex-wrap items-baseline justify-center gap-3 text-4xl sm:text-5xl font-bold tracking-tight"
                style={{ color: inkPrimary }}
              >
                {t.welcomeWords.map((word, idx) => (
                  <motion.span
                    key={word}
                    initial={motionRich ? { opacity: 0, y: 18, filter: "blur(8px)" } : false}
                    animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    transition={{ duration: 0.58, delay: 0.72 + idx * 0.26, ease: [0.22, 1, 0.36, 1] }}
                    className={idx === 1 ? "font-brand text-[#c98a10]" : ""}
                  >
                    {word}
                  </motion.span>
                ))}
              </h1>

              <div
                className="mt-3.5 flex flex-wrap items-center justify-center gap-1.5 text-sm sm:text-base"
                style={{ color: inkMuted }}
              >
                {t.subWords.map((phrase, idx) => (
                  <motion.span
                    key={phrase}
                    initial={motionRich ? { opacity: 0, y: 14, filter: "blur(6px)" } : false}
                    animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    transition={{ duration: 0.52, delay: 1.3 + idx * 0.22, ease: [0.22, 1, 0.36, 1] }}
                  >
                    {phrase}
                  </motion.span>
                ))}
              </div>

              {/* Pure Naked Bold Arrow — zero button box, zero label */}
              <motion.div
                initial={motionRich ? { opacity: 0, y: 14 } : false}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5, delay: 1.78, ease: [0.22, 1, 0.36, 1] }}
                className="mt-10"
              >
                <NakedBoldArrow
                  direction="right"
                  onClick={() => go(1)}
                  ariaLabel="Continue"
                  color={inkPrimary}
                  sizeClass="size-8"
                  motionRich={motionRich}
                />
              </motion.div>
            </motion.div>
          )}

          {/* STEP 1: 语言选择（逐字弹簧超位反弹 + 打字机 + 无界语言直选） */}
          {step === 1 && (
            <motion.div
              key="step-1"
              className="flex w-full max-w-md flex-col items-center text-center"
            >
              <h2 className="text-3xl sm:text-4xl font-bold" style={{ color: inkPrimary }}>
                <KineticSpringText text={t.step1Title} getDir={getDir} instant={!motionRich} />
              </h2>

              <motion.div
                custom={{ getDir, delay: 0.14, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-2.5"
              >
                {motionRich?<TypewriterGreeting dark={isDarkCanvas || isGlassCanvas} />:"简体中文  /  English"}
              </motion.div>

              <motion.div
                custom={{ getDir, delay: 0.22, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-10 flex w-full items-center justify-center gap-10"
              >
                {[
                  { id: "zh" as const, title: "简体中文", sub: "中文界面" },
                  { id: "en" as const, title: "English", sub: "English UI" },
                ].map((opt) => {
                  const sel = lang === opt.id
                  return (
                    <motion.button
                      key={opt.id}
                      type="button"
                      whileHover={motionRich ? { y: -2 } : undefined}
                      whileTap={motionRich ? { scale: 0.97 } : undefined}
                      onClick={() => onChangeLang(opt.id)}
                      className="relative flex flex-col items-center gap-1 px-6 py-3 bg-transparent border-0 cursor-pointer transition"
                    >
                      <span
                        className="text-xl font-bold tracking-tight transition-opacity"
                        style={{ color: inkPrimary, opacity: sel ? 1 : 0.45 }}
                      >
                        {opt.title}
                      </span>
                      <span
                        className="text-xs transition-opacity"
                        style={{ color: inkMuted, opacity: sel ? 0.9 : 0.45 }}
                      >
                        {opt.sub}
                      </span>
                      {sel && (
                        <motion.span
                          layoutId="borderless-lang-indicator"
                          transition={{ type: "spring", stiffness: 420, damping: 28 }}
                          className="mt-2 h-[2.5px] w-8 rounded-full" style={{background:highlight}}
                        />
                      )}
                    </motion.button>
                  )
                })}
              </motion.div>
            </motion.div>
          )}

          {/* STEP 2: 外观与材质（自动轮换与点选使用相同顺序） */}
          {step === 2 && (
            <motion.div
              key="step-2"
              className="flex w-full max-w-xl flex-col items-center text-center"
            >
              <h2 className="text-3xl sm:text-4xl font-bold" style={{ color: inkPrimary }}>
                <KineticSpringText text={t.step2Title} getDir={getDir} instant={!motionRich} />
              </h2>
              <motion.p
                custom={{ getDir, delay: 0.12, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-2 text-xs font-medium"
                style={{ color: inkMuted }}
              >
                {autoCycle ? (motionRich?t.step2Auto:lang==="zh"?"点选预览并应用材质":"Choose a material to preview and apply") : t.step2Locked}
              </motion.p>

              <motion.div
                custom={{ getDir, delay: 0.18, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-5 w-full"
              >
                <AnimatePresence mode="wait">
                  <AppearanceLiveMock key={previewMode} mode={previewMode} lang={lang} glassBackdrop={isGlassCanvas} motionRich={motionRich} />
                </AnimatePresence>
              </motion.div>

              <motion.div
                custom={{ getDir, delay: 0.24, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-7 grid w-full grid-cols-3 gap-4"
              >
                {materials.map((opt) => {
                  const Icon = opt.icon
                  const highlighted = previewMode === opt.id
                  return (
                    <motion.button
                      key={opt.id}
                      data-material={opt.id}
                      aria-pressed={appearance === opt.id}
                      data-previewing={highlighted}
                      type="button"
                      whileHover={motionRich ? { y: -2 } : undefined}
                      whileTap={motionRich ? { scale: 0.98 } : undefined}
                      onClick={() => pickAppearance(opt.id)}
                      className="relative flex flex-col items-center gap-1.5 rounded-2xl px-3 py-3.5 text-center bg-transparent border-0 cursor-pointer transition"
                      style={{
                        background: highlighted ? softPane : "transparent",
                      }}
                    >
                      <Icon
                        className="size-4.5 transition-transform"
                        style={{ color: highlighted ? highlight : inkMuted }}
                      />
                      <span
                        className="text-sm font-bold"
                        style={{ color: inkPrimary, opacity: highlighted ? 1 : 0.6 }}
                      >
                        {tr(opt.title, lang)}
                      </span>
                      <span
                        className="text-[11px] leading-snug"
                        style={{ color: inkMuted, opacity: highlighted ? 0.9 : 0.55 }}
                      >
                        {tr(opt.sub, lang)}
                      </span>
                      {highlighted && (
                        <motion.span
                          layoutId="borderless-theme-underline"
                          transition={motionRich ? { type: "spring", stiffness: 400, damping: 28 } : {duration:0}}
                          className="mt-1 h-[2.5px] w-7 rounded-full" style={{background:highlight}}
                        />
                      )}
                    </motion.button>
                  )
                })}
              </motion.div>
            </motion.div>
          )}

          {/* STEP 3: 游玩手感（无界极简呼吸感横线排版） */}
          {step === 3 && (
            <motion.div
              key="step-3"
              className="flex w-full max-w-md flex-col items-center text-center"
            >
              <h2 className="text-3xl sm:text-4xl font-bold" style={{ color: inkPrimary }}>
                <KineticSpringText text={t.step3Title} getDir={getDir} instant={!motionRich} />
              </h2>
              <motion.p
                custom={{ getDir, delay: 0.12, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-2 text-xs font-medium"
                style={{ color: inkMuted }}
              >
                {t.step3Sub}
              </motion.p>

              <motion.div
                custom={{ getDir, delay: 0.2, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                data-glass-lens=""
                className="mt-7 w-full"
              >
                {[
                  { icon: Sparkles, title: t.mMotion, sub: t.mMotionSub, val: motionEnabled, toggle: () => onChangeMotion(!motionEnabled) },
                  { icon: Pin, title: t.mOntop, sub: t.mOntopSub, val: ontop, toggle: () => onChangeOntop(!ontop) },
                  { icon: Volume2, title: t.mSound, sub: t.mSoundSub, val: sound, toggle: () => onChangeSound(!sound) },
                ].map((row, i) => {
                  const Icon = row.icon
                  return (
                    <button
                      key={row.title}
                      type="button"
                      onClick={row.toggle}
                      role="switch"
                      aria-checked={row.val}
                      className="flex w-full items-center justify-between gap-4 py-4 px-2 text-left bg-transparent border-0 cursor-pointer transition hover:opacity-100"
                      style={{
                        borderTop: i === 0 ? "none" : `1px solid ${hairline}`,
                      }}
                    >
                      <div className="flex items-center gap-3.5">
                        <Icon className="size-4.5 shrink-0" style={{color:highlight}} />
                        <div>
                          <div className="text-sm font-semibold" style={{ color: inkPrimary }}>
                            {row.title}
                          </div>
                          <div className="text-xs mt-0.5" style={{ color: inkMuted }}>
                            {row.sub}
                          </div>
                        </div>
                      </div>
                      <span
                        className="flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition-colors duration-200"
                        style={{
                          backgroundColor: row.val ? (isGlassCanvas ? gold : "#2dd496") : hairline,
                          justifyContent: row.val ? "flex-end" : "flex-start",
                        }}
                      >
                        <motion.span
                          layout
                          transition={{ type: "spring", stiffness: 500, damping: 32 }}
                          className="size-4 rounded-full bg-white shadow-sm"
                        />
                      </span>
                    </button>
                  )
                })}
              </motion.div>
            </motion.div>
          )}

          {/* STEP 4: 用户协议与免责声明 (`startup_agreement.py` v2026-11-21.1 完整迁移 + 画卷展开与签章交互动效) */}
          {step === 4 && (
            <motion.div
              key="step-4"
              className="flex h-full max-h-[600px] w-full max-w-2xl flex-col items-center"
            >
              <h2 className="text-2xl sm:text-3xl font-bold shrink-0" style={{ color: inkPrimary }}>
                <KineticSpringText text={t.step4Title} getDir={getDir} instant={!motionRich} />
              </h2>

              {/* Author & Provenance Header Line */}
              <motion.div
                custom={{ getDir, delay: 0.12, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-2 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-xs shrink-0"
              >
                <button
                  type="button"
                  onClick={onOpenAuthorHome}
                  className="inline-flex items-center gap-1 font-semibold bg-transparent border-0 cursor-pointer hover:underline"
                  style={{ color: inkPrimary }}
                >
                  <span>{agreement?.document.author_line??tr(APP_META.authorLine, lang)}</span>
                  <ExternalLink className="size-3 opacity-70" />
                </button>
                <span className="font-semibold text-[#e16d52]">{t.freeTag}</span>
                <span className="inline-flex items-center gap-1 font-medium" style={{color:agreement?.signature==='verified'?'#10b981':agreement?.signature==='failed'?'#e16d52':inkMuted}}>
                  {agreement?.signature==='verified'?<ShieldCheck className="size-3.5" />:<ShieldAlert className="size-3.5" />}
                  <span>{agreement?.signature==='verified'?t.sigVerified:
                    agreement?.signature==='failed'?(lang==='zh'?'发行完整性校验未通过':'Integrity check failed'):
                    !agreement?(lang==='zh'?'欢迎页预览':'Welcome preview'):
                    agreement.signature==='development'?(lang==='zh'?'开发环境':'Development build'):
                    (lang==='zh'?'完整性待确认':'Integrity not verified')} · v{version}</span>
                </span>
              </motion.div>

              {/* Editorial Scroll Unfold Viewport */}
              <motion.div
                initial={motionRich ? { opacity: 0, y: 22, scale: 0.985 } : false}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={
                  motionRich
                    ? { opacity: 0, x: dirRef.current >= 0 ? -48 : 48, transition: { duration: 0.2 } }
                    : undefined
                }
                transition={{ type: "spring", stiffness: 240, damping: 24, delay: 0.16 }}
                className="relative mt-3.5 flex-1 min-h-0 w-full overflow-hidden rounded-2xl backdrop-blur-xl flex flex-col"
                style={{
                  background: isGlassCanvas ? undefined : softPane,
                  boxShadow: isGlassCanvas ? undefined : "0 16px 40px -20px rgba(15,23,42,0.20)",
                }}
              >
                {/* Live Reading Progress Hairline */}
                <div className="h-[2px] w-full shrink-0" style={{ background: hairline }}>
                  <motion.div
                    className={isGlassCanvas ? "h-full bg-[var(--brand-gold)]" : "h-full bg-gradient-to-r from-[#d99b18] to-[#2dd496]"}
                    animate={{ width: `${Math.max(readToEnd ? 100 : 4, scrollProgress * 100)}%` }}
                    transition={{ duration: 0.15 }}
                  />
                </div>

                {/* Full Verbatim 13 Sections from startup_agreement.py */}
                <div
                  ref={agreementScrollRef}
                  onScroll={handleAgreementScroll}
                  tabIndex={0}
                  aria-label={t.step4Title}
                  className="flex-1 overflow-y-auto overscroll-contain px-6 py-4 space-y-4 text-left select-text"
                >
                  {(agreement?.document.sections??AGREEMENT_SECTIONS).map((sec, sIdx) => (
                    <motion.section
                      key={sec.title}
                      initial={motionRich ? { opacity: 0, y: 10 } : false}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.32, delay: Math.min(0.38, 0.18 + sIdx * 0.025) }}
                      className="space-y-1.5"
                    >
                      <h3
                        className="text-[13px] font-bold tracking-wide"
                        style={{ color: sec.alert||/风险自担|at your own risk/i.test(sec.title) ? "#e07a5f" : gold }}
                      >
                        {agreement?sec.title:tr(sec.title, lang)}
                      </h3>
                      {sec.paragraphs.map((p, pIdx) => (
                        <div key={pIdx} className="space-y-1">
                          <p className="text-[12.5px] leading-relaxed" style={{ color: inkPrimary, opacity: 0.88 }}>
                            {agreement?p:tr(p, lang)}
                          </p>
                          {/\[(联系方式|contact[^\]]*)\]/i.test(p) && (
                            <button
                              type="button"
                              onClick={onOpenAuthorHome}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-[#c98a10] hover:underline bg-transparent border-0 cursor-pointer p-0"
                            >
                              <span>{t.contactAuthor}</span>
                              <ExternalLink className="size-3" />
                            </button>
                          )}
                        </div>
                      ))}
                    </motion.section>
                  ))}
                  <div className="pt-2 text-[11px]" style={{ color: inkMuted }}>
                    {lang==='zh'?'协议版本':'Agreement version'} {version}
                  </div>
                </div>

                {/* Floating Gentle Scroll-Down Prompt when not yet at end */}
                <AnimatePresence>
                  {!readToEnd && requiresPhrase && (
                    <motion.button
                      type="button"
                      initial={motionRich ? { opacity: 0, y: 6 } : false}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: 6 }}
                      onClick={() => {
                        const el = agreementScrollRef.current
                        if (el) el.scrollTo({ top: el.scrollHeight, behavior: motionRich ? "smooth" : "instant" })
                      }}
                      className="absolute bottom-2.5 right-4 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium backdrop-blur-md cursor-pointer border-0 shadow-sm"
                      style={{
                        background: isDarkCanvas || isGlassCanvas ? "rgba(15,23,42,0.75)" : "rgba(255,255,255,0.88)",
                        color: gold,
                      }}
                    >
                      <ArrowDown className={motionRich?"size-3 animate-bounce":"size-3"} strokeWidth={2.5} />
                      <span>{t.scrollHint}</span>
                    </motion.button>
                  )}
                </AnimatePresence>
              </motion.div>

              {/* Borderless Confirmation Phrase + Checkboxes + Links */}
              <motion.div
                animate={motionRich && agreementShake > 0 ? { x: [0, -7, 7, -5, 5, 0] } : { x: 0 }}
                transition={{ duration: 0.36 }}
                className="cw-consent mt-3 w-full space-y-2.5 shrink-0"
              >
                {/* Phrase & Copy / Input Row */}
                {requiresPhrase?<><div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold select-all" style={{ color: gold }}>
                      {targetPhrase}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopyPhrase(false)}
                      className="inline-flex items-center gap-1 opacity-75 hover:opacity-100 transition bg-transparent border-0 cursor-pointer p-0 font-medium"
                      style={{ color: inkPrimary }}
                    >
                      {copiedPhrase ? <Check className="size-3 text-[#10b981]" /> : <Copy className="size-3" />}
                      <span>{copiedPhrase ? t.copied : t.copy}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleCopyPhrase(true)}
                      className="opacity-65 hover:opacity-100 transition bg-transparent border-0 cursor-pointer p-0 underline underline-offset-2"
                      style={{ color: inkMuted }}
                    >
                      {t.fill}
                    </button>
                  </div>

                  <span
                    className="text-[11.5px] font-medium"
                    style={{
                      color: agreementErrorHint
                        ? "#e16d52"
                        : agreementReady
                          ? "#10b981"
                          : readToEnd
                            ? inkMuted
                            : gold,
                    }}
                  >
                    {agreementErrorHint ?? (phraseMatched ? (readToEnd ? `✓ ${t.phraseMatched}` : t.scrollHint) : readToEnd ? t.scrollDone : t.scrollHint)}
                  </span>
                </div>

                {/* Borderless Underline Confirmation Input */}
                <div className="relative">
                  <input
                    ref={agreementInputRef}
                    aria-label={lang==='zh'?'协议确认文字':'Agreement confirmation'}
                    type="text"
                    value={confirmInput}
                    onChange={(e) => {
                      setConfirmInput(e.target.value)
                      if (agreementErrorHint) setAgreementErrorHint(null)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.repeat && !e.nativeEvent.isComposing) {
                        e.preventDefault()
                        tryAdvance()
                      }
                    }}
                    placeholder={t.inputPlaceholder}
                    className="w-full bg-transparent px-1 py-1.5 text-[13px] outline-none transition-colors select-text"
                    style={{
                      color: inkPrimary,
                      borderBottom: `1.5px solid ${
                        phraseMatched ? "#10b981" : agreementErrorHint ? "#e16d52" : hairline
                      }`,
                    }}
                  />
                  {phraseMatched && (
                    <motion.span
                      initial={motionRich ? { scale: 0, opacity: 0 } : false}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ type: "spring", stiffness: 450, damping: 22 }}
                      className="absolute right-1 top-1/2 -translate-y-1/2 text-[#10b981]"
                    >
                      <Check className="size-4" strokeWidth={2.8} />
                    </motion.span>
                  )}
                </div>

                </>:<p className="text-xs" style={{color:inkMuted}}>{lang==='zh'?'本机已保存该版本协议的确认记录。':'Your confirmation for this version is saved.'}</p>}
                {/* Minimalist Options + Utility Links Row */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[11.5px]">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                    {[
                      { label: t.noHome, val: noHome, set: setNoHome },
                      ...(agreement?.diagnostics?[{ label: t.uxPlan, val: uxPlan, set: setUxPlan }]:[]),
                    ].map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        role="checkbox" aria-checked={opt.val}
                        onClick={() => opt.set(!opt.val)}
                        className="inline-flex items-center gap-1.5 bg-transparent border-0 p-0 cursor-pointer opacity-80 hover:opacity-100 transition"
                        style={{ color: opt.val ? inkPrimary : inkMuted }}
                      >
                        <span
                          className="flex size-3.5 items-center justify-center rounded-[4px] transition"
                          style={{
                            background: opt.val ? highlight : "transparent",
                            border: opt.val ? "none" : `1.5px solid ${inkMuted}`,
                            color: "#ffffff",
                          }}
                        >
                          {opt.val && <Check className="size-2.5" strokeWidth={3} />}
                        </span>
                        <span>{opt.label}</span>
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-3.5">
                    <button
                      type="button"
                      onClick={onOpenRightsToolbox}
                      className="inline-flex items-center gap-1 bg-transparent border-0 p-0 cursor-pointer opacity-75 hover:opacity-100 hover:underline"
                      style={{ color: inkPrimary }}
                    >
                      <ShieldAlert className="size-3 text-[#d99b18]" />
                      <span>{t.rightsBox}</span>
                    </button>
                    <button
                      type="button"
                      onClick={onOpenAuthorHome}
                      className="bg-transparent border-0 p-0 cursor-pointer opacity-75 hover:opacity-100 hover:underline"
                      style={{ color: inkPrimary }}
                    >
                      {t.authorHome}
                    </button>
                    <button
                      type="button"
                      onClick={handleExportAgreement}
                      className="inline-flex items-center gap-1 bg-transparent border-0 p-0 cursor-pointer opacity-75 hover:opacity-100 hover:underline"
                      style={{ color: inkPrimary }}
                    >
                      <Download className="size-3" />
                      <span>{requiresPhrase?t.exportAgreement:lang==='zh'?'导出确认记录':'Export receipt'}</span>
                    </button>
                  </div>
                </div>
              </motion.div>
            </motion.div>
          )}

          {/* STEP 5: 开始游玩前 (`release_advisory.py` 完整迁移 + 信笺逐段展开 + 阅读圆环进度纯箭头进入) */}
          {step === 5 && (
            <motion.div
              key="step-5"
              className="flex w-full max-w-[830px] max-h-full min-h-0 flex-col items-center"
            >
              <h2 className="text-3xl sm:text-4xl font-bold" style={{ color: inkPrimary }}>
                <KineticSpringText text={t.step5Title} getDir={getDir} instant={!motionRich} />
              </h2>

              <motion.div
                initial={motionRich ? { opacity: 0, y: 24, scale: 0.98 } : false}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={
                  motionRich
                    ? { opacity: 0, x: dirRef.current >= 0 ? -52 : 52, transition: { duration: 0.2 } }
                    : undefined
                }
                transition={{ type: "spring", stiffness: 230, damping: 23, delay: 0.16 }}
                tabIndex={0}
                data-advisory=""
                ref={note}
                aria-label={credits?'贡献者与特别鸣谢':'开始游玩前'}
                className="relative mt-4 w-full h-[min(59dvh,520px)] min-h-0 overflow-y-auto overscroll-contain rounded-2xl px-7 py-5 text-left backdrop-blur-xl select-text"
                style={{
                  background: isGlassCanvas ? undefined : softPane,
                  boxShadow: isGlassCanvas ? undefined : "0 18px 44px -20px rgba(15,23,42,0.22)",
                }}
              >
                <motion.div key={credits?'thanks':'note'} aria-live="polite"
                  initial={motionRich?{opacity:0,x:credits?12:-12}:false} animate={{opacity:1,x:0}}
                  transition={{duration:.22,ease:"easeOut"}}
                  className="space-y-2.5 text-[14px] leading-[1.65]" style={{color:inkPrimary}}>
                  {credits && lang==='zh'?<div className="space-y-2 leading-[1.56]">
                    <h3 className="flex items-center gap-2 text-lg font-bold"><Crown size={20} color={!isDarkCanvas&&!isGlassCanvas?'#95601e':'#f5b952'}/>贡献者与特别鸣谢</h3>
                    <p>软件能够一路更新至今，离不开大家一直以来的支持与帮助。在此，作者也想借这个机会，向为本项目提供过帮助的各位表达诚挚的谢意。</p>
                    <div className="border-y border-current/15 py-2 space-y-1">
                      <p><b>项目作者　如言陌雨</b><br/>项目发起、软件设计、开发与维护。</p>
                      <p><b>特别鸣谢 · 游戏版本适配　Jackof86（GitHub @ofeng486）</b><br/>感谢您在作者暂时停止更新期间，主动为本项目提供了 Steam 2.5.3、2.5.4、2.5.5 版本的社区适配，让大家在游戏频繁更新的那段时间里，依然能够继续使用这款软件。</p>
                    </div>
                    <p><strong>同时，也要感谢每一位参与软件测试、积极反馈问题、提出改进建议以及默默支持本项目的玩家。</strong>软件中有不少功能的诞生、细节的完善以及问题的修复，都离不开大家的参与。</p>
                    <p>也因此，作者在这里呼吁大家积极上报使用过程中遇到的问题。如果方便的话，希望您能够附上当时的游戏版本、所处战役、具体操作以及问题截图，以便作者能够更快地找到问题所在。作者会尽快修复。</p>
                    <p>由于目前软件的功能体量已经很大了，作者暂时不再接受新增功能的建议。<strong>有关 UI 设计的改进建议，以及使用过程中遇到的功能故障等问题，依旧欢迎大家积极反馈。</strong></p>
                    <p className="font-bold">感谢大家的支持(｡･ω･｡)つ🌷。</p>
                  </div>:credits?<div className="space-y-4">
                    <h3 className="flex items-center gap-2 text-lg font-bold"><Crown size={20} color={!isDarkCanvas&&!isGlassCanvas?'#95601e':'#f5b952'}/>{lang==='zh'?'贡献者与鸣谢':'Contributors & thanks'}</h3>
                    <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-5 gap-y-3">
                      <dt className="font-bold">如言陌雨</dt><dd>{lang==='zh'?'项目发起、设计与维护':'Project creator, designer and maintainer'}</dd>
                      <dt className="font-bold">Jackof86 <span className="block text-xs font-normal opacity-80">@ofeng486</span></dt>
                      <dd>{lang==='zh'?'为 Steam 2.5.3、2.5.4 和 2.5.5 提供社区适配，帮助玩家在游戏更新后继续使用工具。':'Community adaptations for Steam 2.5.3, 2.5.4 and 2.5.5, helping players keep playing after updates.'}</dd>
                    </dl>
                    <p className="border-t border-current/15 pt-3">{lang==='zh'?'也感谢每一位参与试玩、提交反馈和协助排查问题的君主。如果遇到异常，欢迎告诉我们当时的战役、操作和实际结果。':'Thank you to everyone who tested a build, reported a bug or helped reproduce it. If something goes wrong, please share your campaign, what you did and what happened.'}</p>
                  </div>:<>

                  {(() => {
                    // Group segments into natural paragraphs following `breakAfter`
                    const groups: Array<typeof PLAY_ADVISORY.zh> = []
                    let cur: typeof PLAY_ADVISORY.zh = []
                    for (const seg of PLAY_ADVISORY[lang]) {
                      cur.push(seg)
                      if (seg.breakAfter) {
                        groups.push(cur)
                        cur = []
                      }
                    }
                    if (cur.length) groups.push(cur)

                    return groups.map((grp, gIdx) => (
                      <motion.p
                        key={gIdx}
                        initial={motionRich ? { opacity: 0, y: 12, filter: "blur(4px)" } : false}
                        animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                        transition={{
                          duration: 0.45,
                          delay: 0.22 + gIdx * 0.12,
                          ease: [0.22, 1, 0.36, 1],
                        }}
                      >
                        {grp.map((seg, idx) => {
                          if (seg.role === "greeting") {
                            return (
                              <span key={idx} className="text-base font-bold" style={{color:isDarkCanvas||isGlassCanvas?"#f5b952":"#95601e"}}>
                                {seg.text}
                              </span>
                            )
                          }
                          if (seg.role === "risk") {
                            return (
                              <span
                                key={idx}
                                className="font-bold underline decoration-[#e15b64]/55 decoration-2 underline-offset-4"
                                style={{ color: isDarkCanvas || isGlassCanvas ? "#fda4af" : "#be123c" }}
                              >
                                {seg.text}
                              </span>
                            )
                          }
                          if (seg.role === "strong") {
                            return (
                              <span key={idx} className="font-bold" style={{ color: inkPrimary }}>
                                {seg.text}
                              </span>
                            )
                          }
                          return (
                            <span key={idx} style={{ color: inkPrimary, opacity: 0.88 }}>
                              {seg.text}
                            </span>
                          )
                        })}
                      </motion.p>
                    ))
                  })()}
                  </>}
                </motion.div>
              </motion.div>
              <div className="mt-1 flex shrink-0 justify-center" role="group" aria-label={lang==='zh'?'阅读卡片':'Reading cards'}>
                {(lang==='zh'?['新版说明与存档提示','贡献者与鸣谢']:['What changed and save safety','Contributors and thanks']).map((name,i)=>
                  <button key={name} type="button" aria-label={name} title={name} aria-pressed={credits===!!i}
                    className="grid size-9 place-items-center rounded-full cursor-pointer focus-visible:outline-2"
                    onClick={()=>{manualPage.current=true;setCredits(!!i)}}>
                    <span className="size-2 rounded-full" style={{background:credits===!!i?isDarkCanvas||isGlassCanvas?'#f5b952':'#95601e':inkPrimary,opacity:credits===!!i?1:.32}}/>
                  </button>)}
              </div>

              {/* Reading Countdown Ring + Naked Bold Entry Arrow */}
              <motion.div
                custom={{ getDir, delay: 0.45, instant: !motionRich }}
                variants={blockVariants}
                initial="enter"
                animate="center"
                exit="exit"
                className="mt-1 flex shrink-0 flex-col items-center gap-1.5"
              >
                <div className="relative flex size-14 items-center justify-center">
                  <svg className="pointer-events-none absolute inset-0 -rotate-90 size-14" viewBox="0 0 56 56">
                    <circle
                      cx="28"
                      cy="28"
                      r="23"
                      fill="none"
                      stroke={hairline}
                      strokeWidth="2.4"
                    />
                    <circle
                      cx="28"
                      cy="28"
                      r="23"
                      fill="none"
                      stroke={advisoryReady ? "#10b981" : "#d99b18"}
                      strokeWidth="2.6"
                      strokeLinecap="round"
                      strokeDasharray={ringCircumference}
                      strokeDashoffset={ringCircumference * (1 - advisoryProgress)}
                    />
                  </svg>

                  {advisoryReady ? (
                    <motion.div
                      initial={motionRich ? { scale: 0.7, opacity: 0 } : false}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ type: "spring", stiffness: 420, damping: 20 }}
                    >
                      <NakedBoldArrow
                        direction="right"
                        onClick={tryAdvance}
                        disabled={busy}
                        ariaLabel="Enter Crownwatch"
                        color={isDarkCanvas || isGlassCanvas ? "#ffd978" : "#0f172a"}
                        sizeClass="size-7"
                        motionRich={motionRich}
                        accentGlow
                      />
                    </motion.div>
                  ) : (
                    <span className="font-mono text-sm font-bold tabular-nums" style={{ color: inkPrimary }}>
                      {Math.ceil(advisoryRemaining)}s
                    </span>
                  )}
                </div>
                <span className="text-[11.5px] font-medium" style={{ color: inkMuted }}>
                  {reviewing ? enterLabel : advisoryReady ? t.advisoryReady : t.advisoryWait}
                </span>
              </motion.div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* ====================================================================
       * BORDERLESS BOTTOM NAVIGATION (Naked Bold Arrows Only — Zero Labels, Zero Button Boxes!)
       * ==================================================================== */}
      {issue&&<div role="alert" className="relative z-20 self-center max-w-[90%] px-4 py-1 text-xs text-center" style={{color:inkPrimary}}>{issue}</div>}
      <div className="relative z-10 flex h-14 shrink-0 items-center justify-between px-8 pb-3">
        <div className="flex-1 flex justify-start">
          {step > 0 && !advisory && (
            <NakedBoldArrow
              direction="left"
              onClick={() => go(step - 1)}
              ariaLabel="Previous"
              color={inkPrimary}
              sizeClass="size-7"
              motionRich={motionRich}
            />
          )}
        </div>

        <div className="flex items-center gap-2">
          {Array.from({ length: totalSteps }, (_, idx) => {
            const lockedForward = advisory || busy || (ordered && idx>reached && idx<5)
              || (idx===5 && !canBrowseAdvisory)
            return (
              <button
                key={idx}
                type="button"
                disabled={lockedForward}
                onClick={() => {
                  if (!lockedForward) go(idx)
                }}
                aria-label={`Step ${idx + 1}`}
                aria-current={idx===step?'step':undefined}
                className={`h-1.5 rounded-full border-0 p-0 transition-all duration-300 ${
                  lockedForward ? "opacity-35 cursor-not-allowed" : "cursor-pointer"
                }`}
                style={{
                  width: idx === step ? 24 : 6.5,
                  backgroundColor:
                    idx === step
                      ? highlight
                      : isDarkCanvas || isGlassCanvas
                        ? "rgba(255,255,255,0.28)"
                        : "rgba(15,23,42,0.18)",
                }}
              />
            )
          })}
        </div>

        <div className="flex-1 flex items-center justify-end">
          {step===4&&agreement&&<button type="button" onClick={tryAdvance} disabled={busy}
            className="text-xs font-semibold py-3 cursor-pointer" style={{color:inkPrimary}}>
            {busy?(lang==='zh'?'正在保存…':'Saving…'):requiresPhrase?(lang==='zh'?'同意并继续':'Agree and continue'):(lang==='zh'?'继续':'Continue')}
          </button>}
          {step > 0 && step < totalSteps - 1 && (
            <NakedBoldArrow
              direction="right"
              onClick={tryAdvance}
              ariaLabel="Next"
              color={step === 4 && agreementReady ? "#d99b18" : inkPrimary}
              sizeClass="size-7"
              disabled={busy}
              motionRich={motionRich}
              accentGlow={step === 4 && agreementReady}
            />
          )}
        </div>
      </div>
    </motion.div>
  )
}
