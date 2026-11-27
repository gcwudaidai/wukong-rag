/**
 * Markdown 渲染工具
 *
 * - marked 负责把 Markdown 转成 HTML
 * - DOMPurify 负责净化，避免后端返回的内容里混入 <script> / onerror 之类的 XSS 载荷
 * - 没有 DOM 的环境（SSR、Node 脚本）里 DOMPurify 不可用，此时降级成纯文本，
 *   绝不把未净化的 HTML 直接塞进页面
 */
import DOMPurify from 'dompurify'
import { marked } from 'marked'

marked.setOptions({
  gfm: true, // 表格、删除线、任务列表
  breaks: true, // 单个换行也渲染成 <br>，聊天场景更符合直觉
})

const escapeHtml = (input: string): string =>
  input.replace(/[&<>"']/g, (char) => {
    switch (char) {
      case '&':
        return '&amp;'
      case '<':
        return '&lt;'
      case '>':
        return '&gt;'
      case '"':
        return '&quot;'
      default:
        return '&#39;'
    }
  })

export function renderMarkdown(source: string): string {
  if (!source) return ''

  let html: string
  try {
    html = marked.parse(source, { async: false }) as string
  } catch {
    return `<p>${escapeHtml(source)}</p>`
  }

  if (DOMPurify.isSupported) {
    return DOMPurify.sanitize(html, { ADD_ATTR: ['target', 'rel'] })
  }

  return `<p>${escapeHtml(source)}</p>`
}
