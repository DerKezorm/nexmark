/**
 * The parts of MARK-8 the frame mounts: the list dialog opened from the menu "…" (it lives in the shell, so the menu
 * only sends the list) and the tab "Meine Meldungen" of "Liste bearbeiten".
 */
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import type { ListRow } from "../lists/api";
import { listName } from "../lists/looks";
import { ListNotifyDialog, ListNotifyForm } from "./ListNotify";
import { OPEN } from "./api";

/** The dialog of a list, opened from the menu "…". */
export function ListDialogPart() {
  const { t } = useTranslation();
  const [list, setList] = useState<ListRow | null>(null);
  useEffect(() => {
    const open = (event: Event) =>
      setList((event as CustomEvent<ListRow>).detail);
    window.addEventListener(OPEN, open);
    return () => window.removeEventListener(OPEN, open);
  }, []);
  if (!list) return null;
  return (
    <ListNotifyDialog
      list={{ id: list.id, name: listName(list, t) }}
      onClose={() => setList(null)}
    />
  );
}

export function EditTab({ list }: { list: ListRow }) {
  const { t } = useTranslation();
  const [round, setRound] = useState(0);
  return (
    <ListNotifyForm
      key={round}
      list={{ id: list.id, name: listName(list, t) }}
      onDone={() => setRound((was) => was + 1)}
    />
  );
}
