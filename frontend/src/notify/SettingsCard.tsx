/**
 * Settings › Mein Konto › Meldungen (MARK-8, drawing M-Einstellungen): the ways with a box each (mail to the account's
 * address, ntfy with server and topic, nexsift with its address), "Probe senden" and its result beside each way, the
 * trouble of a way that fails (EC-1); quiet hours; the daily and weekly moments in the account's time zone; the
 * defaults (AC-3); "Je Liste" with every list's beats and "Ändern" (AC-15). Mail cannot be chosen before the operator
 * set up sending (EC-2). One "Speichern" for the ways and times; a double click saves once (EC-10).
 */
import { Bell, CalendarClock, ListChecks, MoonStar } from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../api/client";
import { problemText } from "../lib/errors";
import { listName } from "../lists/looks";
import {
  Button,
  Buttons,
  Card,
  CheckboxRow,
  Field,
  Notice,
  SelectField,
  formatDay,
  formatTime,
} from "../vendor/nexui";
import {
  KINDS,
  NOTIFY_CHANGED,
  notifyApi,
  type NotifyListRow,
  type NotifySettings,
  type Probe,
  type SettingsChange,
  type Way,
} from "./api";
import { ShareMailRow } from "../vendor/nexteilen";
import { ListNotifyDialog } from "./ListNotify";
import { reasonText } from "./words";

type Draft = {
  mail: boolean;
  ntfyOn: boolean;
  ntfyServer: string;
  ntfyTopic: string;
  siftOn: boolean;
  siftUrl: string;
  quietOn: boolean;
  from: string;
  to: string;
  daily: string;
  weeklyDay: number;
  weeklyTime: string;
  weeklyMail: boolean;
  dailyMail: boolean;
  shared: boolean;
};

function draftOf(view: NotifySettings): Draft {
  return {
    mail: view.ways.mail.on,
    ntfyOn: view.ways.ntfy.on,
    ntfyServer: view.ways.ntfy.server,
    ntfyTopic: view.ways.ntfy.topic,
    siftOn: view.ways.nexsift.on,
    siftUrl: view.ways.nexsift.url,
    quietOn: view.quiet.on,
    from: view.quiet.from,
    to: view.quiet.to,
    daily: view.daily,
    weeklyDay: view.weekly.day,
    weeklyTime: view.weekly.time,
    weeklyMail: view.weekly_mail,
    dailyMail: view.daily_mail,
    shared: view.shared ?? true,
  };
}

function changeOf(draft: Draft): SettingsChange {
  return {
    mail: draft.mail,
    ntfy: {
      on: draft.ntfyOn,
      server: draft.ntfyServer,
      topic: draft.ntfyTopic,
    },
    nexsift: { on: draft.siftOn, url: draft.siftUrl },
    quiet: { on: draft.quietOn, from: draft.from, to: draft.to },
    daily: draft.daily,
    weekly: { day: draft.weeklyDay, time: draft.weeklyTime },
    weekly_mail: draft.weeklyMail,
    daily_mail: draft.dailyMail,
    shared: draft.shared,
  };
}

const WAY_FIELDS: Record<Way, (keyof Draft)[]> = {
  mail: ["mail"],
  ntfy: ["ntfyOn", "ntfyServer", "ntfyTopic"],
  nexsift: ["siftOn", "siftUrl"],
};

function ProbeLine({ probe }: { probe: Probe | null }) {
  const { t, i18n } = useTranslation();
  if (!probe) return null;
  const when = {
    day: formatDay(probe.at, i18n.language),
    time: formatTime(probe.at, i18n.language),
  };
  return probe.ok ? (
    <p
      className="m-0 text-[13px] text-ok-500"
      data-testid="notify-probe-result"
      data-ok="true"
    >
      {t("notify.settings.probeOk", when)}
    </p>
  ) : (
    <p
      className="m-0 text-[13px] text-bad-500"
      data-testid="notify-probe-result"
      data-ok="false"
    >
      {t("notify.settings.probeFailed", {
        ...when,
        reason: reasonText(probe, t),
      })}
    </p>
  );
}

