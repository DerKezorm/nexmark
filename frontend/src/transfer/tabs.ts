import type { ReactNode } from 'react'

export type TransferTab = { key: string; render: () => ReactNode }

/** The tabs of the card "Import und Export", in their order: `import` (MARK-15), `export` (MARK-16). */
export const TRANSFER_TABS: TransferTab[] = []
