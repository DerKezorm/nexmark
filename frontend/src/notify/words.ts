/**
 * The words of notifications (MARK-8) the pages share: a list's beat in short, the reason a way failed, the ways of
 * the account in a row.
 */
import type { TFunction } from "i18next";

import type { Beats, Problem, Way } from "./api";

/** "sofort" when price, word and dead go alike (the drawing's "Meldungen: sofort"), else "gemischt". */
export function beatSummary(beats: Beats, t: TFunction): string {
  const main = [beats.price, beats.word, beats.dead];
  return main.every((beat) => beat === main[0])
    ? t(`notify.beat.${main[0]}`)
    : t("notify.mixed");
}

export function reasonText(problem: Problem, t: TFunction): string {
  const code = ["unreachable", "status", "home", "mail"].includes(problem.code)
    ? problem.code
    : "unreachable";
  return t(`notify.reason.${code}`, {
    host: problem.host ?? "",
    detail: problem.detail ?? "",
  });
}

export function waysText(ways: readonly Way[], t: TFunction): string {
  return ways.length
    ? ways.map((way) => t(`notify.way.${way}`)).join(", ")
    : t("notify.inApp");
}
