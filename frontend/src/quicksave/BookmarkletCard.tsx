/**
 * Mein Konto › "Erweiterung und Lesezeichen", section "Lesezeichen-Skript" (MARK-14 AC-1): the bookmark to drag into
 * the bookmarks bar, "Code kopieren", and how to set it up in Safari on iPhone and Mac. The link's address is a
 * `javascript:` one, which React does not write itself: it is set on the element.
 */
import { BookmarkPlus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Button, Card } from '../vendor/nexui'
import { bookmarkletCode } from './bookmarklet'

export function BookmarkletCard() {
  const { t } = useTranslation()
  const link = useRef<HTMLAnchorElement>(null)
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  const code = bookmarkletCode()

  useEffect(() => {
    link.current?.setAttribute('href', code)
  }, [code])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied('yes')
    } catch {
      setCopied('no')
    }
  }

  return (
    <Card id="extension-bookmarklet" title={t('quicksave.bookmarklet.title')} icon={BookmarkPlus}>
      <div className="flex flex-col gap-3 text-sm" data-testid="bookmarklet-card">
        <p className="m-0 text-[var(--nexui-text-muted)]">{t('quicksave.bookmarklet.intro')}</p>
        <div className="flex flex-wrap items-center gap-2">
          <a
            ref={link}
            className="nn-btn nn-btn-accent cursor-grab"
            draggable
            onClick={(event) => event.preventDefault()}
            title={t('quicksave.bookmarklet.dragHint')}
            data-testid="bookmarklet-link"
          >
            {t('quicksave.bookmarklet.name')}
          </a>
          <Button kind="secondary" icon="Copy" onClick={() => void copy()} testId="bookmarklet-copy">
            {t('quicksave.bookmarklet.copy')}
          </Button>
        </div>
        {copied && (
          <p className="m-0 text-[13px] text-[var(--nexui-text-muted)]" role="status" data-testid="bookmarklet-copied">
            {copied === 'yes' ? t('quicksave.bookmarklet.copied') : t('quicksave.bookmarklet.copyFailed')}
          </p>
        )}
        <p className="m-0" data-testid="bookmarklet-drag">
          {t('quicksave.bookmarklet.drag')}
        </p>
        <div className="flex flex-col gap-1" data-testid="bookmarklet-iphone">
          <span className="font-medium">{t('quicksave.bookmarklet.iphoneTitle')}</span>
          <ol className="m-0 flex list-decimal flex-col gap-0.5 pl-5 text-[var(--nexui-text-muted)]">
            {(['1', '2', '3', '4'] as const).map((step) => (
              <li key={step}>{t(`quicksave.bookmarklet.iphone${step}`)}</li>
            ))}
          </ol>
        </div>
        <div className="flex flex-col gap-1" data-testid="bookmarklet-mac">
          <span className="font-medium">{t('quicksave.bookmarklet.macTitle')}</span>
          <p className="m-0 text-[var(--nexui-text-muted)]">{t('quicksave.bookmarklet.mac')}</p>
        </div>
      </div>
    </Card>
  )
}
