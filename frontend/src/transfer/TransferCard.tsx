/**
 * Settings › Mein Konto › "Import und Export" (drawing I-Import, I-Export): one card with its tabs; the import
 * (MARK-15) is the first, the export (MARK-16) the second, both through `TRANSFER_TABS`.
 */
import { ArrowLeftRight } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { Card, Segment } from '../vendor/nexui'
import { TRANSFER_TABS } from './tabs'


export function TransferCard() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  // `?tab=export` opens the export (the link of the mail "Export fertig", MARK-16 AC-8).
  const asked = params.get('tab')
  const [open, setOpen] = useState(TRANSFER_TABS.some((tab) => tab.key === asked) ? (asked as string) : (TRANSFER_TABS[0]?.key ?? ''))
  const shown = TRANSFER_TABS.find((tab) => tab.key === open) ?? TRANSFER_TABS[0]
  return (
    <Card id="transfer" title={t('transfer.title')} icon={ArrowLeftRight} testId="transfer-card">
      <div className="flex flex-col gap-5">
        <p className="m-0 text-sm leading-[1.55] text-mist-500">{t('transfer.lead')}</p>
        {TRANSFER_TABS.length > 1 && (
          <Segment
            label={t('transfer.title')}
            hideLabel
            value={shown?.key ?? ''}
            onChange={setOpen}
            options={TRANSFER_TABS.map((tab) => ({ value: tab.key, label: t(`transfer.tab.${tab.key}`) }))}
            testId="transfer-tabs"
          />
        )}
        {shown?.render()}
      </div>
    </Card>
  )
}
