// The site's REST API (server/schnaps_web/app.py) and the browser-kept seat
// tokens and nickname.

import type {Frame, Presentation} from '../gui/table_types.ts';
import type {Lang} from '../i18n/strings.ts';
import {
  type Account,
  currentPlayer,
  forgetAccount as forget,
  type KeyValue,
  loadAccounts,
  rememberAccount as remember,
  setCurrentPlayer,
} from './accounts.ts';

export type {Account} from './accounts.ts';

export interface SeatInfo {
  readonly kind: 'empty' | 'human' | 'bot';
  readonly name: string;
  readonly bot: string | null;
  /** The bot's kind as the site offers it ("Bologna", "Firenze", "Verona", "Napoli"). */
  readonly botLabel?: string | null;
  readonly online: boolean;
  readonly you: boolean;
  /** A logged-in user (rated), not a guest. */
  readonly account?: boolean;
}

/** Each pair's rating (seats 0+2, 1+3); null while a seat is a guest or empty. */
export type PairRatings = readonly [number | null, number | null];

/** The rating line of a set that just ended (server: Table._rate_set). */
export interface SetRating {
  readonly rated: boolean;
  /** Why not rated: "guest", "seats changed", "same pair"; null when rated. */
  readonly unrated: string | null;
  readonly before: readonly number[] | null;
  readonly after: readonly number[] | null;
}

/** The site settings the admin changes (GET /api/settings). */
export interface SiteSettings {
  /** Whether players see ratings (they are kept either way). */
  readonly showRatings: boolean;
}

/** One rated pair (GET /api/ratings, best first). */
export interface PairStanding {
  readonly key: string;
  readonly players: ReadonlyArray<{readonly name: string; readonly bot: boolean}>;
  readonly rating: number;
  readonly won: number;
  readonly lost: number;
  readonly last: string | null;
}

export interface TableSummary {
  readonly id: string;
  readonly name: string;
  /** The language the table shows, chosen when it was started. */
  readonly lang: Lang;
  /** Opened with "Open table +": points and tricks show only once a deal is over. */
  readonly pro?: boolean;
  readonly phase: Phase;
  readonly seats: readonly SeatInfo[];
  readonly need: readonly number[] | null;
  readonly sets: readonly number[] | null;
  readonly ratings?: PairRatings;
}

export type Phase = 'open' | 'playing' | 'deal_over' | 'match_over' | 'closed';

export interface DealResult {
  readonly number: number;
  readonly set_number: number;
  readonly dealer: number;
  readonly caller: number;
  readonly contract: string;
  readonly declarer: number | null;
  readonly flecks: number;
  readonly winner: number;
  readonly points: number;
  readonly need_after: readonly number[];
  /** The cardthrowup that ended the deal (docs/cardthrowup.md), or null. */
  readonly throw?: DealThrow | null;
}

/** A recorded throw: who (table seat) and which. */
export interface DealThrow {
  readonly kind: ThrowKind;
  readonly seat: number;
  readonly text: string;
}

export type ThrowKind = 'resign';

/** The throw in a frame's view (game seats; deal.Throw.to_json). */
export interface FrameThrow {
  readonly kind: ThrowKind;
  /** The thrower's game seat. */
  readonly seat: number;
  readonly trick: number;
  readonly text: string;
}

export interface MatchInfo {
  readonly dealer: number;
  readonly caller: number;
  readonly need: readonly number[];
  readonly sets: readonly number[];
  readonly setNumber: number;
  readonly winner: number | null;
  readonly deals: readonly DealResult[];
}

export interface TableFrame extends Frame {
  readonly seatMap: readonly number[];
  readonly presentation: Presentation;
  /** What the viewer may do now: resign, show the hand (none to spectators). */
  readonly throws?: {readonly resign: boolean; readonly show: boolean};
}

