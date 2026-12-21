import rawLocale from "../../../assets/locales/en.json"

export type UiLang = "zh" | "en"

interface LocaleData {
  exact?: Record<string, string>
  phrases?: Record<string, string>
  templates?: Record<string, string>
  [key: string]: unknown
}

const data = rawLocale as LocaleData

// Merge `exact` with any top-level string-to-string entries in en.json + v5 chrome additions
const EXACT: Record<string, string> = {
  ...(data.exact ?? {}),
  经典: "Classic",
  液态玻璃: "Liquid Glass",
  日间: "Daylight",
  夜间: "Night",
  "材质已切换：": "Theme changed to ",
  深邃夜间: "Night",
  月夜倒影与玻璃折射: "Moonlit reflections",
  深海军蓝与皇家金: "Midnight navy and royal gold",
  通透明亮浅色: "Soft, bright surfaces",
  经典深邃: "Classic Dark",
  通透液态玻璃: "Liquid Glass",
  柔和日间: "Daylight",
  欢迎页: "Welcome",
  说明书: "Manual",
  当前生效: "Active",
  当前生效总览: "Active Features",
  完成排版: "Done",
  宽敞单列: "1 Column",
  标准双列: "2 Columns",
  紧凑三列: "3 Columns",
  游戏适配: "Game Adaptation",
  游戏文件补丁: "Game File Patch",
  已开启: "Enabled",
  已关闭: "Disabled",
  未开启: "Off",
  已执行: "Executed",
  "自动（本机君主）": "Auto (Local Monarch)",
  "P1 君主": "P1 Monarch",
  "P2 君主": "P2 Monarch",
  最近可招募: "Nearest Recruitable",
}

for (const [k, v] of Object.entries(data)) {
  if (k !== "exact" && k !== "phrases" && k !== "templates" && k !== "schema" && typeof v === "string") {
    EXACT[k] = v
  }
}

const PHRASES: Record<string, string> = data.phrases ?? {}
const PHRASE_KEYS = Object.keys(PHRASES).sort((a, b) => b.length - a.length)

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
}

const PHRASE_REGEX =
  PHRASE_KEYS.length > 0 ? new RegExp(PHRASE_KEYS.map(escapeRegExp).join("|"), "g") : null

interface CompiledTemplate {
  prefix: string
  regex: RegExp
  target: string
}

const TEMPLATES: CompiledTemplate[] = Object.entries(data.templates ?? {})
  .map(([source, target]) => {
    const tokens = source.split(/(\{\d+\})/)
    let pattern = ""
    for (const tok of tokens) {
      if (/^\{\d+\}$/.test(tok)) {
        pattern += "([\\s\\S]+?)"
      } else {
        pattern += escapeRegExp(tok)
      }
    }
    return {
      prefix: tokens[0] ?? "",
      regex: new RegExp(`^${pattern}$`),
      target,
    }
  })
  .sort((a, b) => b.prefix.length - a.prefix.length)

const CJK_RE = /[\u3400-\u9fff]/
const LEADING_EMOJI_RE = /^([\p{Emoji_Presentation}\p{Extended_Pictographic}\uFE0F\u200D]+\s*)/u
const CACHE = new Map<string, string>()

function translateCore(text: string): string {
  if (!text || !CJK_RE.test(text)) return text
  const hit = CACHE.get(text)
  if (hit !== undefined) return hit

  let out: string | undefined = EXACT[text]

  // Handle leading emoji prefix like "👑 君主绝对无敌 / 皇冠不落" if exact dict stores without emoji
  if (out === undefined) {
    const em = text.match(LEADING_EMOJI_RE)
    if (em && em[1]) {
      const stripped = text.slice(em[1].length)
      if (EXACT[stripped]) {
        out = `${em[1]}${EXACT[stripped]}`
      }
    }
  }

  if (out === undefined) {
    for (const tpl of TEMPLATES) {
      if (tpl.prefix && !text.startsWith(tpl.prefix)) continue
      const m = text.match(tpl.regex)
      if (m) {
        out = tpl.target.replace(/\{(\d+)\}/g, (_, idxStr) => {
          const idx = Number(idxStr) + 1
          return m[idx] !== undefined ? translateCore(m[idx]) : ""
        })
        break
      }
    }
  }

  if (out === undefined) {
    let val = text
    if (PHRASE_REGEX) {
      val = val.replace(PHRASE_REGEX, (m) => PHRASES[m] ?? m)
    }
    val = val.replace(/(\d+)人/g, "$1 recruits")
    out = val
  }

  if (CACHE.size > 5000) CACHE.clear()
  CACHE.set(text, out)
  return out
}

export function tr(text: string, lang: UiLang): string {
  if (lang !== "en" || !text) return text
  return translateCore(text)
}
