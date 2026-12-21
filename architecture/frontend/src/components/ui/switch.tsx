import { Switch as SwitchPrimitive } from "@base-ui/react/switch"
import { cn } from "cn"

function Switch({
  className,
  size = "default",
  ...props
}: SwitchPrimitive.Root.Props & {
  size?: "sm" | "default"
}) {
  return (
    <SwitchPrimitive.Root
      onPointerDown={(e) => e.stopPropagation()}
      data-slot="switch"
      data-size={size}
      className={cn(
        "peer group/switch relative inline-flex shrink-0 items-center rounded-full border border-[var(--edge-strong)] transition-all duration-200 outline-none shadow-[inset_0_1px_2px_rgba(0,0,0,0.20)] focus-visible:ring-3 focus-visible:ring-[#f0b429]/35 data-[size=default]:h-[21px] data-[size=default]:w-[38px] data-[size=sm]:h-[17px] data-[size=sm]:w-[31px] data-checked:border-transparent data-checked:bg-[#10b981] data-checked:shadow-[0_0_12px_rgba(16,185,129,0.42)] data-unchecked:bg-[var(--switch-off-bg,rgba(148,163,184,0.28))] data-disabled:cursor-not-allowed data-disabled:opacity-45",
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none block rounded-full bg-white shadow-[0_1px_4px_rgba(0,0,0,0.35)] transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] group-data-[size=default]/switch:size-[15px] group-data-[size=sm]/switch:size-[12px] group-data-[size=default]/switch:data-checked:translate-x-[18px] group-data-[size=sm]/switch:data-checked:translate-x-[14px] group-data-[size=default]/switch:data-unchecked:translate-x-[2px] group-data-[size=sm]/switch:data-unchecked:translate-x-[2px]"
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