function WayBox({ children, testId }: { children: ReactNode; testId: string }) {
  return (
    <div className="flex flex-col gap-3" data-testid={testId}>
      {children}
    </div>
  );
}

export function NotifySettingsPage() {
  const { t, i18n } = useTranslation();
  const [view, setView] = useState<NotifySettings | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [fields, setFields] = useState<string[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [probing, setProbing] = useState<Way | null>(null);
  const [editing, setEditing] = useState<NotifyListRow | null>(null);
  const saving = useRef(false);
  const probeBusy = useRef(false);

  const take = useCallback((found: NotifySettings) => {
    setView(found);
    setDraft(draftOf(found));
    setFields([]);
  }, []);

  const load = useCallback(() => {
    notifyApi.settings().then(take, (error) => setProblem(problemText(error)));
  }, [take]);

  useEffect(() => {
    load();
    window.addEventListener(NOTIFY_CHANGED, load);
    return () => window.removeEventListener(NOTIFY_CHANGED, load);
  }, [load]);

  if (!view || !draft)
    return problem ? <Notice tone="danger">{problem}</Notice> : null;

  const base = draftOf(view);
  const dirty = (Object.keys(draft) as (keyof Draft)[]).some(
    (key) => draft[key] !== base[key],
  );
  const wayDirty = (way: Way) =>
    WAY_FIELDS[way].some((key) => draft[key] !== base[key]);
  const change = (part: Partial<Draft>) => {
    setDraft({ ...draft, ...part });
    setSaved(false);
  };
  const fieldError = (name: string, text: string) =>
    fields.includes(name) ? text : undefined;

  const save = async () => {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    setProblem("");
    try {
      take(await notifyApi.save(changeOf(draft)));
      setSaved(true);
    } catch (error) {
      const named =
        error instanceof ApiError && Array.isArray(error.values.fields)
          ? (error.values.fields as string[])
          : [];
      setFields(named);
      setProblem(problemText(error));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  const probe = async (way: Way) => {
    if (probeBusy.current) return;
    probeBusy.current = true;
    setProbing(way);
    try {
      const result = await notifyApi.probe(way);
      setView((was) =>
        was
          ? {
              ...was,
              ways: { ...was.ways, [way]: { ...was.ways[way], probe: result } },
            }
          : was,
      );
    } catch (error) {
      setProblem(problemText(error));
    } finally {
      probeBusy.current = false;
      setProbing(null);
    }
  };

  const probeButton = (way: Way, on: boolean) =>
    on && (
      <div className="flex flex-wrap items-center gap-3">
        <Button
          kind="secondary"
          size="sm"
          icon="Send"
          busy={probing === way}
          disabled={wayDirty(way)}
          onClick={() => void probe(way)}
          testId={`notify-probe-${way}`}
        >
          {t("notify.settings.probe")}
        </Button>
        {wayDirty(way) && (
          <span className="text-[13px] text-mist-500">
            {t("notify.settings.probeSaveFirst")}
          </span>
        )}
      </div>
    );

  const trouble = (way: Way) => {
    const found = view.trouble[way];
    if (!found) return null;
    return (
      <p
        className="m-0 text-[13px] text-warn-500"
        role="status"
        data-testid={`notify-trouble-${way}`}
      >
        {t("notify.settings.trouble", {
          reason: reasonText(found, t),
          time: formatTime(found.since, i18n.language),
          count: found.waiting,
        })}
      </p>
    );
  };

  const mail = view.ways.mail;
  const mailHint = mail.ready
    ? t("notify.settings.mailTo", { address: mail.address })
    : mail.server
      ? t("notify.settings.mailUnconfirmed")
      : t("notify.settings.mailOff");
  const days = [0, 1, 2, 3, 4, 5, 6];

  return (
    <div className="flex flex-col gap-6" data-testid="notify-settings">
      <Card id="notify-ways" title={t("notify.settings.title")} icon={Bell}>
        <div className="flex flex-col gap-5">
          <p
            className="m-0 text-sm leading-[1.55] text-mist-500"
            data-testid="notify-lead"
          >
            {t("notify.settings.lead")}
          </p>
          <WayBox testId="notify-way-mail">
            <CheckboxRow
              label={t("notify.way.mail")}
              hint={mailHint}
              checked={draft.mail}
              disabled={!mail.ready}
              onChange={(checked) => change({ mail: checked })}
              testId="notify-mail"
            />
            {trouble("mail")}
            {probeButton("mail", mail.on)}
            {mail.on && <ProbeLine probe={mail.probe} />}
          </WayBox>
          <WayBox testId="notify-way-ntfy">
            <CheckboxRow
              label={t("notify.way.ntfy")}
              checked={draft.ntfyOn}
              onChange={(checked) => change({ ntfyOn: checked })}
              testId="notify-ntfy"
            />
            {draft.ntfyOn && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field
                  label={t("notify.settings.ntfyServer")}
                  value={draft.ntfyServer}
                  placeholder="https://ntfy.sh"
                  inputMode="url"
                  error={fieldError(
                    "ntfy.server",
                    t("notify.settings.fieldServer"),
                  )}
                  onChange={(event) =>
                    change({ ntfyServer: event.target.value })
                  }
                  data-testid="notify-ntfy-server"
                />
                <Field
                  label={t("notify.settings.ntfyTopic")}
                  value={draft.ntfyTopic}
                  error={fieldError(
                    "ntfy.topic",
                    t("notify.settings.fieldTopic"),
                  )}
                  onChange={(event) =>
                    change({ ntfyTopic: event.target.value })
                  }
                  data-testid="notify-ntfy-topic"
                />
              </div>
            )}
            {trouble("ntfy")}
            {probeButton("ntfy", view.ways.ntfy.on)}
            {view.ways.ntfy.on && <ProbeLine probe={view.ways.ntfy.probe} />}
          </WayBox>
          <WayBox testId="notify-way-nexsift">
            <CheckboxRow
              label={t("notify.way.nexsift")}
              checked={draft.siftOn}
              onChange={(checked) => change({ siftOn: checked })}
              testId="notify-nexsift"
            />
            {draft.siftOn && (
              <Field
                label={t("notify.settings.nexsiftUrl")}
                hints={[t("notify.settings.nexsiftHint")]}
                value={draft.siftUrl}
                inputMode="url"
                error={fieldError("nexsift.url", t("notify.settings.fieldUrl"))}
                onChange={(event) => change({ siftUrl: event.target.value })}
                data-testid="notify-nexsift-url"
              />
            )}
            {trouble("nexsift")}
            {probeButton("nexsift", view.ways.nexsift.on)}
            {view.ways.nexsift.on && (
              <ProbeLine probe={view.ways.nexsift.probe} />
            )}
          </WayBox>
        </div>
      </Card>

      <Card
        id="notify-quiet"
        title={t("notify.settings.quietTitle")}
        icon={MoonStar}
      >
        <div className="flex flex-col gap-4">
          <CheckboxRow
            label={t("notify.settings.quiet")}
            hint={t("notify.settings.quietHint")}
            checked={draft.quietOn}
            onChange={(checked) => change({ quietOn: checked })}
            testId="notify-quiet"
          />
          {draft.quietOn && (
            <div className="grid max-w-sm grid-cols-2 gap-3">
              <Field
                type="time"
                label={t("notify.settings.from")}
                value={draft.from}
                error={fieldError("quiet.from", t("notify.settings.fieldTime"))}
                onChange={(event) => change({ from: event.target.value })}
                data-testid="notify-quiet-from"
              />
              <Field
                type="time"
                label={t("notify.settings.to")}
                value={draft.to}
                error={fieldError("quiet.to", t("notify.settings.fieldTime"))}
                onChange={(event) => change({ to: event.target.value })}
                data-testid="notify-quiet-to"
              />
            </div>
          )}
        </div>
      </Card>

      <Card
        id="notify-times"
        title={t("notify.settings.timesTitle")}
        icon={CalendarClock}
      >
        <div className="flex flex-col gap-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field
              type="time"
              label={t("notify.settings.daily")}
              value={draft.daily}
              error={fieldError("daily", t("notify.settings.fieldTime"))}
              onChange={(event) => change({ daily: event.target.value })}
              data-testid="notify-daily"
            />
            <SelectField
              label={t("notify.settings.weekly")}
              value={String(draft.weeklyDay)}
              options={days.map((day) => ({
                value: String(day),
                label: t(`notify.settings.days.${day}`),
              }))}
              onChange={(event) =>
                change({ weeklyDay: Number(event.target.value) })
              }
              data-testid="notify-weekly-day"
            />
            <Field
              type="time"
              label={t("notify.settings.weeklyTime")}
              value={draft.weeklyTime}
              error={fieldError("weekly.time", t("notify.settings.fieldTime"))}
              onChange={(event) => change({ weeklyTime: event.target.value })}
              data-testid="notify-weekly-time"
            />
          </div>
          <p
            className="m-0 text-[13px] text-mist-500"
            data-testid="notify-zone"
          >
            {t("notify.settings.zone", { zone: view.zone })}
          </p>
          {draft.mail && (
            <div className="flex flex-col gap-3">
              <CheckboxRow
                label={t("notify.settings.dailyMail")}
                checked={draft.dailyMail}
                onChange={(checked) => change({ dailyMail: checked })}
                testId="notify-daily-mail"
              />
              <CheckboxRow
                label={t("notify.settings.weeklyMail")}
                checked={draft.weeklyMail}
                onChange={(checked) => change({ weeklyMail: checked })}
                testId="notify-weekly-mail"
              />
            </div>
          )}
          {/* MARK-10 AC-6: the module's switch for the mail of a new share, on until switched off. */}
          <ShareMailRow
            checked={draft.shared}
            onChange={(checked) => change({ shared: checked })}
          />
          <p
            className="m-0 text-[13px] text-mist-500"
            data-testid="notify-defaults"
          >
            {t("notify.defaults")}
          </p>
        </div>
      </Card>

      {problem && <Notice tone="danger">{problem}</Notice>}
      <div className="flex flex-wrap items-center justify-end gap-3">
        {saved && !dirty && (
          <span
            className="text-sm text-ok-500"
            role="status"
            data-testid="notify-saved"
          >
            {t("notify.settings.saved")}
          </span>
        )}
        <Buttons end>
          <Button
            kind="secondary"
            icon="Undo2"
            disabled={!dirty || busy}
            onClick={() => take(view)}
            testId="notify-discard"
          >
            {t("notify.settings.discard")}
          </Button>
          <Button
            kind="primary"
            icon="Check"
            busy={busy}
            disabled={!dirty}
            onClick={() => void save()}
            testId="notify-save"
          >
            {t("notify.settings.save")}
          </Button>
        </Buttons>
      </div>

      <Card
        id="notify-lists"
        title={t("notify.settings.listsTitle")}
        icon={ListChecks}
      >
        <ul
          className="m-0 flex list-none flex-col divide-y divide-ink-700 p-0"
          data-testid="notify-lists"
        >
          {view.lists.map((row) => {
            const name = listName(row, t);
            return (
              <li
                key={row.id}
                className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3"
                data-testid="notify-list-row"
              >
                <div className="min-w-0 flex-1">
                  <p
                    className="m-0 break-words text-sm font-medium text-mist-100"
                    data-testid="notify-list-name"
                  >
                    {row.owner
                      ? t("notify.settings.sharedName", {
                          name,
                          owner: row.owner.name,
                        })
                      : name}
                  </p>
                  <p
                    className="m-0 text-[13px] text-mist-500"
                    data-testid="notify-list-beats"
                  >
                    {KINDS.map(
                      (kind) =>
                        `${t(`notify.kindShort.${kind}`)}: ${t(`notify.beat.${row.beats[kind]}`)}`,
                    ).join(" · ")}
                  </p>
                </div>
                <button
                  type="button"
                  className="nn-btn nn-btn-quiet"
                  aria-label={t("notify.settings.changeOf", { name })}
                  onClick={() => setEditing(row)}
                  data-testid="notify-list-change"
                >
                  {t("notify.settings.change")}
                </button>
              </li>
            );
          })}
        </ul>
      </Card>
      {editing && (
        <ListNotifyDialog
          list={{ id: editing.id, name: listName(editing, t) }}
          onClose={() => {
            setEditing(null);
            load();
          }}
        />
      )}
    </div>
  );
}
