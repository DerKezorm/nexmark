/**
 * Settings › Mein Konto › Import und Export, the card "Feeds (RSS und Atom)" (MARK-30 AC-5, AC-6): "Feed abonnieren …"
 * and each feed with its list, beat and state as the watchers say theirs ("Läuft" with the last check and the new ones,
 * "Pausiert", or the error with its reason), and per feed "…" with "Jetzt prüfen", "Bearbeiten", "Pausieren"/
 * "Fortsetzen", "Abbestellen" (the entries stay).
 */
import { MoreHorizontal, Plus, Rss, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Menu } from '../components/Menu'
import { problemText } from '../lib/errors'
import { listName } from '../lists/looks'
import { Badge, Button, Buttons, Card, ConfirmDialog, Notice, Row, Rows, formatMoment } from '../vendor/nexui'
import { FEEDS_CHANGED, feedsApi, type Feed } from './api'
import { FeedDialog } from './FeedDialog'
import { everyText } from './looks'


function StateBadge({ feed }: { feed: Feed }) {
  const { t } = useTranslation()
  if (feed.paused) return <Badge tone="off" testId="feed-state">{t('feeds.state.paused')}</Badge>
  if (feed.state === 'error') return <Badge tone="danger" testId="feed-state">{t(`feeds.error.${feed.error || 'no_answer'}`)}</Badge>
  if (feed.state === 'new') return <Badge tone="off" testId="feed-state">{t('feeds.state.new')}</Badge>
  return <Badge tone="on" testId="feed-state">{t('feeds.state.ok')}</Badge>
}

function FeedRow({ feed, onChanged, onEdit, onDrop }: { feed: Feed; onChanged: (feed: Feed) => void; onEdit: () => void; onDrop: () => void }) {
  const { t, i18n } = useTranslation()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [problem, setProblem] = useState('')
  const act = async (work: () => Promise<Feed>) => {
    setAnchor(null)
    setProblem('')
    try {
      onChanged(await work())
    } catch (error) {
      setProblem(problemText(error))
    }
  }
  const parts = [feed.list ? listName(feed.list, t) : t('feeds.noList'), everyText(feed.every, t)]
  if (feed.checked_at) parts.push(t('feeds.checked', { when: formatMoment(feed.checked_at, i18n.language) }))
  if (feed.checked_at && !feed.paused && feed.state === 'ok') parts.push(t('feeds.newLast', { count: feed.new_last }))
  return (
    <Row
      icon={Rss}
      name={feed.name || feed.url}
      badge={<StateBadge feed={feed} />}
      sub={parts.join(' · ')}
      note={problem || undefined}
      testId="feed-row"
      action={
        <>
          <button type="button" className="nn-btn nn-btn-ghost w-9 px-0" aria-label={t('feeds.more', { name: feed.name })} aria-haspopup="menu" aria-expanded={anchor !== null} onClick={(event) => setAnchor(anchor ? null : event.currentTarget)} data-testid="feed-more">
            <MoreHorizontal className="h-4 w-4" aria-hidden />
          </button>
          {anchor && (
            <Menu anchor={anchor} onClose={() => setAnchor(null)} label={t('feeds.more', { name: feed.name })} testId="feed-menu">
              <button type="button" role="menuitem" className="nn-menu-item" onClick={() => void act(() => feedsApi.pull(feed.id))} data-testid="feed-menu-pull">
                {t('feeds.menu.pull')}
              </button>
              <button type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); onEdit() }} data-testid="feed-menu-edit">
                {t('feeds.menu.edit')}
              </button>
              <button type="button" role="menuitem" className="nn-menu-item" onClick={() => void act(() => feedsApi.change(feed.id, { paused: !feed.paused }))} data-testid="feed-menu-pause">
                {feed.paused ? t('feeds.menu.resume') : t('feeds.menu.pause')}
              </button>
              <button type="button" role="menuitem" className="nn-menu-item text-bad-500" onClick={() => { setAnchor(null); onDrop() }} data-testid="feed-menu-drop">
                {t('feeds.menu.drop')}
              </button>
            </Menu>
          )}
        </>
      }
    />
  )
}

export function FeedsCard() {
  const { t } = useTranslation()
  const [items, setItems] = useState<Feed[] | null>(null)
  const [problem, setProblem] = useState('')
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Feed | null>(null)
  const [dropping, setDropping] = useState<Feed | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    feedsApi.list().then((found) => setItems(found.items), (error: unknown) => setProblem(problemText(error)))
  }, [])
  useEffect(() => {
    load()
    window.addEventListener(FEEDS_CHANGED, load)
    return () => window.removeEventListener(FEEDS_CHANGED, load)
  }, [load])

  const keep = (feed: Feed) => setItems((now) => (now ?? []).some((each) => each.id === feed.id) ? (now ?? []).map((each) => (each.id === feed.id ? feed : each)) : [...(now ?? []), feed])

  const drop = async () => {
    if (!dropping || busy) return
    setBusy(true)
    try {
      await feedsApi.drop(dropping.id)
      setItems((now) => (now ?? []).filter((each) => each.id !== dropping.id))
      setDropping(null)
    } catch (error) {
      setProblem(problemText(error))
      setDropping(null)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card icon={Rss} title={t('feeds.title')} subtitle={t('feeds.subtitle')} id="feeds" testId="feeds-card">
      <div className="flex flex-col gap-3">
        {items && items.length > 0 && (
          <Rows label={t('feeds.title')} testId="feed-rows">
            {items.map((feed) => (
              <FeedRow key={feed.id} feed={feed} onChanged={keep} onEdit={() => setEditing(feed)} onDrop={() => setDropping(feed)} />
            ))}
          </Rows>
        )}
        {items && items.length === 0 && <p className="m-0 text-sm text-mist-400" data-testid="feeds-empty">{t('feeds.empty')}</p>}
        <Buttons>
          <Button kind="secondary" icon={Plus} onClick={() => setAdding(true)} testId="feeds-add">{t('feeds.add.open')}</Button>
        </Buttons>
        {problem && <Notice tone="danger">{problem}</Notice>}
      </div>
      {adding && <FeedDialog onClose={() => setAdding(false)} onDone={keep} />}
      {editing && <FeedDialog feed={editing} onClose={() => setEditing(null)} onDone={keep} />}
      {dropping && (
        <ConfirmDialog
          title={t('feeds.drop.title', { name: dropping.name })}
          text={t('feeds.drop.text')}
          confirm={{ label: t('feeds.drop.confirm'), kind: 'danger', icon: Trash2 }}
          cancel={t('common.cancel')}
          closeLabel={t('common.close')}
          busy={busy}
          onConfirm={() => void drop()}
          onCancel={() => setDropping(null)}
          testId="feed-drop"
        />
      )}
    </Card>
  )
}
