// wxmd —— 把 Markdown 渲染成可直接粘贴进微信公众号的 HTML。
//
// 设计取舍：
//   - 解析与主题来自 WeMD（markdown-it + 10 套 CSS），它的排版在公众号里是能打的；
//   - 只保留「渲染」这一段：解析 → 套主题 → juice 内联 → 清掉公众号不认的东西；
//   - 微信相关的修补集中在这里，不再散落在各处：
//       * 去掉正文开头的一级标题（编辑器自己有标题字段）
//       * 拆掉 <figure>，避免主题给图片套边框
//       * 图片去掉固定宽高、强制 height:auto
//       * 去掉左右 padding / max-width（手机上会变成单侧缩进）
//       * 删掉 <style> 与 id/class
//
// 用法（stdin 进 JSON，stdout 出 JSON）：
//   echo '{"markdown":"# 标题\n\n正文","theme":"knowledge-base"}' | node render.mjs
import process from 'node:process'
import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { JSDOM } from 'jsdom'

console.log = (...a) => process.stderr.write(a.map(String).join(' ') + '\n')

const require = createRequire(import.meta.url)
const core = require('./vendor/wemd-core.cjs')
const HERE = dirname(fileURLToPath(import.meta.url))

// 公众号里不能加载自定义字体文件，只能靠设备自带字体，所以按平台给字体栈
const FONTS = {
  system: "-apple-system,BlinkMacSystemFont,'PingFang SC','Helvetica Neue','Microsoft YaHei',sans-serif",
  serif: "'Songti SC','STSong','SimSun','Noto Serif CJK SC',Georgia,serif",
  sans: "'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC',sans-serif",
  kai: "'Kaiti SC','STKaiti','KaiTi','Noto Serif CJK SC',serif",
}


/** 展开 CSS 变量（对应 WeMD 的 buildCopyCss → expandCSSVariables）。 */
function expandCssVars(css) {
  const vars = new Map()
  for (const m of css.matchAll(/(--[\w-]+)\s*:\s*([^;}]+)/g)) vars.set(m[1], m[2].trim())
  let out = css
  for (let i = 0; i < 5; i++) {
    const before = out
    out = out.replace(/var\(\s*(--[\w-]+)\s*(?:,\s*([^)]*))?\)/g, (m, name, fb) => vars.get(name) ?? (fb ? fb.trim() : '0'))
    if (out === before) break
  }
  return out
}


/** 把继承来的排版样式落到每个节点上。
 *
 * 公众号会清洗最外层容器的样式（WeMD 源码里写明了这一点），继承下来的 font-size /
 * line-height 会跟着根节点一起丢。WeMD 的做法是走原生选区复制，浏览器会把计算样式
 * 落到每个节点；服务端这边用 jsdom 算出计算样式，再显式写回每个元素。
 */
function flattenInheritedStyles(html) {
  const dom = new JSDOM(`<body>${html}</body>`)
  const { window } = dom
  const root = window.document.body.firstElementChild
  if (!root) return html

  const PROPS = [
    'font-size', 'line-height', 'letter-spacing', 'word-spacing',
    'color', 'text-align', 'font-weight', 'font-style',
  ]
  const apply = (el) => {
    const cs = window.getComputedStyle(el)
    for (const prop of PROPS) {
      const v = cs.getPropertyValue(prop)
      if (v) el.style.setProperty(prop, v)
    }
  }
  root.querySelectorAll('*').forEach((el) => {
    if (el.closest('svg')) return
    apply(el)
  })
  return root.outerHTML
}

/** 按目标字号整体缩放（对应 WeMD 的 scaleContainerFontSize，用真实计算样式）。 */
function scaleFontSize(html, target) {
  const dom = new JSDOM(`<body>${html}</body>`)
  const { window } = dom
  const root = window.document.body.firstElementChild
  if (!root) return html
  const base = Number.parseFloat(window.getComputedStyle(root).fontSize) || 16
  if (!base) return html
  const ratio = target / base
  if (!ratio || ratio === 1) return html

  const PROPS = ['font-size', 'line-height', 'letter-spacing', 'word-spacing']
  const scaleEl = (el) => {
    const cs = window.getComputedStyle(el)
    for (const prop of PROPS) {
      const v = cs.getPropertyValue(prop)
      if (v && v.endsWith('px')) {
        const n = Number.parseFloat(v) * ratio
        el.style.setProperty(prop, `${Math.round(n * 100) / 100}px`)
      }
    }
  }
  root.style.setProperty('font-size', `${target}px`, 'important')
  scaleEl(root)
  root.querySelectorAll('*').forEach((el) => {
    if (el.closest('svg')) return
    scaleEl(el)
  })
  return root.outerHTML
}

