// The admin's deal log in the lobby: the newest deals, 50 at a time with
// buttons for older and newer ones, all of them or only those flagged at a
// table (⚑). Each opens its deal page (/deal/<match>/<number>).

import {type JSX, useEffect, useState} from 'react';

import type {Key, Lang, Params} from '../i18n/strings.ts';
import {api, dealPath, type DealSummary} from '../net/api.ts';
import {contractText} from '../table/labels.ts';

/** Deals per page. */
const PAGE = 50;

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
  const [flagged, setFlagged] = useState(false);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{deals: DealSummary[]; more: boolean} | null>(null);
  useEffect(() => {
    let stopped = false;
    setPage(null);
    api
      .deals(adminKey, flagged, offset, PAGE)
      .then(p => {
        if (!stopped) setPage(p);
      })
      .catch(() => {
        if (!stopped) setPage({deals: [], more: false});
      });
    return () => {
      stopped = true;
    };
  }, [adminKey, flagged, offset]);

  const pair = (d: DealSummary, p: number) =>
    tr('pairOf', {a: d.players[p] ?? '?', b: d.players[p + 2] ?? '?'});
  const deals = page?.deals ?? [];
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
      {deals.length > 0 && (
        <span className="site-muted">
          {tr('dealsRange', {from: offset + 1, to: offset + deals.length})}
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
    <section className="site-card" aria-label={tr('dealLog')}>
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
        {tr('onlyFlagged')}
      </label>
      {page === null ? (
        <p>{tr('loading')}</p>
      ) : deals.length === 0 ? (
        <p className="site-muted">{tr(flagged ? 'noFlaggedDeals' : 'noDeals')}</p>
      ) : (
        <>
          {pager}
          <table className="site-sheet site-deals">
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
                      {new Date(d.time).toLocaleString(lang, {
                        dateStyle: 'short',
                        timeStyle: 'short',
                      })}
                    </a>
                  </td>
                  <td>
                    {d.table} · {tr('dealShort', {set: d.set_number, n: d.number})}
                  </td>
                  <td>
                    {contractText(lang, d.contract, d.flecks)}
                    {d.declarer !== null
                      ? tr('byDeclarer', {name: d.players[d.declarer] ?? '?'})
                      : ''}
                  </td>
                  <td>
                    {pair(d, d.winner)} +{d.points}
                  </td>
                  <td>{d.flagged.length > 0 ? '⚑' : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {pager}
        </>
      )}
    </section>
  );
}
