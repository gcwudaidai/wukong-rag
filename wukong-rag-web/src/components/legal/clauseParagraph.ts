/**
 * 自定义条款段落节点 `clauseParagraph`
 *
 * 在普通段落的基础上多带四个属性，用来把正文条款和右侧风险列表串起来：
 *   - clauseId    条款 id，滚动定位 / 应用修订都靠它
 *   - clauseTitle 条款标题（导出时也保留）
 *   - risk        风险等级 high / medium / low，渲染成左侧色条
 *   - resolved    该条款的修订是否已应用
 *
 * 注意：**不能**用 `StarterKit.configure({ paragraph: false })` 把它替换掉。
 * StarterKit 里 `listItem` 的内容声明是 `"paragraph block*"`，一旦 paragraph 节点被移除，
 * schema 校验会直接抛 `SyntaxError: No node type or group 'paragraph' found`，
 * 编辑器创建失败、整个法务审查页白屏。
 *
 * 正确做法是让 paragraph 保留，本节点只认「带 data-clause-id 的 `<p>`」：
 * 普通 `<p>`（甲方 / 乙方 / 条款标题）走 paragraph，条款正文走 clauseParagraph。
 */
import { Extension, mergeAttributes } from '@tiptap/core'
import { Plugin, PluginKey } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import Paragraph from '@tiptap/extension-paragraph'

import type { RiskLevel } from '@/api/legal'

export const ClauseParagraph = Paragraph.extend({
  name: 'clauseParagraph',

  addAttributes() {
    return {
      clauseId: {
        default: null,
        parseHTML: (element) => element.getAttribute('data-clause-id'),
        renderHTML: (attributes) =>
          attributes.clauseId ? { 'data-clause-id': attributes.clauseId as string } : {},
      },
      clauseTitle: {
        default: null,
        parseHTML: (element) => element.getAttribute('data-clause-title'),
        renderHTML: (attributes) =>
          attributes.clauseTitle ? { 'data-clause-title': attributes.clauseTitle as string } : {},
      },
      risk: {
        default: null,
        parseHTML: (element) => element.getAttribute('data-risk'),
        renderHTML: (attributes) => (attributes.risk ? { 'data-risk': attributes.risk as RiskLevel } : {}),
      },
      resolved: {
        default: false,
        parseHTML: (element) => element.getAttribute('data-resolved') === 'true',
        renderHTML: (attributes) => (attributes.resolved ? { 'data-resolved': 'true' } : {}),
      },
    }
  },

  // 只接管带 data-clause-id 的段落；没有该属性的 <p> 仍由 paragraph 节点解析
  parseHTML() {
    return [
      {
        tag: 'p[data-clause-id]',
        // paragraph 的 parse 规则是「任意 <p>」，同样匹配这段 HTML；
        // 规则的默认优先级都是 50，先注册的 paragraph 会赢。这里提到 70 才能抢在它前面。
        priority: 70,
        getAttrs: (element) => {
          if (!(element instanceof HTMLElement)) return false
          if (!element.hasAttribute('data-clause-id')) return false
          return null
        },
      },
    ]
  },

  renderHTML({ node, HTMLAttributes }) {
    const risk = node.attrs.risk as RiskLevel | null
    const classes = ['clause']
    if (risk) classes.push(`clause--${risk}`)
    if (node.attrs.resolved) classes.push('clause--resolved')

    return ['p', mergeAttributes(HTMLAttributes, { class: classes.join(' ') }), 0]
  },
})

/**
 * 「定位闪烁」高亮
 *
 * 不能直接给 ProseMirror 渲染出来的 `<p>` 加 class —— 编辑器下一次重绘会把它抹掉。
 * 正规做法是用 Decoration：把 clauseId 写进一个事务 meta，插件据此生成装饰类 `is-flash`，
 * 重绘时由编辑器自己保证类还在。
 */
export const flashPluginKey = new PluginKey<string | null>('clauseFlash')

export const ClauseFlash = Extension.create({
  name: 'clauseFlash',

  addProseMirrorPlugins() {
    return [
      new Plugin<string | null>({
        key: flashPluginKey,
        state: {
          init: () => null,
          apply(tr, value) {
            const meta = tr.getMeta(flashPluginKey)
            return typeof meta === 'string' || meta === null ? meta : value
          },
        },
        props: {
          decorations(state) {
            const clauseId = flashPluginKey.getState(state)
            if (!clauseId) return DecorationSet.empty
            const decorations: Decoration[] = []
            state.doc.descendants((node, pos) => {
              if (node.type.name === 'clauseParagraph' && node.attrs.clauseId === clauseId) {
                decorations.push(Decoration.node(pos, pos + node.nodeSize, { class: 'is-flash' }))
              }
              return true
            })
            return DecorationSet.create(state.doc, decorations)
          },
        },
      }),
    ]
  },
})
