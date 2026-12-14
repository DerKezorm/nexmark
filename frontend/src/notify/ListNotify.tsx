/**
 * A list's notices for the person (MARK-8, drawing M-Liste): the dialog "Meldungen für „<Liste>“" from the list's menu
 * "…" and the settings' "Ändern", and the same form in the tab "Meine Meldungen" of "Liste bearbeiten". The beat per
 * kind (AC-2), the defaults (AC-3), "Wohin" as in the account or chosen for this list (AC-8), "Bündeln" (AC-9), the
 * entries with a beat of their own (AC-10). Each person sets only their own, also with "Lesen" (AC-7). The head of a
 * list says the beat in short: "Meldungen: sofort", for a shared one "Deine Meldungen: …" (AC-15).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Check } from "../components/Check";
import { Dialog } from "../components/Dialog";
import { problemText } from "../lib/errors";
import type { ListRow } from "../lists/api";
import { CheckboxRow, SelectField } from "../vendor/nexui";
import {
  BEATS,
  KINDS,
  NOTIFY_CHANGED,
  WAYS,
  notifyApi,
  notifyChanged,
  type Beats,
  type ListNotify,
  type Way,
} from "./api";
import { beatSummary, waysText } from "./words";

type Draft = {
  beats: Beats;
  own: boolean;
  ways: Record<Way, boolean>;
  bundle: boolean;
};

function draftOf(found: ListNotify): Draft {
  const ways =
    found.ways ??
    (Object.fromEntries(
      WAYS.map((way) => [way, found.account_ways.includes(way)]),
    ) as Record<Way, boolean>);
  return {
    beats: found.beats,
    own: found.ways !== null,
    ways,
    bundle: found.bundle,
  };
}

export function ListNotifyForm({
  list,
  onDone,
}: {
  list: { id: number; name: string };
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const [found, setFound] = useState<ListNotify | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);

  useEffect(() => {
    let live = true;
    notifyApi.list(list.id).then(
      (answer) => {
        if (!live) return;
        setFound(answer);
        setDraft(draftOf(answer));
      },
      (error) => live && setProblem(problemText(error)),
    );
    return () => {
      live = false;
    };
  }, [list.id]);

  if (!found || !draft)
    return problem ? (
      <p role="alert" className="m-0 text-sm text-bad-500">
        {problem}
      </p>
    ) : null;

  const save = async () => {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    setProblem("");
    try {
      await notifyApi.saveList(list.id, {
        beats: draft.beats,
        ways: draft.own ? draft.ways : null,
        bundle: draft.bundle,
      });
      notifyChanged();
      onDone();
    } catch (error) {
      setProblem(problemText(error));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  const ready = WAYS.filter((way) => found.ready[way]);
  return (
    <form
      className="space-y-5"
      data-testid="list-notify"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <p className="m-0 text-sm text-mist-300" data-testid="list-notify-only">
        {found.others.length
          ? t("notify.list.others", {
              count: found.others.length,
              names: found.others.join(", "),
            })
          : t("notify.list.onlyYou")}
      </p>
      <fieldset className="m-0 space-y-3 border-0 p-0">
        <legend className="mb-2 p-0 text-sm font-medium text-mist-100">
          {t("notify.list.beats")}
        </legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {KINDS.map((kind) => (
            <SelectField
              key={kind}
              label={t(`notify.kind.${kind}`)}
              value={draft.beats[kind]}
              options={BEATS.map((beat) => ({
                value: beat,
                label: t(`notify.beat.${beat}`),
              }))}
              onChange={(event) =>
                setDraft({
                  ...draft,
                  beats: {
                    ...draft.beats,
                    [kind]: event.target.value as Beats[typeof kind],
                  },
                })
              }
              data-testid={`list-notify-beat-${kind}`}
            />
          ))}
        </div>
        <p
          className="m-0 text-[13px] text-mist-500"
          data-testid="list-notify-defaults"
        >
          {t("notify.defaults")}
        </p>
      </fieldset>
      <fieldset className="m-0 space-y-2 border-0 p-0">
        <legend className="mb-2 p-0 text-sm font-medium text-mist-100">
          {t("notify.list.where")}
        </legend>
        {!draft.own && (
          <p
            className="m-0 text-sm text-mist-300"
            data-testid="list-notify-like-account"
          >
            {t("notify.list.likeAccount", {
              ways: waysText(found.account_ways, t),
            })}
          </p>
        )}
        {ready.length === 0 ? (
          <p
            className="m-0 text-[13px] text-mist-500"
            data-testid="list-notify-no-way"
          >
            {t("notify.list.noWay")}
          </p>
        ) : (
          <label className="flex items-center gap-2.5 text-sm text-mist-200">
            <Check
              checked={draft.own}
              onChange={(own) => setDraft({ ...draft, own })}
              data-testid="list-notify-own"
            />
            {t("notify.list.own")}
          </label>
        )}
        {draft.own && (
          <div className="flex flex-wrap gap-x-5 gap-y-2 pl-7">
            {ready.map((way) => (
              <label
                key={way}
                className="flex items-center gap-2 text-sm text-mist-200"
              >
                <Check
                  checked={draft.ways[way]}
                  onChange={(on) =>
                    setDraft({ ...draft, ways: { ...draft.ways, [way]: on } })
                  }
                  data-testid={`list-notify-way-${way}`}
                />
                {t(`notify.way.${way}`)}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      <CheckboxRow
        label={t("notify.list.bundle")}
        hint={t("notify.list.bundleHint")}
        checked={draft.bundle}
        onChange={(bundle) => setDraft({ ...draft, bundle })}
        testId="list-notify-bundle"
      />
      {found.entries.length > 0 && (
        <p
          className="m-0 break-words text-[13px] text-mist-400"
          data-testid="list-notify-entries"
        >
          {t("notify.list.entries", {
            count: found.entries.length,
            titles: found.entries
              .map(
                (entry) => `${entry.title} (${t(`notify.beat.${entry.beat}`)})`,
              )
              .join(", "),
          })}
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500">
          {problem}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <button
          type="button"
          className="nn-btn nn-btn-quiet"
          onClick={onDone}
          data-testid="list-notify-cancel"
        >
          {t("notify.list.cancel")}
        </button>
        <button
          type="submit"
          className="nn-btn nn-btn-accent"
          disabled={busy}
          data-testid="list-notify-save"
        >
          {t("notify.list.save")}
        </button>
      </div>
    </form>
  );
}

export function ListNotifyDialog({
  list,
  onClose,
}: {
  list: { id: number; name: string };
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Dialog
      title={t("notify.list.title", { name: list.name })}
      onClose={onClose}
      medium
    >
      <ListNotifyForm list={list} onDone={onClose} />
    </Dialog>
  );
}

/** "Meldungen: sofort" in the head of a list; for a shared one "Deine Meldungen: …" (AC-15). */
export function NotifyHead({ list }: { list: ListRow }) {
  const { t } = useTranslation();
  const [beats, setBeats] = useState<Beats | null>(null);
  const load = useCallback(() => {
    notifyApi.list(list.id).then(
      (found) => setBeats(found.beats),
      () => setBeats(null),
    );
  }, [list.id]);
  useEffect(() => {
    load();
    window.addEventListener(NOTIFY_CHANGED, load);
    return () => window.removeEventListener(NOTIFY_CHANGED, load);
  }, [load]);
  if (!beats) return null;
  const beat = beatSummary(beats, t);
  return (
    <span data-testid="list-head-notify">
      {list.level === "owner"
        ? t("notify.list.head", { beat })
        : t("notify.list.headShared", { beat })}
    </span>
  );
}
