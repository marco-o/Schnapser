// The admin's deal log in the lobby, by set: the newest sets, 50 at a time
// with buttons for older and newer ones, all of them or only those with a
// flagged deal (⚑). Clicking a set shows its deals in a second table at its
// right (below on a narrow screen); each deal opens its page
// (/deal/<match>/<number>). The server groups the deals (db.Db.set_list), so
// a set is never split across two pages.

import {type JSX, useEffect, useState} from 'react';

import type {Key, Lang, Params} from '../i18n/strings.ts';
import {api, dealPath, type DealSetSummary, type DealSummary} from '../net/api.ts';
import {contractText} from '../table/labels.ts';

/** Sets per page. */
const PAGE = 50;

/** The view kept for this tab, so coming back from a deal page shows the
 *  same page and set. */
const VIEW_KEY = 'schnaps.dealLog';
interface View {
  readonly flagged: boolean;
  readonly offset: number;
  readonly chosen: DealSetSummary | null;
}

function loadView(): View {
  try {
    const v = JSON.parse(sessionStorage.getItem(VIEW_KEY) ?? 'null') as View | null;
    if (v && typeof v.offset === 'number') return v;
  } catch {
    // A damaged entry: start afresh.
  }
  return {flagged: false, offset: 0, chosen: null};
}

const setKey = (s: {readonly match: string; readonly set_number: number}) =>
  `${s.match}/${s.set_number}`;

export function DealsCard({
  lang,
  tr,
  adminKey,
  go,
}: {
  readonly lang: Lang;
  readonly tr: (key: Key, params?: Params) => string;
  /** The admin's device key. */
  readonly adminKey: string;
  readonly go: (path: string) => void;
}): JSX.Element {
  const [flagged, setFlagged] = useState(() => loadView().flagged);
  const [offset, setOffset] = useState(() => loadView().offset);
  const [page, setPage] = useState<{sets: DealSetSummary[]; more: boolean} | null>(null);
  const [chosen, setChosen] = useState<DealSetSummary | null>(() => loadView().chosen);
  useEffect(() => {
    sessionStorage.setItem(VIEW_KEY, JSON.stringify({flagged, offset, chosen}));
  }, [flagged, offset, chosen]);
  const [deals, setDeals] = useState<DealSummary[] | null>(null);

  useEffect(() => {
    let stopped = false;
    setPage(null);
    api
      .dealSets(adminKey, flagged, offset, PAGE)
      .then(p => {
        if (!stopped) setPage(p);
      })
      .catch(() => {
        if (!stopped) setPage({sets: [], more: false});
      });
    return () => {
      stopped = true;
    };
  }, [adminKey, flagged, offset]);

  useEffect(() => {
    if (chosen === null) return;
    let stopped = false;
    setDeals(null);
    api
      .dealSet(adminKey, chosen.match, chosen.set_number)
      .then(d => {
        if (!stopped) setDeals(d);
      })
      .catch(() => {
        if (!stopped) setDeals([]);
      });
    return () => {
      stopped = true;
    };
  }, [adminKey, chosen]);

  const sets = page?.sets ?? [];
  const pair = (players: readonly string[], p: number) =>
    tr('pairOf', {a: players[p] ?? '?', b: players[p + 2] ?? '?'});
  const when = (iso: string) =>
    new Date(iso).toLocaleString(lang, {dateStyle: 'short', timeStyle: 'short'});
  const pager = (
    <div className="site-row">
      <button
        type="button"
        className="button button--small"
        disabled={offset === 0}
        onClick={() => setOffset(o => Math.max(0, o - PAGE))}
      >
        {tr('newerDeals')}
      </button>
      {sets.length > 0 && (
        <span className="site-muted">
          {tr('dealsRange', {from: offset + 1, to: offset + sets.length})}
        </span>
      )}
      <button
        type="button"
        className="button button--small"
        disabled={!page?.more}
        onClick={() => setOffset(o => o + PAGE)}
      >
        {tr('olderDeals')}
      </button>
    </div>
  );

  return (
    <section className="site-card site-deallog" aria-label={tr('dealLog')}>
      <h2>{tr('dealLog')}</h2>
      <label className="site-check">
        <input
          type="checkbox"
          checked={flagged}
          onChange={e => {
            setFlagged(e.target.checked);
            setOffset(0);
          }}
        />{' '}
        {tr('onlyFlaggedSets')}
      </label>
      {page === null ? (
        <p>{tr('loading')}</p>
      ) : sets.length === 0 ? (
        <p className="site-muted">{tr(flagged ? 'noFlaggedSets' : 'noSets')}</p>
      ) : (
        <>
          {pager}
          <div className="site-deallog__split">
            <table className="site-sheet site-deallog__sets">
              <tbody>
                {sets.map(s => {
                  const selected = chosen !== null && setKey(chosen) === setKey(s);
                  return (
                    <tr
                      key={setKey(s)}
                      className="site-deallog__set"
                      data-selected={selected ? 'true' : undefined}
                      tabIndex={0}
                      aria-selected={selected}
                      onClick={() => setChosen(s)}
                      onKeyDown={e => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setChosen(s);
                        }
                      }}
                    >
                      <td>{when(s.last)}</td>
                      <td>
                        <strong>{s.table ?? '?'}</strong> · {tr('setLine', {n: s.set_number})}
                        <br />
                        <span className="site-muted">
                          {pair(s.players, 0)} {s.need[0] ?? '?'} · {pair(s.players, 1)}{' '}
                          {s.need[1] ?? '?'}
                        </span>
                      </td>
                      <td className="site-muted">
                        {s.winner === null
                          ? tr('setUnfinished')
                          : tr('setWonBy', {pair: pair(s.players, s.winner)})}
                        <br />
                        {s.deals === 1 ? tr('setDealsCountOne') : tr('setDealsCount', {n: s.deals})}
                      </td>
                      <td>{s.flagged > 0 ? '⚑' : ''}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="site-deallog__deals">
              {chosen === null ? (
                <p className="site-muted">{tr('chooseASet')}</p>
              ) : deals === null ? (
                <p>{tr('loading')}</p>
              ) : (
                <>
                  <h3>
                    {chosen.table ?? '?'} · {tr('setLine', {n: chosen.set_number})}
                  </h3>
                  <table className="site-sheet">
                    <thead>
                      <tr>
                        <th>{tr('colNumber')}</th>
                        <th>{tr('colContract')}</th>
                        <th>{tr('colWonBy')}</th>
                        <th>{pair(chosen.players, 0)}</th>
                        <th>{pair(chosen.players, 1)}</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {deals.map(d => (
                        <tr key={`${d.match}/${d.number}`}>
                          <td>
                            <a
                              href={dealPath(d)}
                              onClick={e => {
                                e.preventDefault();
                                go(dealPath(d));
                              }}
                            >
                              {d.number}
                            </a>
                          </td>
                          <td>
                            {contractText(lang, d.contract, d.flecks)}
                            {d.declarer !== null
                              ? tr('byDeclarer', {name: d.players[d.declarer] ?? '?'})
                              : ''}
                          </td>
                          <td>
                            {pair(d.players, d.winner)} +{d.points}
                          </td>
                          <td>{d.need_after?.[0] ?? ''}</td>
                          <td>{d.need_after?.[1] ?? ''}</td>
                          <td>{d.flagged.length > 0 ? '⚑' : ''}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </div>
          </div>
          {pager}
        </>
      )}
    </section>
  );
}
