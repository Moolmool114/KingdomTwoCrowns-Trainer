import { createContext, useContext, useEffect, useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from "react"
import { Minus, Plus, Search } from "lucide-react"
import type { UiLang } from "@/data/i18n"
import { LiquidGlassCard } from "./LiquidGlass"
import "./alignment.css"

export const wording = (lang: UiLang, zh: string, en: string) => lang === "zh" ? zh : en
export const AlignmentMotion = createContext(true)
const previewValues = new Map<string, unknown>()

export function usePreviewState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => previewValues.has(key) ? previewValues.get(key) as T : initial)
  useEffect(() => { previewValues.set(key, value) }, [key, value])
  return [value, setValue] as const
}

export function ControlButton({ tone = "neutral", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: "neutral" | "primary" | "danger"
}) {
  return <button type="button" className={`cw-align-button ${className}`} data-tone={tone} {...props} />
}

export function PreviewPane({ children, accent, ...props }: HTMLAttributes<HTMLDivElement> & { accent?: string }) {
  const enabled = useContext(AlignmentMotion)
  return <LiquidGlassCard className="cw-align-pane" accent={accent} enabled={enabled}>
    <div className="cw-align-pane-content" {...props}>{children}</div>
  </LiquidGlassCard>
}

export function Quantity({ label, amount, max, min = 1, onAmount, disabled }: {
  label: string; amount: string; max: number; min?: number; onAmount: (value: string) => void; disabled?: boolean
}) {
  const parsed = wholeNumber(amount, min, max)
  const step = (direction: number) => onAmount(String(Math.min(max, Math.max(min, (parsed ?? min) + direction))))
  return <div className="cw-align-quantity">
    <ControlButton aria-label={`${label} −1`} disabled={disabled || parsed === min} onClick={() => step(-1)}><Minus size={13} /></ControlButton>
    <input className="cw-align-field tabular-nums" aria-label={label} aria-invalid={parsed === null} disabled={disabled}
      inputMode="numeric" value={amount} onChange={event => onAmount(event.currentTarget.value)} />
    <ControlButton aria-label={`${label} +1`} disabled={disabled || parsed === max} onClick={() => step(1)}><Plus size={13} /></ControlButton>
  </div>
}

export function wholeNumber(value: string, min: number, max: number) {
  if (!/^\d+$/.test(value.trim())) return null
  const amount = Number(value)
  return Number.isSafeInteger(amount) && amount >= min && amount <= max ? amount : null
}

export function SearchField({ label, value, onChange }: {
  label: string; value: string; onChange: (value: string) => void
}) {
  return <label className="cw-align-search">
    <Search size={15} aria-hidden />
    <input aria-label={label} placeholder={label} value={value} onChange={event => onChange(event.currentTarget.value)} />
  </label>
}

export function Choices<T extends string>({ choices, selected, onSelect, label, disabled }: {
  choices: ReadonlyArray<readonly [T, string]>; selected: T; onSelect: (value: T) => void; label: string; disabled?: boolean
}) {
  return <div className="cw-align-choices" role="group" aria-label={label}>
    {choices.map(([id, caption]) => <ControlButton key={id} disabled={disabled} aria-pressed={id === selected}
      onClick={() => onSelect(id)}>{caption}</ControlButton>)}
  </div>
}

export function Receipt({ children, kind = "quiet" }: { children: ReactNode; kind?: "quiet" | "good" | "limit" }) {
  return <div className="cw-align-receipt" data-status={kind} role="status" aria-live="polite">
    <span key={typeof children === "string" ? children : kind}>{children}</span>
  </div>
}

export function Measure({ label, value, total, warn = false, suffix = "" }: {
  label: string; value: number; total: number; warn?: boolean; suffix?: string
}) {
  return <div className="cw-align-measure" data-warn={warn}>
    <div><span>{label}</span><strong className="tabular-nums">{value}{suffix || ` / ${total}`}</strong></div>
    <progress max={total || 1} value={value} aria-label={label} />
  </div>
}