const THEME_FILES = {
  'academic-paper': 'Academic-Paper.css',
  'aurora-glass': 'Aurora-Glass.css',
  'bauhaus': 'Bauhaus.css',
  'cyberpunk-neon': 'Cyberpunk-Neon.css',
  'knowledge-base': 'Knowledge-Base.css',
  'luxury-gold': 'Luxury-Gold.css',
  'morandi-forest': 'Morandi-Forest.css',
  'neo-brutalism': 'Neo-Brutalism.css',
  'receipt': 'Receipt.css',
  'sunset-film': 'Sunset-Film.css',
  'doocs-default': 'doocs-default.css',
  'doocs-grace': 'doocs-grace.css',
  'doocs-simple': 'doocs-simple.css',
}

export const themes = Object.keys(THEME_FILES)

function loadTheme(name, primaryColor) {
  const file = THEME_FILES[name]
  if (!file) return null
  const css = readFileSync(join(HERE, 'themes', file), 'utf8')
  // doocs 系列的主色在构建期留了占位符，这里替换
  return primaryColor ? css.split('__PRIMARY__').join(primaryColor) : css
}

/** 只做公众号侧必须的一步：去掉 <style> 和 id/class（样式已内联）。 */
function fixForWechat(html) {
  return html
    .replace(/<style[\s\S]*?<\/style>/gi, '')
    .replace(/\s(?:id|class)="[^"]*"/gi, '')
    .replace(/\sdata-tool="[^"]*"/gi, '')
    // 根容器：宽度交给微信，左右留白去掉；保留上下 padding
    .replace(/(<section[^>]*style="[^"]*?)padding:\s*([^;"]+)/gi, (m, pre, val) => {
      const parts = val.trim().split(/\s+/)
      const vertical = parts.length >= 2 ? parts[0] : '0'
      return `${pre}padding:${vertical} 0`
    })
    .replace(/(<section[^>]*style="[^"]*?)max-width:\s*[^;"]+/gi, '$1max-width:100%')
    .replace(/(<section[^>]*style="[^"]*?)margin:\s*0 auto/gi, '$1margin:0')
}

/** 主入口：Markdown → 内联样式的 HTML。 */
export function render(markdown, theme = 'knowledge-base', options = {}) {
  const css = expandCssVars(loadTheme(theme, options.primaryColor))
  if (!css) throw new Error(`未知主题 ${theme}；可用：${themes.join(', ')}`)

  // WeMD 的主题靠 formatMarkdown 把标题文字包进 .content 之类的结构里，少了这一步会明显不像
  const prepared = core.formatMarkdown ? core.formatMarkdown(markdown || '', core.DEFAULT_FORMAT_OPTIONS) : (markdown || '')
  const parser = core.createMarkdownParser({ mathRenderer: 'katex', showMacBar: options.showMacBar !== false })
  const raw = parser.render(prepared)
  let styled = core.processHtml(raw, css, true, true)
  styled = fixForWechat(styled)

  // 字体：主题里的 font-family 换成指定的字体栈（公众号只能依赖设备字体）
  const font = FONTS[options.font]
  if (font) {
    styled = styled.replace(/<section([^>]*?)style="([^"]*)"/i, (m, pre, style) => {
      const cleaned = style.replace(/font-family:[^;"]+;?/gi, '')
      return `<section${pre}style="font-family:${font};${cleaned}"`
    })
    styled = styled.replace(/<section(?![^>]*style=)([^>]*)>/i, `<section$1 style="font-family:${font};">`)
  }
  // 继承样式落到节点上（对应 WeMD 的原生选区复制）
  styled = flattenInheritedStyles(styled)

  // 字号缩放（WeMD 复制时按用户设置缩放整篇）
  if (options.fontSize) styled = scaleFontSize(styled, Number(options.fontSize))
  return styled
}

async function main() {
  const raw = await new Promise((resolve) => {
    let buf = ''
    process.stdin.setEncoding('utf8')
    process.stdin.on('data', (c) => (buf += c))
    process.stdin.on('end', () => resolve(buf))
  })
  try {
    const input = JSON.parse(raw || '{}')
    const html = render(input.markdown ?? '', input.theme ?? 'knowledge-base', input.options ?? {})
    void 0
    process.stdout.write(JSON.stringify({ ok: true, html, theme: input.theme ?? 'knowledge-base', themes }))
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(e?.message || e) }))
  }
}

main().catch((e) => {
  process.stdout.write(JSON.stringify({ ok: false, error: String(e?.message || e) }))
  process.exit(0)
})
