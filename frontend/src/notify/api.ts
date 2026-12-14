/**
 * Notifications (MARK-8), as `routers/notify.py` answers them: the account's ways with their tests and trouble, quiet
 * hours and moments, the beats per list and entry, and unsubscribing from a mail without signing in.
 */
import { api } from "../api/client";
import type { Person } from "../lists/api";

export type Beat = "now" | "daily" | "weekly" | "off";
export type Kind = "price" | "word" | "dead" | "any";
export type Way = "mail" | "ntfy" | "nexsift";
export type Beats = Record<Kind, Beat>;

export const BEATS: readonly Beat[] = ["now", "daily", "weekly", "off"];
export const KINDS: readonly Kind[] = ["price", "word", "dead", "any"];
export const WAYS: readonly Way[] = ["mail", "ntfy", "nexsift"];

/** What went wrong on a way: `unreachable`, `status` (HTTP `detail`), `home`, `mail` (the server's code). */
export type Problem = { code: string; host?: string; detail?: string };
export type Probe = Problem & { at: string; ok: boolean };
export type Trouble = Problem & { since: string; waiting: number };

export type NotifyListRow = {
  id: number;
  name: string;
  inbox: boolean;
  color: string;
  owner: Person | null;
  beats: Beats;
  own_ways: boolean;
  bundle: boolean;
};

export type NotifySettings = {
  ways: {
    mail: {
      on: boolean;
      ready: boolean;
      server: boolean;
      address: string;
      probe: Probe | null;
    };
    ntfy: { on: boolean; server: string; topic: string; probe: Probe | null };
    nexsift: { on: boolean; url: string; probe: Probe | null };
  };
  trouble: Partial<Record<Way, Trouble>>;
  quiet: { on: boolean; from: string; to: string };
  daily: string;
  weekly: { day: number; time: string };
  weekly_mail: boolean;
  daily_mail: boolean;
  /** "Wenn jemand etwas mit dir teilt" (module teilen, MARK-10). */
  shared?: boolean;
  zone: string;
  defaults: Beats;
  lists: NotifyListRow[];
};

export type SettingsChange = {
  mail?: boolean;
  ntfy?: { on?: boolean; server?: string; topic?: string };
  nexsift?: { on?: boolean; url?: string };
  quiet?: { on?: boolean; from?: string; to?: string };
  daily?: string;
  weekly?: { day?: number; time?: string };
  weekly_mail?: boolean;
  daily_mail?: boolean;
  shared?: boolean;
};

export type ListNotify = {
  beats: Beats;
  ways: Record<Way, boolean> | null;
  bundle: boolean;
  account_ways: Way[];
  ready: Record<Way, boolean>;
  entries: { id: number; title: string; beat: Beat; quiet_through: boolean }[];
  others: string[];
  defaults: Beats;
};

export type EntryNotify = {
  beat: Beat | null;
  quiet_through: boolean;
  mail_off: boolean;
  list_beats: Beats;
};

export type StopInfo = {
  scope: "entry" | "all" | "weekly" | "daily";
  title: string;
  stopped: boolean;
};

export const notifyApi = {
  settings: () => api<NotifySettings>("/api/notify"),
  save: (body: SettingsChange) =>
    api<NotifySettings>("/api/notify", { method: "PUT", body }),
  probe: (way: Way) =>
    api<Probe>("/api/notify/probe", { method: "POST", body: { way } }),
  list: (id: number) => api<ListNotify>(`/api/lists/${id}/notify`),
  saveList: (
    id: number,
    body: {
      beats?: Partial<Beats>;
      ways?: Record<Way, boolean> | null;
      bundle?: boolean;
    },
  ) => api<ListNotify>(`/api/lists/${id}/notify`, { method: "PUT", body }),
  entry: (id: number) => api<EntryNotify>(`/api/entries/${id}/notify`),
  saveEntry: (
    id: number,
    body: { beat?: Beat | null; quiet_through?: boolean; mail_off?: boolean },
  ) => api<EntryNotify>(`/api/entries/${id}/notify`, { method: "PUT", body }),
  stopInfo: (token: string) =>
    api<StopInfo>("/api/notify/stop", { query: { t: token } }),
  stop: (token: string) =>
    api<StopInfo>("/api/notify/stop", { method: "POST", query: { t: token } }),
  undo: (token: string) =>
    api<StopInfo>("/api/notify/stop/undo", {
      method: "POST",
      query: { t: token },
    }),
};

/** Saved somewhere else (a list's dialog, an entry): the heads and lines that show a beat read again. */
export const NOTIFY_CHANGED = "nexmark:notify-changed";

/** The list menu's "Meldungen": the shell's dialog part opens for the list sent along. */
export const OPEN = "nexmark:notify-open";

export function notifyChanged(): void {
  window.dispatchEvent(new Event(NOTIFY_CHANGED));
}