/** What the table's WebSocket pushes (table.snapshot on the server). */
export interface TableSnapshot {
  readonly type: 'table';
  readonly id: string;
  readonly name: string;
  /** The language the table shows, chosen when it was started. */
  readonly lang: Lang;
  /** Opened with "Open table +": points and tricks show only once a deal is over. */
  readonly pro?: boolean;
  readonly phase: Phase;
  readonly you: number | null;
  readonly isCreator: boolean;
  readonly seats: readonly SeatInfo[];
  readonly match: MatchInfo | null;
  /** The match's id in the deal log (its deals: /deal/<matchId>/<n>). */
  readonly matchId?: string | null;
  /** The current (or just ended) deal's place in the deal log. */
  readonly dealRef?: DealRef | null;
  /** Whether you flagged the current (or just ended) deal. */
  readonly flagged?: boolean;
  readonly ratings?: PairRatings;
  readonly dealer: number | null;
  readonly toMove: number | null;
  readonly frame: TableFrame | null;
  /** Every hand is shown: the admin's all-cards view. */
  readonly reveal?: boolean;
  readonly lastResult: {
    readonly deal: DealResult;
    readonly setWinner: number | null;
    readonly matchWinner: number | null;
    /** When a set just ended: its rating change, or why it was not rated. */
    readonly rating?: SetRating | null;
  } | null;
  readonly bots: ReadonlyArray<{readonly name: string; readonly label: string}>;
  /** Between deals: the table seats holding the next deal back ("Wait"). */
  readonly waiting?: readonly number[];
}

/** Where a deal is in the deal log: /deal/<match>/<number>. */
export interface DealRef {
  readonly match: string;
  readonly number: number;
}

export const dealPath = (ref: DealRef) =>
  `/deal/${encodeURIComponent(ref.match)}/${ref.number}`;

/** A logged deal in a list (GET /api/deals; db.Db.deal_list). */
export interface DealSummary extends DealRef {
  readonly set_number: number;
  readonly time: string;
  readonly table: string;
  readonly players: readonly string[];
  readonly contract: string;
  readonly declarer: number | null;
  readonly flecks: number;
  readonly winner: number;
  readonly points: number;
  /** Each pair's points still needed after the deal. */
  readonly need_after?: readonly number[];
  /** The table seats that flagged it. */
  readonly flagged: readonly number[];
}

/** A set in the deal log (GET /api/deal-sets; db.Db.set_list). */
export interface DealSetSummary {
  readonly match: string;
  readonly set_number: number;
  readonly table: string | null;
  /** The times of its first and last logged deal. */
  readonly first: string;
  readonly last: string;
  /** How many of its deals are logged. */
  readonly deals: number;
  /** The names by seat at its last deal. */
  readonly players: readonly string[];
  /** Each pair's points still needed after its last deal. */
  readonly need: ReadonlyArray<number | null>;
  /** The pair that won it, null while unfinished. */
  readonly winner: number | null;
  /** How many of its deals are flagged. */
  readonly flagged: number;
}

/** One move of a logged deal (server deal.Deal.apply). */
export interface LoggedMove {
  /** The table seat. */
  readonly seat: number;
  readonly action: number;
  /** "Trump: Herz", "Pass", "Lomt", "Play Herz As", "Declare 40, lead …". */
  readonly text: string;
  readonly by: string;
  /** A bot's bid: the expected points for its pair of each bid it could make. */
  readonly why?: {
    readonly values?: Readonly<Record<string, number>>;
    /** Each call: the bot's chance its pair wins that contract. */
    readonly success?: Readonly<Record<string, number>>;
    /** Each bid: the bot's chance its pair wins the set after it. */
    readonly win?: Readonly<Record<string, number>>;
  };
  /** The success chance of each contract the mover could call (null: no table). */
  readonly chances?: Readonly<Record<string, number | null>>;
  /** The chance to win the Normal game the Fleck button showed. */
  readonly fleckChance?: number;
}

