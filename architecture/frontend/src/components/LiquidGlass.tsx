import { type MouseEvent, type ReactNode, useRef, useEffect } from "react"

interface LiquidGlassCardProps {
  children: ReactNode
  className?: string
  accent?: string
  active?: boolean
  enabled?: boolean
  onClick?: () => void
  style?: React.CSSProperties
}

/**
 * Theme-Adaptive Cursor-Tracking Liquid Specular Tile
 * Works harmoniously across Classic Navy, Transparent Desktop Liquid Glass, and Daylight modes.
 */
export function LiquidGlassCard({
  children,
  className = "",
  accent = "#60a5fa",
  active = false,
  enabled = true,
  onClick,
  style,
}: LiquidGlassCardProps) {
  const ref = useRef<HTMLDivElement>(null)
  const pending=useRef(0)
  const point=useRef({x:0,y:0})
  const clear=()=>{
    cancelAnimationFrame(pending.current)
    pending.current=0
    if(ref.current)delete ref.current.dataset.hover
  }
  useEffect(()=>clear,[enabled])
  const handleMove=(e:MouseEvent<HTMLDivElement>)=>{
    if(!enabled)return
    if(e.buttons && (e.target as Element).closest('[data-appearance="glass"] .cw-slider'))return
    point.current={x:e.clientX,y:e.clientY}
    if(pending.current)return
    pending.current=requestAnimationFrame(()=>{
      pending.current=0
      const node=ref.current
      if(!node)return
      const r=node.getBoundingClientRect()
      node.dataset.hover='true'
      node.style.setProperty('--mx',point.current.x-r.left+'px')
      node.style.setProperty('--my',point.current.y-r.top+'px')
    })
  }

  return (
    <div
      ref={ref}
      onMouseMove={handleMove}
      onMouseLeave={clear}
      onClick={onClick}
      className={`liquid-glass-tile glass-surface relative overflow-hidden rounded-2xl transition-all duration-200 ${className}`}
      style={{
        background: active
          ? `var(--glass-fill, linear-gradient(145deg, ${accent}24 0%, var(--tile-bg) 72%, ${accent}14 100%))`
          : "var(--glass-fill, var(--tile-bg))",
        borderColor: active ? `${accent}78` : "var(--tile-outline,var(--edge))",
        boxShadow: active ? `var(--glass-shadow, 0 8px 22px -10px ${accent}40)` : undefined,
        ...style,
      }}
    >
      {enabled && (
        <div
          className="pointer-events-none absolute inset-0 transition-opacity duration-200"
          style={{
            opacity: "var(--glint,0)",
            background: `radial-gradient(220px circle at var(--mx) var(--my), ${accent}1e, transparent 72%)`,
          }}
        />
      )}
      <div className="relative z-10 h-full">{children}</div>
    </div>
  )
}
