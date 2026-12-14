/**
 * What each area of the settings shows, in the order of the plan "Einstellungen": only cards. The cards stay in their
 * files (`AccountTab`, `AppearanceArea`, `GeneralCards`, `SignInArea`, `MailArea`, `StorageArea`,
 * `AccountsTab`, `LogCard`, `AboutArea`); an area only picks them. After the frame's cards come the features' cards
 * of the area (`SETTINGS_CARDS` in `extensions.ts`). An area with no card at all yet (nexmark's own areas, Benachrichtigungen
 * and Verbindungen until their features come) says honestly that its content comes with a later version: the card
 * "Kommt bald" (`settings-coming`), never an empty page and never a control that does nothing.
 */
import { Hourglass } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { SETTINGS_CARDS } from '../../extensions'
import { Card } from '../../vendor/nexui'
import { AboutArea } from './AboutArea'
import { AccountsTab } from './AccountsTab'
import { AccountTab } from './AccountTab'
import { AppearanceArea } from './AppearanceArea'
import type { AreaSlug } from './areas'
import { LanguagesCard } from './GeneralCards'
import { LogCard } from './LogCard'
import { MailArea } from './MailArea'
import { SignInArea } from './SignInArea'
import { StorageArea } from './StorageArea'

/** The frame's own cards of an area; null where the frame has none (its features bring them). */
function FrameCards({ area }: { area: AreaSlug }): ReactNode {
  switch (area) {
    case 'profile':
    case 'security':
      return <AccountTab part={area} />
    case 'appearance':
      return <AppearanceArea />
    case 'general':
      return <LanguagesCard />
    case 'sign-in':
      return <SignInArea />
    case 'mail':
      return <MailArea />
    case 'storage':
      return <StorageArea />
    case 'accounts':
      return <AccountsTab />
    case 'log':
      return <LogCard />
    case 'about':
      return <AboutArea />
    case 'extension':
    case 'import-export':
    case 'notifications':
    case 'connections':
    case 'server-connections':
    case 'check-keep':
      return null
  }
}

/** The honest word of an area whose features are not there yet: what will be here, and that it comes later. */
function ComingCard({ area }: { area: AreaSlug }) {
  const { t } = useTranslation()
  return (
    <Card id="coming" title={t('settings.coming.title')} icon={Hourglass}>
      <p className="m-0 text-sm leading-[1.55] text-mist-500" data-testid="settings-coming">
        {t(`settings.coming.${area}`)}
      </p>
    </Card>
  )
}

export function AreaContent({ area }: { area: AreaSlug }) {
  const frame = FrameCards({ area })
  const cards = SETTINGS_CARDS[area] ?? []
  if (frame === null && cards.length === 0) return <ComingCard area={area} />
  return (
    <>
      {frame}
      {cards.length > 0 && (
        <div className="flex flex-col gap-6" data-testid={`settings-cards-${area}`}>
          {cards.map((card) => (
            <div key={card.key}>{card.render()}</div>
          ))}
        </div>
      )}
    </>
  )
}
