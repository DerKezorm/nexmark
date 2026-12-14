/**
 * "Feed abonnieren …" and "Feed bearbeiten" (MARK-30 AC-1, AC-6): the address of a feed or of a page naming one, checked
 * first ("Prüfen" shows the feed's title and how many articles it holds), then name, list and beat. Only lists the
 * account may add to (own ones, shared with "Bearbeiten"). Editing changes name, list and beat; the address stays.
 */
import { Rss, Save, Search, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Dialog } from '../components/Dialog'
import { problemText } from '../lib/errors'
import { listPathName } from '../lists/looks'
import { Button, Buttons, Field, Notice, SelectField } from '../vendor/nexui'
import { EVERY_HOURS, feedsApi, type Checked, type Every, type Feed } from './api'
import { everyText, useTargets } from './looks'

export function FeedDialog({ feed, listId, onClose, onDone }: { feed?: Feed; listId?: number; onClose: () => void; onDone: (feed: Feed) => void }) {
  const { t } = useTranslation()
  const targets = useTargets()
  const [address, setAddress] = useState('')
  const [checked, setChecked] = useState<Checked | null>(null)
  const [name, setName] = useState(feed?.name ?? '')
  const [chosen, setChosen] = useState<number | null>(feed?.list?.id ?? listId ?? null)
  const [every, setEvery] = useState<Every>(feed?.every ?? 6)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const target = chosen ?? targets[0]?.id ?? null
  const editing = feed !== undefined

  const check = async () => {
    if (busy || !address.trim()) return
    setBusy(true)
    setProblem('')
    setChecked(null)
    try {
      const found = await feedsApi.check(address.trim())
      setChecked(found)
      if (!name.trim()) setName(found.title)
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      setBusy(false)
    }
  }

  const save = async () => {
    if (busy || target === null) return
    setBusy(true)
    setProblem('')
    try {
      const done = editing
        ? await feedsApi.change(feed.id, { name: name.trim(), list_id: target, every })
        : await feedsApi.subscribe({ url: checked!.url, list_id: target, every, name: name.trim() })
      onDone(done)
      onClose()
    } catch (error) {
      setProblem(problemText(error))
      setBusy(false)
    }
  }

  const ready = editing || checked !== null
  return (
    <Dialog title={editing ? t('feeds.edit.title') : t('feeds.add.title')} onClose={onClose} lead={<Rss className="h-4 w-4 text-accent-500" aria-hidden />}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (ready) void save()
          else void check()
        }}
        data-testid="feed-dialog"
      >
        {editing ? (
          <p className="m-0 break-all text-sm text-mist-400" data-testid="feed-dialog-url">{feed.url}</p>
        ) : (
          <Field
            label={t('feeds.add.address')}
            hints={[t('feeds.add.addressHint')]}
            value={address}
            placeholder="https://"
            inputMode="url"
            onChange={(event) => {
              setAddress(event.target.value)
              setChecked(null)
            }}
            data-testid="feed-address"
          />
        )}
        {checked && (
          <Notice tone="ok" testId="feed-checked">
            {t('feeds.add.found', { title: checked.title || checked.url, count: checked.count })}
          </Notice>
        )}
        {ready && (
          <>
            <Field label={t('feeds.add.name')} value={name} maxLength={200} onChange={(event) => setName(event.target.value)} data-testid="feed-name" />
            <SelectField
              label={t('feeds.add.list')}
              value={target === null ? '' : String(target)}
              options={targets.map((list) => ({ value: String(list.id), label: listPathName(list, t) }))}
              onChange={(event) => setChosen(Number(event.target.value))}
              data-testid="feed-list"
            />
            <SelectField
              label={t('feeds.add.every')}
              value={String(every)}
              options={EVERY_HOURS.map((hours) => ({ value: String(hours), label: everyText(hours, t) }))}
              onChange={(event) => setEvery(Number(event.target.value) as Every)}
              data-testid="feed-every"
            />
            {!editing && <p className="m-0 text-xs text-mist-500">{t('feeds.add.firstHint')}</p>}
          </>
        )}
        {problem && <Notice tone="danger" testId="feed-problem">{problem}</Notice>}
        <Buttons>
          <Button kind="secondary" icon={X} onClick={onClose} testId="feed-cancel">{t('common.cancel')}</Button>
          {ready ? (
            <Button kind="primary" icon={editing ? Save : Rss} type="submit" busy={busy} disabled={target === null} testId="feed-save">
              {editing ? t('feeds.edit.save') : t('feeds.add.save')}
            </Button>
          ) : (
            <Button kind="primary" icon={Search} type="submit" busy={busy} disabled={!address.trim()} testId="feed-check">
              {t('feeds.add.check')}
            </Button>
          )}
        </Buttons>
      </form>
    </Dialog>
  )
}
