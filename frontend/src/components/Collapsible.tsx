import { ChevronDown } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'

interface CollapsibleProps {
  icon: ReactNode
  label: string
  count?: number
  children: ReactNode
}

/** 可折叠区块：按钮控制展开，带 aria-expanded；箭头随状态旋转。默认收起，先看回答再看细节。 */
export function Collapsible({ icon, label, count, children }: CollapsibleProps) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  return (
    <section className="border-t border-line pt-2">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls={panelId}
        className="group flex min-h-11 w-full cursor-pointer items-center gap-2 rounded-lg px-2 text-left text-sm font-medium text-ink transition-colors duration-150 hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        <span aria-hidden="true" className="text-ink-muted [&>svg]:size-4">
          {icon}
        </span>
        <span>{label}</span>
        {count !== undefined && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs tabular-nums text-ink-muted">
            {count}
          </span>
        )}
        <ChevronDown
          aria-hidden="true"
          className="ml-auto size-4 text-ink-muted transition-transform duration-200 group-aria-expanded:rotate-180 motion-reduce:transition-none"
        />
      </button>
      {open && (
        <div id={panelId} className="px-2 pt-2">
          {children}
        </div>
      )}
    </section>
  )
}
