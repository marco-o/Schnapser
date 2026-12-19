// The lobby's way back to a deal: the deals flagged at a table (⚑), and the
// player's own recent deals (by the account's name, or the guest's
// nickname). Each opens its deal page (/deal/<match>/<number>).

import {type JSX, useEffect, useState} from 'react';

import type {Key, Lang, Params} from '../i18n/strings.ts';
import {api, dealPath, type DealSummary} from '../net/api.ts';
import {contractText} from '../table/labels.ts';

export function DealsCard({
  lang,
  tr,
  me,
  go,
}: {
  readonly lang: Lang;
  readonly tr: (key: Key, params?: Params) => string;
  /** The account's or the guest's name in this tab, or "" for none. */
  readonly me: string;
  readonly go: (path: string) => void;
}): JSX.Element {
  const [mine, setMine] = useState(false);
  const [deals, setDeals] = useState<DealSummary[] | null>(null);
  const showMine = mine && me !== '';
  useEffect(() => {
    let stopped = false;
    setDeals(null);
    api
      .deals(showMine ? {player: me} : {flagged: true})
      .then(d => {
        if (!stopped) setDeals(d);
      })
      .catch(() => {
        if (!stopped) setDeals([]);
      });
    return () => {
      stopped = true;
    };
  }, [showMine, me]);

  const pair = (d: DealSummary, p: number) =>
    tr('pairOf', {a: d.players[p] ?? '?', b: d.players[p + 2] ?? '?'});
  return (
    <section className="site-card" aria-label={tr('flaggedDeals')}>
      <h2>{tr(showMine ? 'myRecentDeals' : 'flaggedDeals')}</h2>
      {me !== '' && (
        <div className="site-row">
          <button
            type="button"
            className="button button--small"
            aria-pressed={!showMine}
            onClick={() => setMine(false)}
          >
            {tr('flaggedDeals')}
          </button>
          <button
            type="button"
            className="button button--small"
            aria-pressed={showMine}
            onClick={() => setMine(true)}
          >
            {tr('myRecentDeals')}
          </button>
        </div>
      )}
      {deals === null ? (
        <p>{tr('loading')}</p>
      ) : deals.length === 0 ? (
        <p className="site-muted">{tr(showMine ? 'noDeals' : 'noFlaggedDeals')}</p>
      ) : (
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
                    {new Date(d.time).toLocaleString(lang, {dateStyle: 'short', timeStyle: 'short'})}
                  </a>
                </td>
                <td>
                  {d.table} · {tr('dealShort', {set: d.set_number, n: d.number})}
                </td>
                <td>
                  {contractText(lang, d.contract, d.flecks)}
                  {d.declarer !== null ? tr('byDeclarer', {name: d.players[d.declarer] ?? '?'}) : ''}
                </td>
                <td>
                  {pair(d, d.winner)} +{d.points}
                </td>
                <td>{d.flagged.length > 0 ? '⚑' : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
