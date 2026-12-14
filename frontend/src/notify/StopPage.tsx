/**
 * The page of a link to unsubscribe in a mail (MARK-8 AC-12), without signing in: one click on the link ends that kind
 * of mail (the page does it as it opens), says so, that ntfy and nexsift stay as they are, and offers "Rückgängig".
 * A forged or old link changes nothing.
 */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { Logo } from "../components/Logo";
import { useTitle } from "../lib/title";
import { notifyApi, type StopInfo } from "./api";

export function StopPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("t") ?? "";
  const [info, setInfo] = useState<StopInfo | null>(null);
  const [bad, setBad] = useState(false);
  const [busy, setBusy] = useState(false);
  const started = useRef(false);
  useTitle(t("notify.stop.title"));

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    notifyApi.stop(token).then(setInfo, () => setBad(true));
  }, [token]);

  const flip = async () => {
    if (!info || busy) return;
    setBusy(true);
    try {
      setInfo(
        await (info.stopped ? notifyApi.undo(token) : notifyApi.stop(token)),
      );
    } catch {
      setBad(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-dvh items-start justify-center bg-ink-900 px-4 py-16">
      <div
        className="nn-card w-full max-w-md space-y-4 p-6"
        data-testid="notify-stop"
      >
        <Logo size={32} />
        <h1 className="m-0 text-lg font-semibold text-mist-100">
          {t("notify.stop.title")}
        </h1>
        {bad && (
          <p
            role="alert"
            className="m-0 text-sm text-bad-500"
            data-testid="notify-stop-bad"
          >
            {t("notify.stop.bad")}
          </p>
        )}
        {info && (
          <>
            <p
              className="m-0 break-words text-sm text-mist-200"
              role="status"
              data-testid="notify-stop-text"
            >
              {info.stopped
                ? t(`notify.stop.${info.scope}`, { title: info.title })
                : t("notify.stop.back")}
            </p>
            <p className="m-0 text-sm text-mist-400">
              {t("notify.stop.others")}
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="nn-btn nn-btn-quiet"
                disabled={busy}
                onClick={() => void flip()}
                data-testid="notify-stop-flip"
              >
                {info.stopped ? t("notify.stop.undo") : t("notify.stop.again")}
              </button>
              <Link
                to="/settings/notifications"
                className="nn-btn nn-btn-quiet"
                data-testid="notify-stop-settings"
              >
                {t("notify.stop.settings")}
              </Link>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
