/**
 * The line at an entry under its watchers (MARK-8 AC-10, drawing H-Eintrag): "Meldungen sofort, wie die Liste ›" or
 * the entry's own beat; a click opens the entry's own choice: "Wie die Liste" or a beat, "Auch in den Ruhezeiten", and
 * "Keine Mails zu diesem Eintrag" (the footer's "Für diesen Eintrag abbestellen", AC-12).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Check } from "../components/Check";
import { Dialog } from "../components/Dialog";
import type { EntryDetail } from "../entries/api";
import { problemText } from "../lib/errors";
import { SelectField } from "../vendor/nexui";
import {
  BEATS,
  NOTIFY_CHANGED,
  notifyApi,
  notifyChanged,
  type Beat,
  type EntryNotify as Found,
} from "./api";
import { beatSummary } from "./words";

function EntryDialog({
  entry,
  found,
  onClose,
}: {
  entry: EntryDetail;
  found: Found;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [beat, setBeat] = useState<Beat | "">(found.beat ?? "");
  const [through, setThrough] = useState(found.quiet_through);
  const [mailOff, setMailOff] = useState(found.mail_off);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const save = async () => {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    try {
      await notifyApi.saveEntry(entry.id, {
        beat: beat || null,
        quiet_through: through,
        mail_off: mailOff,
      });
      notifyChanged();
      onClose();
    } catch (error) {
      setProblem(problemText(error));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };
  return (
    <Dialog title={t("notify.entry.title")} onClose={onClose}>
      <form
        className="space-y-4"
        data-testid="entry-notify"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <SelectField
          label={t("notify.entry.beat")}
          value={beat}
          options={[
            {
              value: "",
              label: t("notify.entry.followList", {
                beat: beatSummary(found.list_beats, t),
              }),
            },
            ...BEATS.map((each) => ({
              value: each,
              label: t(`notify.beat.${each}`),
            })),
          ]}
          onChange={(event) => setBeat(event.target.value as Beat | "")}
          data-testid="entry-notify-beat"
        />
        {beat === "now" && (
          <label className="flex items-center gap-2.5 text-sm text-mist-200">
            <Check
              checked={through}
              onChange={setThrough}
              data-testid="entry-notify-quiet"
            />
            {t("notify.entry.quietThrough")}
          </label>
        )}
        <label className="flex items-center gap-2.5 text-sm text-mist-200">
          <Check
            checked={mailOff}
            onChange={setMailOff}
            data-testid="entry-notify-mail-off"
          />
          {t("notify.entry.mailOff")}
        </label>
        {problem && (
          <p role="alert" className="m-0 text-sm text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="nn-btn nn-btn-quiet"
            onClick={onClose}
          >
            {t("notify.entry.cancel")}
          </button>
          <button
            type="submit"
            className="nn-btn nn-btn-accent"
            disabled={busy}
            data-testid="entry-notify-save"
          >
            {t("notify.entry.save")}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

export function EntryNotifyLine({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation();
  const [found, setFound] = useState<Found | null>(null);
  const [open, setOpen] = useState(false);
  const load = useCallback(() => {
    notifyApi.entry(entry.id).then(setFound, () => setFound(null));
  }, [entry.id]);
  useEffect(() => {
    load();
    window.addEventListener(NOTIFY_CHANGED, load);
    return () => window.removeEventListener(NOTIFY_CHANGED, load);
  }, [load]);
  if (!found) return null;
  const text = found.beat
    ? t("notify.entry.own", { beat: t(`notify.beat.${found.beat}`) })
    : t("notify.entry.likeList", { beat: beatSummary(found.list_beats, t) });
  return (
    <>
      <button
        type="button"
        className="w-full rounded-[12px] border border-ink-700 bg-ink-850 px-4 py-3 text-left text-sm text-mist-300 hover:text-mist-100"
        onClick={() => setOpen(true)}
        data-testid="entry-notify-line"
      >
        {text}
      </button>
      {open && (
        <EntryDialog
          entry={entry}
          found={found}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
