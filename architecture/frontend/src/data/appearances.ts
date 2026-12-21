import { Droplets, Moon, Sun } from "lucide-react"

// The saved ids predate the labels. Keep the same ids on every surface.
export const materials = [
  { id: "light", label: "日间", title: "柔和日间", sub: "通透明亮浅色", icon: Sun },
  { id: "classic", label: "夜间", title: "深邃夜间", sub: "深海军蓝与皇家金", icon: Moon },
  { id: "glass", label: "液态玻璃", title: "液态玻璃", sub: "月夜倒影与玻璃折射", icon: Droplets },
] as const

export type AppearanceMode = typeof materials[number]["id"]
export const materialOrder = materials.map(item => item.id)
