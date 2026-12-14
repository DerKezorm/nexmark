"""What one notice says (MARK-8): a single one (AC-4, AC-13), a bundle (AC-9, AC-13), the daily and the weekly one
(AC-11), the test notice (AC-1); built when it goes out, in the person's language and time zone (EC-5, EC-12), from
the entries the person still has (EC-6).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Account
from ..models_entries import Entry
from ..models_lists import BookmarkList, ListShare
from ..models_notify import NotifyEntry, NotifyItem, NotifySend
from ..models_talk import EntryComment
from ..models_watch import BACK, DEAD, WatchEvent
from ..vendor import nexpost
from . import changes, entries, lists, mailer, notify, settings_service, texts
from .notify_words import (
    Notice,
    _plural,
    button,
    diff_html,
    diff_text,
    esc,
    links_html,
    links_text,
    moment,
    price_lines,
    sentence,
    words,
)

#: At most this many titles in a bundle on ntfy and nexsift; the rest as "und N weitere".
BUNDLE_LINES = 20
DIGEST_WINDOW = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


def _title(entry: Entry) -> str:
    return nexpost.letters.one_line(entries.shown_title(entry), 300)


def _list_name(row: BookmarkList | None, said: dict[str, Any]) -> str:
    if row is None:
        return ""
    return str(said["inbox"]) if row.inbox else nexpost.letters.one_line(row.name, 200)


class _Context:
    def __init__(self, db: Session, account: Account) -> None:
        self.db = db
        self.account = account
        self.language = texts.language_of(mailer.mail_language(db, account.id))
        self.said = words(self.language)
        self.zone = changes.zone_of(account)
        self.public = settings_service.public_url(db).rstrip("/")

    def link(self, path: str) -> str:
        return f"{self.public}{path}" if self.public else ""

    def stop(self, scope: str) -> tuple[str, str]:
        if not self.public:
            return "", ""
        token = notify.stop_token(self.account.id, scope)
        return f"{self.public}/notify/stop?t={token}", f"{self.public}/api/notify/stop?t={token}"


def _event(db: Session, item: NotifyItem) -> tuple[WatchEvent | None, Entry | None, BookmarkList | None]:
    event = db.get(WatchEvent, item.event_id)
    entry = db.get(Entry, item.entry_id)
    row = db.get(BookmarkList, entry.list_id) if entry is not None else None
    return event, entry, row


def _comment(db: Session, item: NotifyItem) -> tuple[EntryComment | None, Entry | None, BookmarkList | None]:
    comment = db.get(EntryComment, item.comment_id) if item.comment_id else None
    entry = db.get(Entry, item.entry_id)
    row = db.get(BookmarkList, entry.list_id) if entry is not None else None
    return comment, entry, row


def _author(ctx: _Context, comment: EntryComment) -> str:
    person = ctx.db.get(Account, comment.author_id) if comment.author_id else None
    if person is None or person.deleted_at is not None:
        return str(ctx.said["mention"]["former"])
    return nexpost.letters.one_line(person.display_name or person.name, 100)


def _mention(ctx: _Context, item: NotifyItem) -> Notice:
    """Somebody mentioned the person in a comment (MARK-11 AC-9)."""
    said = ctx.said["mention"]
    comment, entry, row = _comment(ctx.db, item)
    assert comment is not None and entry is not None
    title = _title(entry)
    name = _author(ctx, comment)
    list_name = _list_name(row, ctx.said)
    text = nexpost.letters.one_line(comment.text, 600)
    subject = texts.fill(said["subject"], name=name, title=title)
    where = texts.fill(said["where"], list=list_name, time=moment(ctx.language, comment.created_at, ctx.zone))
    view = ctx.link(f"/entries/{entry.id}?comment={comment.id}")
    reason = texts.fill(said["reason"], list=list_name)
    all_page, all_click = ctx.stop("all")
    footer = [(ctx.said["footer"]["listSettings"], ctx.link(f"/lists/{entry.list_id}/edit/notify")),
              (ctx.said["footer"]["stopAll"], all_page)]
    body = (f'<p style="margin:0 0 6px;font-size:13px;color:#6b7280">{esc(where)}</p>'
            f'<p style="margin:0 0 4px;font-size:16px;font-weight:600;word-break:break-word">{esc(subject)}</p>'
            f'<p style="margin:0;white-space:pre-wrap;word-break:break-word">{esc(text)}</p>'
            + (button(said["view"], view) if view else "")
            + button(said["open"], entry.url, quiet=True)
            + f'<p style="margin:16px 0 0;font-size:13px;color:#6b7280">{esc(reason)}</p>'
            + links_html(footer)
            + f'<p style="margin:8px 0 0;font-size:12px;color:#6b7280">{esc(ctx.said["footer"]["line"])}</p>')
    lines = [where, "", subject, text, ""]
    if view:
        lines.append(f"{said['view']}: {view}")
    lines += [f"{said['open']}: {entry.url}", "", reason, "", *links_text(footer), ctx.said["footer"]["line"]]
    return Notice(title=subject, message=f"{text} · {list_name}", url=view or entry.url, priority=3, subject=subject,
                  text="\n".join(lines) + "\n", body=body, paragraphs=[], unsubscribe=all_click,
                  unsubscribe_page=all_page)


def _single(ctx: _Context, item: NotifyItem) -> Notice:
    if item.comment_id is not None:
        return _mention(ctx, item)
    db, said = ctx.db, ctx.said
    event, entry, row = _event(db, item)
    assert event is not None and entry is not None
    title = _title(entry)
    told = nexpost.letters.one_line(sentence(event.kind, event.sentence, ctx.language, event.created_at), 300)
    name = _list_name(row, said)
    when = moment(ctx.language, event.created_at, ctx.zone)
    view = ctx.link(f"/entries/{entry.id}/history?event={event.id}")
    lines = price_lines(event.sentence, ctx.language) or changes.short_diff(db, event)
    own = db.get(NotifyEntry, (ctx.account.id, entry.id))
    if own is not None and own.beat:
        reason = texts.fill(said["one"]["reasonEntry"], title=title)
    else:
        reason = texts.fill(said["one"]["reasonList"], list=name, what=said["one"]["what"].get(event.topic, ""))
    stop_page, stop_click = ctx.stop(f"entry:{entry.id}")
    all_page, _all_click = ctx.stop("all")
    footer = [(said["footer"]["stopEntry"], stop_page),
              (said["footer"]["listSettings"], ctx.link(f"/lists/{entry.list_id}/edit/notify")),
              (said["footer"]["stopAll"], all_page)]
    where = texts.fill(said["one"]["where"], list=name, time=when)
    body = (f'<p style="margin:0 0 6px;font-size:13px;color:#6b7280">{esc(where)}</p>'
            f'<p style="margin:0 0 4px;font-size:16px;font-weight:600;word-break:break-word">{esc(title)}</p>'
            f'<p style="margin:0">{esc(told)}</p>'
            + diff_html(lines)
            + (button(said["one"]["view"], view) if view else "")
            + button(said["one"]["open"], entry.url, quiet=True)
            + f'<p style="margin:16px 0 0;font-size:13px;color:#6b7280">{esc(reason)}</p>'
            + links_html(footer)
            + f'<p style="margin:8px 0 0;font-size:12px;color:#6b7280">{esc(said["footer"]["line"])}</p>')
    text_lines = [where, "", title, told, *diff_text(lines), ""]
    if view:
        text_lines.append(f"{said['one']['view']}: {view}")
    text_lines += [f"{said['one']['open']}: {entry.url}", "", reason, "", *links_text(footer), said["footer"]["line"]]
    return Notice(
        title=title, message=f"{told} · {name}", url=view or entry.url, priority=4 if event.kind == DEAD else 3,
        subject=texts.fill(said["one"]["subject"], title=title, sentence=told),
        text="\n".join(text_lines) + "\n", body=body, paragraphs=[], unsubscribe=stop_click,
        unsubscribe_page=stop_page)


def _row_title(ctx: _Context, event: WatchEvent, entry: Entry) -> str:
    title = _title(entry)
    return texts.fill(ctx.said["bundle"]["dead"], title=title) if event.kind == DEAD else title


def _bundle(ctx: _Context, items: list[NotifyItem], deferred: bool) -> Notice:
    db, said = ctx.db, ctx.said
    rows = []
    overnight = False
    settings = notify.prefs(ctx.account)
    for item in items:
        if item.event_id is None:
            continue
        event, entry, row = _event(db, item)
        if event is None or entry is None:
            continue
        rows.append((event, entry, row))
        if deferred and notify.in_quiet(event.created_at.astimezone(ctx.zone), settings):
            overnight = True
    count = len(rows)
    title = _plural(said["bundle"], "overnight" if overnight else "title", count)
    shown = [_row_title(ctx, event, entry) for event, entry, _row in rows]
    message = shown[:BUNDLE_LINES]
    if count > BUNDLE_LINES:
        message.append(texts.fill(said["bundle"]["more"], count=count - BUNDLE_LINES))
    url = ctx.link("/changes")
    all_page, all_click = ctx.stop("all")
    footer = [(said["footer"]["settings"], ctx.link("/settings/notifications")), (said["footer"]["stopAll"], all_page)]
    parts = []
    for event, entry, row in rows:
        link = ctx.link(f"/entries/{entry.id}/history?event={event.id}") or entry.url
        told = sentence(event.kind, event.sentence, ctx.language, event.created_at)
        parts.append(f'<li style="margin:0 0 8px;word-break:break-word"><a href="{esc(link)}" '
                     f'style="color:#1f3fb3;font-weight:600">{esc(_row_title(ctx, event, entry))}</a><br>'
                     f'<span style="font-size:13px;color:#4b5563">{esc(told)} · {esc(_list_name(row, said))}'
                     f"</span></li>")
    items_html = "".join(parts)
    body = (f'<p style="margin:0 0 10px">{esc(said["bundle"]["lead"])}</p>'
            f'<ul style="margin:0;padding-left:18px">{items_html}</ul>'
            + (button(said["digest"]["all"], url) if url else "")
            + f'<p style="margin:16px 0 0;font-size:13px;color:#6b7280">{esc(said["bundle"]["reason"])}</p>'
            + links_html(footer)
            + f'<p style="margin:8px 0 0;font-size:12px;color:#6b7280">{esc(said["footer"]["line"])}</p>')
    text_lines = [said["bundle"]["lead"], ""]
    for event, entry, row in rows:
        text_lines.append(f"- {_row_title(ctx, event, entry)}: "
                          f"{sentence(event.kind, event.sentence, ctx.language, event.created_at)} · "
                          f"{_list_name(row, said)}")
    if url:
        text_lines += ["", f"{said['digest']['all']}: {url}"]
    text_lines += ["", said["bundle"]["reason"], "", *links_text(footer), said["footer"]["line"]]
    return Notice(title=title, message="\n".join(message), url=url, priority=3, subject=title,
                  text="\n".join(text_lines) + "\n", body=body, unsubscribe=all_click, unsubscribe_page=all_page)


def _new_from_others(ctx: _Context, form: str, since: Any, until: Any) -> list[tuple[int, str, int]]:
    """New entries of other people in shared lists whose "Jede Änderung" goes with this notice (AC-11)."""
    db = ctx.db
    shared = []
    for list_id in lists.visible_ids(db, ctx.account.id):
        row = db.get(BookmarkList, list_id)
        if row is None:
            continue
        has_others = row.owner_id != ctx.account.id or db.scalar(
            select(func.count()).select_from(ListShare).where(ListShare.list_id == list_id))
        if has_others and notify.list_setting(db, ctx.account.id, list_id)[0]["any"] == form:
            shared.append(list_id)
    if not shared:
        return []
    if notify.NEW_ENTRIES:
        found: list[tuple[int, str, int]] = []
        for hook in notify.NEW_ENTRIES:
            found.extend(hook(db, ctx.account.id, shared, since, until))
        return found
    rows = db.execute(select(Entry.list_id, Entry.added_by, func.count()).where(
        Entry.list_id.in_(shared), Entry.deleted_at.is_(None), Entry.added_by.is_not(None),
        Entry.added_by != ctx.account.id, Entry.created_at > since, Entry.created_at <= until)
        .group_by(Entry.list_id, Entry.added_by)).all()
    out = []
    for list_id, added_by, count in rows:
        person = db.get(Account, added_by)
        if person is not None and person.deleted_at is None:
            out.append((int(list_id), nexpost.letters.one_line(person.display_name or person.name, 100), int(count)))
    return out


def _digest(ctx: _Context, form: str, items: list[NotifyItem], send: NotifySend) -> Notice:
    db, said = ctx.db, ctx.said
    digest = said["digest"]
    until = send.since or send.created_at
    since = until - DIGEST_WINDOW[form]
    groups: dict[int, list[tuple[WatchEvent, Entry]]] = {}
    names: dict[int, str] = {}
    dead = changed = 0
    mentions: dict[int, list[tuple[EntryComment, Entry]]] = {}
    for item in sorted(items, key=lambda item: item.id):
        if item.comment_id is not None:
            comment, entry, row = _comment(db, item)
            if comment is not None and entry is not None and row is not None:
                mentions.setdefault(row.id, []).append((comment, entry))
                names[row.id] = _list_name(row, said)
            continue
        event, entry, row = _event(db, item)
        if event is None or entry is None or row is None:
            continue
        groups.setdefault(row.id, []).append((event, entry))
        names[row.id] = _list_name(row, said)
        if event.kind in (DEAD, BACK):
            dead += event.kind == DEAD
        else:
            changed += 1
    others = _new_from_others(ctx, form, since, until)
    for list_id, _name, _count in others:
        if list_id not in names:
            names[list_id] = _list_name(db.get(BookmarkList, list_id), said)
    new_total = sum(count for _list, _name, count in others)
    counts = [_plural(digest, "changes", changed), _plural(digest, "dead", dead)]
    subject = texts.fill(digest["weeklySubject" if form == "weekly" else "dailySubject"],
                                changes=counts[0], dead=counts[1])
    mention_total = sum(len(rows) for rows in mentions.values())
    top = " · ".join(counts + ([_plural(digest, "newEntries", new_total)] if new_total else [])
                     + ([_plural(digest, "mentions", mention_total)] if mention_total else []))
    url = ctx.link("/changes")
    stop_page, stop_click = ctx.stop(form)
    footer = [(said["footer"]["stopWeekly" if form == "weekly" else "stopDaily"], stop_page),
              (said["footer"]["settings"], ctx.link("/settings/notifications"))]
    no_repeat = digest["weeklyNoRepeat" if form == "weekly" else "dailyNoRepeat"]
    html_parts = [f'<p style="margin:0 0 14px;font-size:15px;font-weight:600">{esc(top)}</p>']
    text_lines = [top, ""]
    message = [top]
    order = sorted(names, key=lambda list_id: names[list_id].lower())
    for list_id in order:
        rows = groups.get(list_id, [])
        heading = texts.fill(digest["list"], list=names[list_id], count=len(rows) + len(mentions.get(list_id, [])))
        html_parts.append(f'<p style="margin:14px 0 6px;font-weight:600;word-break:break-word">{esc(heading)}</p>')
        text_lines.append(heading)
        message.append(heading)
        lis = []
        for event, entry in rows:
            day = digest["days"][event.created_at.astimezone(ctx.zone).weekday()]
            told = sentence(event.kind, event.sentence, ctx.language, event.created_at)
            line = texts.fill(digest["row"], title=_title(entry), sentence=told, day=day)
            link = ctx.link(f"/entries/{entry.id}/history?event={event.id}") or entry.url
            lis.append(f'<li style="margin:0 0 6px;word-break:break-word"><a href="{esc(link)}" '
                       f'style="color:#1f3fb3">{esc(_title(entry))}</a> · {esc(told)} · {esc(day)}</li>')
            text_lines.append(f"- {line}")
        for comment, entry in mentions.get(list_id, []):
            said_line = texts.fill(digest["mentionRow"], name=_author(ctx, comment), title=_title(entry),
                                   comment=nexpost.letters.one_line(comment.text, 200))
            link = ctx.link(f"/entries/{entry.id}?comment={comment.id}") or entry.url
            lis.append(f'<li style="margin:0 0 6px;word-break:break-word"><a href="{esc(link)}" '
                       f'style="color:#1f3fb3">{esc(said_line)}</a></li>')
            text_lines.append(f"- {said_line}")
        for other_list, name, count in others:
            if other_list == list_id:
                said_line = _plural(digest, "fromOthers", count, name=name)
                lis.append(f'<li style="margin:0 0 6px;color:#4b5563">{esc(said_line)}</li>')
                text_lines.append(f"- {said_line}")
        html_parts.append(f'<ul style="margin:0;padding-left:18px">{"".join(lis)}</ul>')
        text_lines.append("")
    if url:
        html_parts.append(button(digest["all"], url))
        text_lines.append(f"{digest['all']}: {url}")
    html_parts.append(f'<p style="margin:16px 0 0;font-size:13px;color:#6b7280">{esc(no_repeat)}</p>')
    html_parts.append(links_html(footer))
    html_parts.append(f'<p style="margin:8px 0 0;font-size:12px;color:#6b7280">{esc(said["footer"]["line"])}</p>')
    text_lines += ["", no_repeat, "", *links_text(footer), said["footer"]["line"]]
    return Notice(title=subject, message="\n".join(message), url=url, priority=2, subject=subject,
                  text="\n".join(text_lines) + "\n", body="".join(html_parts), unsubscribe=stop_click,
                  unsubscribe_page=stop_page)


def build(db: Session, account: Account, send: NotifySend, items: list[NotifyItem],
          settings: dict[str, Any] | None = None) -> Notice:
    ctx = _Context(db, account)
    if send.form == "one":
        return _single(ctx, items[0])
    if send.form == "bundle":
        return _bundle(ctx, items, send.deferred)
    return _digest(ctx, send.form, items, send)


def probe_notice(db: Session, account: Account) -> Notice:
    ctx = _Context(db, account)
    said = ctx.said["probe"]
    url = ctx.link("/settings/notifications")
    return Notice(title=said["subject"], message=said["text"], url=url, priority=3, subject=said["subject"],
                  text=said["text"] + "\n", body=f'<p style="margin:0">{esc(said["text"])}</p>')