/** A whole logged deal (GET /api/deals/<match>/<number>). */
export interface LoggedDeal extends DealResult {
  readonly time: string;
  readonly match: string;
  readonly table: string;
  readonly players: ReadonlyArray<{
    readonly name: string;
    readonly kind: string;
    readonly bot: string | null;
  }>;
  readonly needBefore?: readonly number[];
  readonly trump: string | null;
  /** The hands as dealt, by table seat (card codes, "Th"). */
  readonly hands: ReadonlyArray<readonly string[]>;
  readonly moves: readonly LoggedMove[];
  /** Missing in deals logged before tricks were kept. */
  readonly tricks?: ReadonlyArray<{
    readonly cards: ReadonlyArray<{readonly seat: number; readonly card: string}>;
    readonly winner: number | null;
  }>;
  readonly declarations?: ReadonlyArray<{
    readonly seat: number;
    readonly suit: string;
    readonly points: number;
    readonly trick: number;
  }>;
  readonly shown?: readonly number[];
  readonly flagged?: readonly number[];
}

/** One table chat line (Table.chat on the server). */
export interface ChatMessage {
  readonly id: number;
  /** The table seat it came from. */
  readonly seat: number;
  readonly name: string;
  /** Plain text (emoji included), at most CHAT_MAX characters: never HTML.
   *  Empty for a voice message. */
  readonly text: string;
  /** A voice message: the clip to fetch (clipUrl), as recorded. */
  readonly audio?: {readonly clip: string; readonly mime: string; readonly seconds: number};
  /** When it was sent, in Unix seconds. */
  readonly at: number;
}

/** The longest chat line the server takes (table.CHAT_MAX). */
export const CHAT_MAX = 200;

/** The longest voice message, in seconds (table.CHAT_AUDIO_SECONDS). */
export const CHAT_AUDIO_SECONDS = 30;

/** Where a voice message's clip is served. */
export const clipUrl = (tableId: string, clip: string) =>
  `/api/tables/${encodeURIComponent(tableId)}/chat/audio/${encodeURIComponent(clip)}`;

/** Sends a recorded voice message (its type in Content-Type, as recorded). */
async function chatAudio(
  tableId: string,
  clip: Blob,
  seconds: number,
  token: string | null,
): Promise<void> {
  const headers: Record<string, string> = {'Content-Type': clip.type || 'audio/webm'};
  if (token) headers['X-Seat-Token'] = token;
  const response = await fetch(
    `/api/tables/${encodeURIComponent(tableId)}/chat/audio?seconds=${seconds.toFixed(1)}`,
    {method: 'POST', headers, body: clip},
  );
  if (!response.ok) throw await failure(response);
}

/** Everything the table's WebSocket pushes. */
export type SocketMessage =
  | TableSnapshot
  | {readonly type: 'chat'; readonly message: ChatMessage}
  | {readonly type: 'chatLog'; readonly messages: readonly ChatMessage[]}
  | {readonly type: 'chatError'; readonly error: string};

const TOKEN_KEY = (tableId: string) => `schnaps.token.${tableId}`;
const NAME_KEY = 'schnaps.nickname';

function load(key: string, store: Storage = localStorage): string | null {
  try {
    return store.getItem(key);
  } catch {
    return null;
  }
}

function save(key: string, value: string | null, store: Storage = localStorage): void {
  try {
    if (value === null) store.removeItem(key);
    else store.setItem(key, value);
  } catch {
    // Storage unavailable: the seat lasts as long as the page.
  }
}

// A seat token is kept per tab (sessionStorage: a reload keeps this tab's
// seat, even with two players in one browser) and per browser (localStorage:
// a new tab or a restarted browser finds the seat again).
export const tokenOf = (tableId: string) =>
  load(TOKEN_KEY(tableId), sessionStorage) ?? load(TOKEN_KEY(tableId));
export const setToken = (tableId: string, token: string | null) => {
  save(TOKEN_KEY(tableId), token, sessionStorage);
  save(TOKEN_KEY(tableId), token);
};
export const nickname = () => load(NAME_KEY) ?? '';
export const setNickname = (name: string) => save(NAME_KEY, name);

