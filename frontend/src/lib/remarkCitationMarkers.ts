import type { Link, Root, Text } from 'mdast'
import { visit } from 'unist-util-visit'

/**
 * 把回答正文里的引用标记 `[n]` 变成指向对应引用卡片的链接（`#citation-n`）。
 * 只处理正文文本节点，所以代码块里的 `arr[1]`、Markdown 链接 `[1](url)` 不受影响。
 */
export function remarkCitationMarkers() {
  return (tree: Root) => {
    visit(tree, 'text', (node: Text, index, parent) => {
      // 已经是引用链接里的文字，跳过
      if (parent && parent.type === 'link' && parent.url.startsWith('#citation-')) return
      if (index === undefined || !parent) return

      const parts = node.value.split(/(?<!\[)\[(\d+)\](?!\()/)
      if (parts.length === 1) return

      const replaced: (Text | Link)[] = []
      parts.forEach((part, i) => {
        if (i % 2 === 0) {
          if (part) replaced.push({ type: 'text', value: part })
          return
        }
        const label = `[${part}]`
        replaced.push({
          type: 'link',
          url: `#citation-${part}`,
          title: null,
          children: [{ type: 'text', value: label }],
        })
      })

      parent.children.splice(index, 1, ...replaced)
      // 跳过刚插入的节点，否则链接里的 "[n]" 会被再次匹配
      return index + replaced.length
    })
  }
}
