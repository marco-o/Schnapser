// The lobby: the language, your nickname, the tables (refreshed every few
// seconds), a form to start a table, and a free seat to take at any table.
// The lobby shows the language picked here (Italian until one is picked); a
// table started here keeps that language for everyone at it.

import {type JSX, useEffect, useState} from 'react';

import {storedLang, storeLang} from '../i18n/lang.tsx';
import {
  type Key,
  type Lang,
  LANG_NAMES,
  LANGS,
  type Params,
  serverError,
  STRINGS,
  t,
} from '../i18n/strings.ts';

import {
  type Account,
  accounts,
  api,
  ApiError,
  forgetAccount,
  isAdmin,
  nickname,
  type PairStanding,
  player,
  setNickname,
  setPlayer,
  setToken,
  type Sitter,
  type TableSummary,
  tokenOf,
} from '../net/api.ts';
import {SEAT_NUMBERS, pairNames, phaseLabel, seatChoice} from '../table/labels.ts';
import {AccountCard} from './account.tsx';
import {DealsCard} from './deals.tsx';
import {RatingsCard} from './ratings.tsx';

export function Lobby({go}: {readonly go: (path: string) => void}): JSX.Element {
  const [name, setName] = useState(nickname());
  const [who, setWho] = useState<Account | null | undefined>(player);
  const [tables, setTables] = useState<TableSummary[] | null>(null);
  const [standings, setStandings] = useState<PairStanding[] | null>(null);
  const [showRatings, setShowRatings] = useState(true);
  const [tableName, setTableName] = useState('');
  const [seat, setSeat] = useState(0);
  const [error, setError] = useState('');
  const [lang, setLang] = useState<Lang>(storedLang());
  const tr = (key: Key, params?: Params) => t(lang, key, params);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const pickLang = (l: Lang) => {
    setLang(l);
    storeLang(l);
  };

  useEffect(() => {
    let stopped = false;
    const load = () => {
      api
        .tables()
        .then(t => {
          if (!stopped) setTables(t);
        })
        .catch(() => {
          if (!stopped) setError('serverUnreachable');
        });
      api
        .ratings(who?.key)
        .then(r => {
          if (!stopped) setStandings(r);
        })
        .catch(() => {});
      api
        .settings()
        .then(s => {
          if (!stopped) setShowRatings(s.showRatings);
        })
        .catch(() => {});
    };
    load();
    const timer = window.setInterval(load, 3000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [who]);

  /** The admin hides or shows the ratings to players. */
  const changeShowRatings = (show: boolean) =>
    run(async () => {
      if (!who) return;
      setShowRatings((await api.changeSettings(who.key, {showRatings: show})).showRatings);
    });
  const admin = who ? isAdmin(who.username) : false;

  const choose = (w: Account | null | undefined) => {
    setPlayer(w);
    setWho(w);
  };

  /** Who sits down: the confirmed account, else the guest's nickname. */
  const sitter = (): Sitter | null => {
    if (who) return {account: who};
    if (who === undefined && accounts().length > 0) {
      setError('chooseWhoFirst');
      return null;
    }
    const n = name.trim();
    if (!n) {
      setError('enterNicknameFirst');
      return null;
    }
    setNickname(n);
    return {nickname: n};
  };

  const run = (job: () => Promise<void>) => {
    setError('');
    job().catch((e: unknown) => {
      // The server forgot this device's key: forget it here too.
      if (e instanceof ApiError && e.status === 401 && who) {
        forgetAccount(who.username);
        choose(undefined);
      }
      setError(e instanceof ApiError ? serverError(lang, e.message) : String(e));
    });
  };

  /** Starts a table; `pro` ("Open table +") hides the deal's score there. */
  const create = (pro: boolean) =>
    run(async () => {
      const s = sitter();
      if (s === null) return;
      const player = 'account' in s ? s.account.username : s.nickname;
      const title = tableName.trim() || tr('defaultTableName', {player});
      const {id, token} = await api.create(title, s, seat, lang, pro);
      setToken(id, token);
      go(`/table/${id}`);
    });

  const sit = (table: TableSummary, n: number) =>
    run(async () => {
      const s = sitter();
      if (s === null) return;
      const {token} = await api.sit(table.id, n, s);
      setToken(table.id, token);
      go(`/table/${table.id}`);
    });

  /** The admin closes a table (one left open forever, say), after asking. */
  const closeAsAdmin = (table: TableSummary) =>
    run(async () => {
      if (!who || !window.confirm(tr('adminCloseTableConfirm', {name: table.name}))) return;
      await api.closeTableAsAdmin(who.key, table.id);
      setTables(ts => (ts ? ts.filter(x => x.id !== table.id) : ts));
    });

  return (
    <main className="site-page">
      <p className="site-version" title="git describe --tags">
        {__APP_VERSION__}
      </p>
      <h1 className="site-title">
        {tr('siteTitle')}
      </h1>
      <section className="site-card">
        <label className="site-field">
          <span>{tr('tableLanguage')}</span>
          <select value={lang} onChange={e => pickLang(e.target.value as Lang)}>
            {LANGS.map(l => (
              <option key={l} value={l}>
                {LANG_NAMES[l]}
              </option>
            ))}
          </select>
        </label>
      </section>
      <AccountCard
        tr={tr}
        who={who}
        choose={choose}
        nick={name}
        setNick={(n, done) => {
          setName(n);
          if (done && n.trim()) setNickname(n.trim());
        }}
        run={run}
        showRatings={showRatings}
        changeShowRatings={changeShowRatings}
      />

      <section className="site-card">
        <h2>{tr('startATable')}</h2>
        <div className="site-row">
          <label className="site-field">
            <span>{tr('tableName')}</span>
            <input
              value={tableName}
              maxLength={20}
              onChange={e => setTableName(e.target.value)}
              placeholder={tr('tableNameExample')}
            />
          </label>
          <label className="site-field">
            <span>{tr('yourSeat')}</span>
            <select value={seat} onChange={e => setSeat(Number(e.target.value))}>
              {SEAT_NUMBERS.map(i => (
                <option key={i} value={i}>
                  {seatChoice(lang, i)}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="button" onClick={() => create(false)}>
            {tr('startTable')}
          </button>
          <button
            type="button"
            className="button"
            title={tr('proHint')}
            onClick={() => create(true)}
          >
            {tr('startTablePro')}
          </button>
        </div>
      </section>

      {error && (
        <p className="site-error" role="alert">
          {/* Our own messages are keys; the server's arrive translated. */}
          {Object.hasOwn(STRINGS, error) ? tr(error as Key) : error}
        </p>
      )}

      <section className="site-card">
        <h2>{tr('tables')}</h2>
        {tables === null ? (
          <p>{tr('loading')}</p>
        ) : tables.length === 0 ? (
          <p>{tr('noTablesStartOne')}</p>
        ) : (
          <ul className="site-tables">
            {tables.map(t => {
              const mine = tokenOf(t.id) !== null;
              return (
                <li key={t.id} className="site-table">
                  <div className="site-table__head">
                    <strong>{t.name}</strong>
                    <span className="site-badge">{phaseLabel(lang, t.phase)}</span>
                    <span className="site-badge" title={tr('tableLanguage')}>
                      {LANG_NAMES[t.lang] ?? t.lang}
                    </span>
                    {t.pro && (
                      <span className="site-badge" title={tr('proHint')}>
                        {tr('proBadge')}
                      </span>
                    )}
                    {t.need && t.sets && (
                      <span className="site-muted">
                        {pairNames(lang, 0, t.seats)} {t.need[0]} ({setsText(lang, t.sets[0])}) ·{' '}
                        {pairNames(lang, 1, t.seats)} {t.need[1]} ({setsText(lang, t.sets[1])})
                      </span>
                    )}
                  </div>
                  <ol className="site-table__seats">
                    {t.seats.map((s, i) => (
                      <li key={i}>
                        <span className="site-muted">{tr('seatN', {n: i + 1})}:</span>{' '}
                        {s.kind === 'empty' ? (
                          <button
                            type="button"
                            className="button button--small"
                            onClick={() => sit(t, i)}
                          >
                            {tr('sitHere')}
                          </button>
                        ) : (
                          <span>
                            {s.name}
                            {s.kind === 'bot' ? tr('botSuffix') : ''}
                            {s.kind === 'human' && !s.online ? tr('offlineSuffix') : ''}
                          </span>
                        )}
                      </li>
                    ))}
                  </ol>
                  {t.ratings && t.ratings[0] !== null && t.ratings[1] !== null && (
                    <p className="site-muted site-table__ratings">
                      {tr('ratingsLine', {
                        a: `${pairNames(lang, 0, t.seats)} ${t.ratings[0]}`,
                        b: `${pairNames(lang, 1, t.seats)} ${t.ratings[1]}`,
                      })}
                    </p>
                  )}
                  <button
                    type="button"
                    className="button button--small"
                    onClick={() => go(`/table/${t.id}`)}
                  >
                    {mine ? tr('backToMySeat') : tr('watch')}
                  </button>
                  {admin && (
                    <button
                      type="button"
                      className="button button--small"
                      onClick={() => go(`/watch/${t.id}`)}
                    >
                      {tr('adminAllCards')}
                    </button>
                  )}
                  {admin && (
                    <button
                      type="button"
                      className="button button--small"
                      onClick={() => closeAsAdmin(t)}
                    >
                      {tr('closeTable')}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {admin && who && <DealsCard lang={lang} tr={tr} adminKey={who.key} go={go} />}

      {/* Hidden by the admin: gone for players; the admin still sees it. */}
      {(showRatings || admin) && (
        <RatingsCard
          lang={lang}
          tr={tr}
          standings={standings}
          me={who ? who.username : null}
          hidden={!showRatings}
        />
      )}
    </main>
  );
}

/** "2 sets", in `lang`. */
function setsText(lang: Lang, n: number | undefined): string {
  return n === 1 ? t(lang, 'setsCountOne') : t(lang, 'setsCount', {n: n ?? 0});
}