// The accounts on this device and who plays in this tab (accounts.ts).
const local = (): KeyValue => {
  try {
    return localStorage;
  } catch {
    return NO_STORAGE;
  }
};
const session = (): KeyValue => {
  try {
    return sessionStorage;
  } catch {
    return NO_STORAGE;
  }
};
const NO_STORAGE: KeyValue = {getItem: () => null, setItem: () => {}, removeItem: () => {}};
export const accounts = () => loadAccounts(local());
export const rememberAccount = (a: Account) => remember(local(), a);
export const forgetAccount = (username: string) => forget(local(), username);
/** Who plays in this tab: an account, null (a guest), undefined (ask). */
export const player = () => currentPlayer(session(), accounts());
export const setPlayer = (who: Account | null | undefined) => setCurrentPlayer(session(), who);

export class ApiError extends Error {
  /** The HTTP status (401: the device key is unknown; log in again). */
  readonly status: number;

  constructor(message: string, status = 0) {
    super(message);
    this.status = status;
  }
}

async function call<T>(
  method: string,
  path: string,
  body?: unknown,
  token?: string | null,
  userKey?: string | null,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers['X-Seat-Token'] = token;
  if (userKey) headers['X-User-Key'] = userKey;
  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? null : JSON.stringify(body),
  });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      data !== null && typeof data === 'object' && 'detail' in data
        ? String((data as {detail: unknown}).detail)
        : response.statusText;
    throw new ApiError(detail, response.status);
  }
  return data as T;
}

/** The detail of a failed response (FastAPI's {detail}), else its status text. */
async function failure(response: Response): Promise<ApiError> {
  const data: unknown = await response.json().catch(() => null);
  const detail =
    data !== null && typeof data === 'object' && 'detail' in data
      ? String((data as {detail: unknown}).detail)
      : response.statusText;
  return new ApiError(detail, response.status);
}

/** The admin account (the only one that may download and replace the database). */
export const ADMIN = 'admin';
export const isAdmin = (username: string) => username.trim().toLowerCase() === ADMIN;

/** The admin's copy of the whole database: the SQLite file and its name. */
async function downloadDatabase(key: string): Promise<{blob: Blob; name: string}> {
  const response = await fetch('/api/admin/database', {headers: {'X-User-Key': key}});
  if (!response.ok) throw await failure(response);
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? 'schnaps.db';
  return {blob: await response.blob(), name};
}

