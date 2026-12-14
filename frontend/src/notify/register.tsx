/**
 * Docks MARK-8 into the frame: the card under Settings › Meldungen in place of "Kommt bald", the beat in the head of a
 * list, "Meldungen" in the list's menu "…" and the tab "Meine Meldungen", the line at an entry under its watchers,
 * and the page of a link to unsubscribe, outside the sign-in.
 */
import i18next from "i18next";

import { ENTRY_SLOTS } from "../entries/slots";
import { GUEST_ROUTES, SHELL_PARTS, addSettingsCard } from "../extensions";
import { LIST_SLOTS } from "../lists/slots";
import { EntryNotifyLine } from "./EntryNotify";
import { OPEN } from "./api";
import { NotifyHead } from "./ListNotify";
import { EditTab, ListDialogPart } from "./Parts";
import { NotifySettingsPage } from "./SettingsCard";
import { StopPage } from "./StopPage";

let done = false;

function registerNotify(): void {
  if (done) return;
  done = true;
  addSettingsCard("notifications", {
    key: "notifications",
    render: () => <NotifySettingsPage />,
  });
  LIST_SLOTS.notify = (list) => <NotifyHead list={list} />;
  LIST_SLOTS.editTabs.notify = (list) => <EditTab list={list} />;
  LIST_SLOTS.menu.push({
    key: "notify",
    label: () => i18next.t("notify.list.menu"),
    run: (list) =>
      window.dispatchEvent(new CustomEvent(OPEN, { detail: list })),
  });
  SHELL_PARTS.push({ key: "notify-list", render: () => <ListDialogPart /> });
  const side = ENTRY_SLOTS.detailSide;
  ENTRY_SLOTS.detailSide = (entry) => (
    <>
      {side?.(entry)}
      <EntryNotifyLine entry={entry} />
    </>
  );
  GUEST_ROUTES.push({ path: "notify/stop", element: <StopPage /> });
}

registerNotify();
