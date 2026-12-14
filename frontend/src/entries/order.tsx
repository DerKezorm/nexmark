/** The drawn part of dragging entries (MARK-28); the state and the ways are `ordering.tsx`. */
import { GripVertical } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import type { Entry } from './api'
import type { Ordering } from './ordering'

/** One row or tile that can be dragged: the grip "⋮⋮" while reordering goes, and the line where a drop lands. */
export function OrderItem({ ordering, entry, tile = false, children }: { ordering: Ordering; entry: Entry; tile?: boolean; children: ReactNode }) {
  const { t } = useTranslation()
  const can = ordering.draggable(entry)
  const handlers = ordering.item(entry, tile)
  const mark = ordering.mark?.id === entry.id ? ordering.mark.half : null
  const grip = ordering.reorder && can
  const line = tile ? (mark === 'before' ? 'inset-y-1 -left-1.5 w-0.5' : 'inset-y-1 -right-1.5 w-0.5') : mark === 'before' ? 'inset-x-1 top-0 h-0.5' : 'inset-x-1 bottom-0 h-0.5'
  return (
    <div
      className={
        'group/order relative ' +
        (grip ? 'select-none [-webkit-touch-callout:none] ' : '') +
        (ordering.lifted === entry.id ? 'z-10 scale-[1.01] rounded-[10px] opacity-80 shadow-xl ring-2 ring-accent-500 ' : '')
      }
      draggable={can}
      aria-keyshortcuts={grip ? 'Alt+ArrowUp Alt+ArrowDown Alt+Home Alt+End' : undefined}
      data-order-id={entry.id}
      data-testid="entry-order"
      {...handlers}
    >
      {mark && <span aria-hidden className={'absolute z-20 rounded bg-accent-500 ' + line} data-testid={`entry-order-${mark}`} />}
      {grip && (
        <span
          className={
            'absolute z-10 hidden cursor-grab rounded text-mist-500 group-hover/order:flex group-focus-within/order:flex pointer-coarse:flex ' +
            (tile ? 'right-2 top-2 bg-ink-900/80 p-0.5' : 'left-0.5 top-1/2 -translate-y-1/2')
          }
          title={t('entries.order.grip')}
          aria-hidden
          data-testid="entry-grip"
        >
          <GripVertical className="h-4 w-4" />
        </span>
      )}
      {children}
    </div>
  )
}