/** Replaces the whole database with an SQLite file (the server keeps a backup). */
async function uploadDatabase(
  key: string,
  file: Blob,
): Promise<{users: number; pairs: number; sets: number}> {
  const response = await fetch('/api/admin/database', {
    method: 'PUT',
    headers: {'X-User-Key': key, 'Content-Type': 'application/vnd.sqlite3'},
    body: file,
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as {users: number; pairs: number; sets: number};
}

/** Who sits down: a guest's nickname, or an account (by its key). */
export type Sitter = {readonly nickname: string} | {readonly account: Account};

const sitter = (who: Sitter) =>
  'account' in who
    ? {body: {}, key: who.account.key}
    : {body: {player: who.nickname}, key: null};

export const api = {
  tables: () => call<TableSummary[]>('GET', '/api/tables'),
  /** Every rated pair; none while the admin hides them, except for the admin. */
  ratings: (key?: string | null) => call<PairStanding[]>('GET', '/api/ratings', undefined, null, key),
  settings: () => call<SiteSettings>('GET', '/api/settings'),
  /** The admin: logged deals, newest first, `limit` after skipping `offset`
   *  (only flagged ones with `flagged`); `more`: older ones follow. */
  deals: (key: string, flagged: boolean, offset: number, limit = 50) => {
    const q = new URLSearchParams({limit: String(limit), offset: String(offset)});
    if (flagged) q.set('flagged', '1');
    return call<{deals: DealSummary[]; more: boolean}>(
      'GET',
      `/api/deals?${q.toString()}`,
      undefined,
      null,
      key,
    );
  },
  /** The admin: the deal log by set, newest first, `limit` after skipping
   *  `offset` (only sets with a flagged deal with `flagged`). */
  dealSets: (key: string, flagged: boolean, offset: number, limit = 50) => {
    const q = new URLSearchParams({limit: String(limit), offset: String(offset)});
    if (flagged) q.set('flagged', '1');
    return call<{sets: DealSetSummary[]; more: boolean}>(
      'GET',
      `/api/deal-sets?${q.toString()}`,
      undefined,
      null,
      key,
    );
  },
  /** The admin: every logged deal of one set, in order. */
  dealSet: (key: string, match: string, set: number) =>
    call<DealSummary[]>(
      'GET',
      `/api/deal-sets/${encodeURIComponent(match)}/${set}`,
      undefined,
      null,
      key,
    ),
  /** The admin: one whole logged deal. */
  deal: (ref: DealRef, key: string | null) =>
    call<LoggedDeal>(
      'GET',
      `/api/deals/${encodeURIComponent(ref.match)}/${ref.number}`,
      undefined,
      null,
      key,
    ),
  /** Flag the current deal to look at later (on), or unflag it. */
  flag: (id: string, on: boolean, token: string | null) =>
    call('POST', `/api/tables/${id}/flag`, {on}, token),
  /** The admin changes site settings (only those given). */
  changeSettings: (key: string, settings: Partial<SiteSettings>) =>
    call<SiteSettings>('PUT', '/api/admin/settings', settings, null, key),
  register: (username: string, password: string) =>
    call<Account>('POST', '/api/accounts', {username, password}),
  login: (username: string, password: string) =>
    call<Account>('POST', '/api/login', {username, password}),
  /** Checks a device key (ApiError 401 when the server no longer knows it). */
  me: (key: string) => call<{username: string}>('GET', '/api/me', undefined, null, key),
  logout: (key: string) => call('POST', '/api/logout', {}, null, key),
  downloadDatabase,
  uploadDatabase,
  /** The admin: every account, by name. */
  users: (key: string) =>
    call<Array<{username: string; created: string}>>('GET', '/api/admin/users', undefined, null, key),
  /** The admin: a new random password for an account (its devices are logged out). */
  resetPassword: (key: string, username: string) =>
    call<{username: string; password: string}>(
      'POST',
      `/api/admin/users/${encodeURIComponent(username)}/password`,
      {},
      null,
      key,
    ),
  /** The admin: close any table (for everyone at it). */
  closeTableAsAdmin: (key: string, id: string) =>
    call('DELETE', `/api/admin/tables/${encodeURIComponent(id)}`, undefined, null, key),
  create: (name: string, who: Sitter, seat: number, lang: Lang, pro: boolean) => {
    const s = sitter(who);
    return call<{id: string; token: string}>(
      'POST',
      '/api/tables',
      {...s.body, name, seat, lang, pro},
      null,
      s.key,
    );
  },
  sit: (id: string, seat: number, who: Sitter) => {
    const s = sitter(who);
    return call<{token: string}>('POST', `/api/tables/${id}/seats/${seat}`, s.body, null, s.key);
  },
  setBot: (id: string, seat: number, bot: string, token: string | null) =>
    call('PUT', `/api/tables/${id}/seats/${seat}/bot`, {bot}, token),
  emptySeat: (id: string, seat: number, token: string | null) =>
    call('DELETE', `/api/tables/${id}/seats/${seat}`, undefined, token),
  start: (id: string, token: string | null) =>
    call('POST', `/api/tables/${id}/start`, {}, token),
  act: (id: string, action: number, token: string | null) =>
    call('POST', `/api/tables/${id}/actions`, {action}, token),
  /** Resign (docs/cardthrowup.md). */
  throwCards: (id: string, kind: ThrowKind, token: string | null) =>
    call('POST', `/api/tables/${id}/throw`, {kind}, token),
  /** Show the hand to the two opponents (docs/cardthrowup.md). */
  show: (id: string, token: string | null) =>
    call('POST', `/api/tables/${id}/show`, {}, token),
  /** Between deals: hold the next deal back (on) or let it come (off). */
  wait: (id: string, on: boolean, token: string | null) =>
    call('POST', `/api/tables/${id}/wait`, {on}, token),
  close: (id: string, token: string | null) =>
    call('DELETE', `/api/tables/${id}`, undefined, token),
  /** A voice message to the table (seated players only). */
  chatAudio,
};
