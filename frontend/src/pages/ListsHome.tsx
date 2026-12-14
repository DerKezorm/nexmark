/**
 * The start of an account without lists (drawing "S-Leer", MARK-1 AC-3): the mark, "Sammle Links, die du im Auge
 * behältst", the sentence what nexmark does, the main button "Ersten Link speichern" with "Erste Liste anlegen" beside
 * it (MARK-1 AC-8: saving a link is nexmark's main action), and two cards: "Browser-Erweiterung" with "Erweiterung
 * holen" (to Settings › Erweiterung und Lesezeichen, MARK-13) and "Lesezeichen übernehmen" with "Importieren" (to
 * Settings › Import und Export, MARK-15).
 *
 * "Ersten Link speichern" opens MARK-3's dialog "Link speichern" (`ACTIONS.newLink`), "Erste Liste anlegen" the dialog
 * "Neue Liste" of MARK-2 (`ACTIONS.newList` in `extensions.ts`); until a feature sets its action, a button is locked. MARK-2 puts its own page at the index (`FEATURE_ROUTES`) and shows this one while the
 * account has nothing but its empty "Eingang".
 */
import { Download, ExternalLink, type LucideIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { LogoMark } from '../components/Logo'
import { ACTIONS } from '../extensions'
import { useTitle } from '../lib/title'

function WayCard({ icon: Icon, title, text, to, action, testId }: { icon: LucideIcon; title: string; text: string; to: string; action: string; testId: string }) {
  return (
    <div className="nn-card flex flex-col gap-2 p-4 text-left" data-testid={testId}>
      <span className="flex h-9 w-9 items-center justify-center rounded-[9px] bg-accent-wash text-accent-400" aria-hidden>
        <Icon className="h-[18px] w-[18px]" strokeWidth={1.8} />
      </span>
      <h2 className="m-0 text-sm font-semibold text-mist-100">{title}</h2>
      <p className="m-0 flex-1 text-[13px] leading-[1.5] text-mist-500">{text}</p>
      <Link to={to} className="nn-btn nn-btn-quiet self-start text-sm" data-testid={`${testId}-go`}>
        {action}
      </Link>
    </div>
  )
}

export function ListsHome() {
  const { t } = useTranslation()
  useTitle(t('lists.title'))
  const newList = ACTIONS.newList
  const newLink = ACTIONS.newLink
  return (
    <div className="flex min-h-full items-center justify-center p-6 md:p-12" data-testid="lists-home">
      <div className="flex w-full max-w-[560px] flex-col items-center gap-3.5 text-center" data-testid="lists-empty">
        <LogoMark size={96} />
        <h1 className="m-0 mt-2 text-xl font-semibold text-mist-100">{t('lists.emptyTitle')}</h1>
        <p className="m-0 max-w-[480px] text-sm leading-[1.55] text-mist-500">{t('lists.emptyText')}</p>
        <div className="mt-1.5 flex flex-wrap justify-center gap-2">
          <button type="button" className="nn-btn nn-btn-accent" disabled={!newLink} onClick={() => newLink?.(null)} data-testid="lists-first-link">
            {t('lists.firstLink')}
          </button>
          <button type="button" className="nn-btn nn-btn-quiet" disabled={!newList} onClick={() => newList?.()} data-testid="lists-first">
            {t('lists.first')}
          </button>
        </div>
        <div className="mt-6 grid w-full gap-3 sm:grid-cols-2">
          <WayCard icon={ExternalLink} title={t('lists.extensionTitle')} text={t('lists.extensionText')} to="/settings/extension" action={t('lists.extensionGo')} testId="lists-extension" />
          <WayCard icon={Download} title={t('lists.importTitle')} text={t('lists.importText')} to="/settings/import-export" action={t('lists.importGo')} testId="lists-import" />
        </div>
      </div>
    </div>
  )
}
