// One deal as the deal log has it (/deal/<match>/<number>; GET
// /api/deals/<match>/<number>; server db.py, deals): the result, the hands
// as dealt, the trump and every bid with the chances behind it (the success
// chance of each call the bidder could make, the Fleck button's chance, a
// bot's expected points per bid), and the tricks one by one with who took
// them. It shows in the lobby's language. Only for the admin.

import {type JSX, useEffect, useState} from 'react';

import type {Rank, Suit} from '../gui/cards/card.ts';
import {LangContext, storedLang} from '../i18n/lang.tsx';
import {
  bidText,
  botLabel,
  cardName,
  type Key,
  type Lang,
  type Params,
  serverError,
  suitName,
  t,
} from '../i18n/strings.ts';
import {
  accounts,
  api,
  ApiError,
  type DealRef,
  type LoggedDeal,
  type LoggedMove,
  isAdmin,
  player,
} from '../net/api.ts';
import {contractText} from '../table/labels.ts';

/** The admin's key: this tab's account, else the admin account remembered
 *  on this device (a deal opened in a new tab from the table has no tab
 *  account yet). */
function adminKey(): string | null {
  const who = player();
  if (who && isAdmin(who.username)) return who.key;
  return accounts().find(a => isAdmin(a.username))?.key ?? null;
}

/** Card points: As 11, Zehn 10, König 4, Ober 3, Unter 2. */
const CARD_POINTS: Readonly<Record<string, number>> = {A: 11, T: 10, K: 4, Q: 3, J: 2};
const SUIT_ORDER = 'hdsc';
const RANK_ORDER = 'ATKQJ';
const TRUMP_SUITS: Readonly<Record<string, Suit>> = {Herz: 'h', Caro: 'd', Pik: 's', Kreuz: 'c'};
/** The bots by catalog name (server rating.BOT_LABELS). */
const BOT_LABELS: Readonly<Record<string, string>> = {
  basic: 'Bologna',
  large: 'Firenze',
  '2a': 'Verona',
  napoli: 'Napoli',
};

export function DealPage({
  dealRef,
  go,
}: {
  readonly dealRef: DealRef;
  readonly go: (path: string) => void;
}): JSX.Element {
  const [deal, setDeal] = useState<LoggedDeal | null>(null);
  const [error, setError] = useState('');
  const lang = storedLang();
  const tr = (key: Key, params?: Params) => t(lang, key, params);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    let stopped = false;
    api
      .deal(dealRef, adminKey())
      .then(d => {
        if (!stopped) setDeal(d);
      })
      .catch((e: unknown) => {
        if (stopped) return;
        if (e instanceof ApiError && e.status === 404) setError(t(lang, 'dealNotFound'));
        else if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
          setError(t(lang, 'dealsAdminOnly'));
        }
        else setError(e instanceof ApiError ? serverError(lang, e.message) : String(e));
      });
    return () => {
      stopped = true;
    };
  }, [dealRef.match, dealRef.number, lang]);

  const back = (
    <button type="button" className="button button--small" onClick={() => go('/')}>
      {tr('lobbyLink')}
    </button>
  );
  if (deal === null) {
    return (
      <main className="site-page">
        <header className="site-header">{back}</header>
        <p>{error || tr('loading')}</p>
      </main>
    );
  }

  const name = (seat: number | null | undefined) =>
    seat === null || seat === undefined ? '—' : (deal.players[seat]?.name ?? '?');
  const who = (seat: number) => {
    const p = deal.players[seat];
    if (p?.kind === 'bot' && p.bot) {
      const label = botLabel(lang, BOT_LABELS[p.bot] ?? p.bot);
      return `${p.name} (${tr('botNamed', {label})})`;
    }
    return name(seat);
  };
  const pair = (p: number) => tr('pairOf', {a: name(p), b: name(p + 2)});
  const trump = deal.trump ? TRUMP_SUITS[deal.trump] : undefined;
  const lomt = deal.contract === 'Lomt';
  const bids = deal.moves.filter(m => !m.text.startsWith('Play ') && !m.text.startsWith('Declare '));
  const flagged = deal.flagged ?? [];

  return (
    <LangContext.Provider value={lang}>
      <main className="site-page site-deal">
        <header className="site-header">
          {back}
          <h1>
            {tr('dealTitle', {table: deal.table, set: deal.set_number, n: deal.number})}
          </h1>
          {flagged.length > 0 && (
            <span className="site-badge site-badge--warn">
              {tr('dealFlaggedBy', {names: flagged.map(s => name(s)).join(', ')})}
            </span>
          )}
        </header>

        <section className="site-card" aria-label={tr('dealResult')}>
          <p className="site-muted">{new Date(deal.time).toLocaleString(lang)}</p>
          <p>
            <strong>
              {tr(deal.points === 1 ? 'winPoint' : 'winPoints', {
                pair: pair(deal.winner),
                n: deal.points,
              })}
            </strong>{' '}
            · {contractText(lang, deal.contract, deal.flecks)}
            {deal.declarer !== null ? tr('byDeclarer', {name: name(deal.declarer)}) : ''}
            {trump ? ` · ${tr('trumpSuit', {suit: suitName(lang, trump)})}` : ''}
          </p>
          {deal.needBefore && (
            <p className="site-muted" title={tr('dealSetChanceBeforeHint')}>
              {tr('dealSetChanceBefore', {
                a: pair(0),
                p: percent(setWin(deal.needBefore[0] ?? 31, deal.needBefore[1] ?? 31)),
                b: pair(1),
                q: percent(setWin(deal.needBefore[1] ?? 31, deal.needBefore[0] ?? 31)),
              })}
            </p>
          )}
          {deal.needBefore && (
            <p className="site-muted">
              {tr('dealNeedBefore', {
                a: pair(0),
                x: deal.needBefore[0] ?? 0,
                b: pair(1),
                y: deal.needBefore[1] ?? 0,
              })}{' '}
              · {tr('toGo')} {deal.need_after[0]} / {deal.need_after[1]}
            </p>
          )}
          {deal.throw && <p className="site-muted">{`${name(deal.throw.seat)}: ${deal.throw.text}`}</p>}
          {(deal.shown ?? []).map(seat => (
            <p key={seat} className="site-muted">
              {tr('dealShowedHand', {name: name(seat)})}
            </p>
          ))}
        </section>

        <section className="site-card" aria-label={tr('dealHands')}>
          <h2>{tr('dealHands')}</h2>
          <ul className="site-deal__hands">
            {deal.hands.map((hand, seat) => (
              <li key={seat}>
                <span className="site-deal__who">
                  {who(seat)}
                  {seat === deal.dealer ? ` (${tr('dealDealer')})` : ''}
                </span>
                <span className="site-deal__cards">
                  {sortHand(hand).map(c => (
                    <CardImage key={c} code={c} lang={lang} trump={!lomt && trump === c[1]} />
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="site-card" aria-label={tr('dealBidding')}>
          <h2>{tr('dealBidding')}</h2>
          <table className="site-sheet site-deal__bids">
            <thead>
              <tr>
                <th>{tr('colNumber')}</th>
                <th />
                <th>{tr('dealBidChose')}</th>
                <th>{tr('dealBidChances')}</th>
                <th>{tr('dealBidValues')}</th>
              </tr>
            </thead>
            <tbody>
              {bids.map((m, i) => (
                <BidRow key={i} n={i + 1} move={m} who={name(m.seat)} lang={lang} />
              ))}
            </tbody>
          </table>
        </section>

        <section className="site-card" aria-label={tr('dealTricks')}>
          <h2>{tr('dealTricks')}</h2>
          <Tricks deal={deal} lang={lang} name={name} />
        </section>
      </main>
    </LangContext.Provider>
  );
}

function BidRow({
  n,
  move: m,
  who,
  lang,
}: {
  readonly n: number;
  readonly move: LoggedMove;
  readonly who: string;
  readonly lang: Lang;
}): JSX.Element {
  const tr = (key: Key, params?: Params) => t(lang, key, params);
  const chances = Object.entries(m.chances ?? {});
  const values = Object.entries(m.why?.values ?? {});
  // The set-winning chances are those of the bot's pair: shown as is.
  return (
    <tr>
      <td>{n}</td>
      <td>{who}</td>
      <td>
        <strong>{bidLine(lang, m.text)}</strong>
      </td>
      <td>
        {chances.map(([call, p]) => (
          <span key={call} className="site-deal__odd" data-chosen={call === m.text ? 'true' : undefined}>
            {bidText(lang, call)}{' '}
            {p === null ? <span title={tr('dealNoChance')}>–</span> : percent(p)}
          </span>
        ))}
        {m.fleckChance !== undefined && (
          <span className="site-deal__odd" data-chosen={m.text === 'Fleck' ? 'true' : undefined}>
            {tr('dealFleckChance', {p: percent(m.fleckChance)})}
          </span>
        )}
      </td>
      <td>
        {values.map(([bid, v]) => {
          const success = m.why?.success?.[bid];
          const win = m.why?.win?.[bid];
          return (
            <span
              key={bid}
              className="site-deal__bot"
              data-chosen={bid === m.text ? 'true' : undefined}
            >
              <span className="site-deal__bid">{bidText(lang, bid)}</span>
              <span>
                {v >= 0 ? '+' : '−'}
                {Math.abs(v).toFixed(2)}
              </span>
              <span title={tr('dealContractChanceHint')}>
                {success === undefined ? '' : percent(success)}
              </span>
              <span title={tr('dealSetChanceHint')}>
                {win === undefined ? '' : tr('dealSetChance', {p: percent(win)})}
              </span>
            </span>
          );
        })}
      </td>
    </tr>
  );
}

function Tricks({
  deal,
  lang,
  name,
}: {
  readonly deal: LoggedDeal;
  readonly lang: Lang;
  readonly name: (seat: number) => string;
}): JSX.Element {
  const tr = (key: Key, params?: Params) => t(lang, key, params);
  if (deal.tricks === undefined) {
    // An older entry: the plays in order, four to a trick, no winners.
    const plays = deal.moves.filter(m => m.text.startsWith('Play ') || m.text.startsWith('Declare '));
    return (
      <>
        <p className="site-muted">{tr('dealNoTricksLogged')}</p>
        <ol>
          {plays.map((m, i) => (
            <li key={i}>
              {name(m.seat)}: {m.text}
            </li>
          ))}
        </ol>
      </>
    );
  }
  if (deal.tricks.length === 0) return <p className="site-muted">{tr('dealNoPlay')}</p>;
  return (
    <ol className="site-deal__tricks">
      {deal.tricks.map((trick, i) => {
        const declared = (deal.declarations ?? []).find(x => x.trick === i);
        const pts = trick.cards.reduce((sum, c) => sum + (CARD_POINTS[c.card[0] ?? ''] ?? 0), 0);
        return (
          <li key={i} className="site-deal__trick">
            <span className="site-deal__who">{tr('dealTrickN', {n: i + 1})}</span>
            <span className="site-deal__cards">
              {trick.cards.map(c => (
                <span
                  key={c.card}
                  className="site-deal__play"
                  data-winner={trick.winner === c.seat ? 'true' : undefined}
                >
                  <CardImage code={c.card} lang={lang} />
                  <span className="site-deal__player">{name(c.seat)}</span>
                </span>
              ))}
            </span>
            <span className="site-muted">
              {trick.winner === null
                ? tr('dealTrickUnfinished')
                : tr('dealTrickTaken', {name: name(trick.winner), pts})}
              {declared
                ? ` · ${tr('dealDeclared', {name: name(declared.seat), points: declared.points})}`
                : ''}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/**
 * The chance a pair needing `a` points wins the set against one needing
 * `b`: p(a, b) = 1 / (1 + exp(-k (b - a) / (a + b)^g)), the function the
 * bots bid with (server game/bidding.py, set_win_smooth, SET_WIN_K and
 * SET_WIN_G, fitted to 621 sets played on the site). Keep them the same.
 */
const SET_WIN_K = 0.42;
const SET_WIN_G = 0.32;
function setWin(a: number, b: number): number {
  if (a <= 0) return b <= 0 ? 0.5 : 1;
  if (b <= 0) return 0;
  return 1 / (1 + Math.exp((-SET_WIN_K * (b - a)) / Math.pow(a + b, SET_WIN_G)));
}

/** 0.43 -> "43%". */
function percent(p: number): string {
  return `${Math.round(p * 100)}%`;
}

/** A bid as logged ("Trump: Herz", "Pass", "Lomt"), in `lang`. */
function bidLine(lang: Lang, text: string): string {
  if (text.startsWith('Trump: ')) {
    const suit = TRUMP_SUITS[text.slice('Trump: '.length)];
    if (suit) return t(lang, 'trumpChoice', {suit: suitName(lang, suit)});
  }
  return bidText(lang, text);
}

/** A hand by suit (Herz, Caro, Pik, Kreuz), best card first. */
function sortHand(hand: readonly string[]): string[] {
  const key = (c: string) => SUIT_ORDER.indexOf(c[1] ?? '') * 10 + RANK_ORDER.indexOf(c[0] ?? '');
  return [...hand].sort((a, b) => key(a) - key(b));
}

function CardImage({
  code,
  lang,
  trump = false,
}: {
  readonly code: string;
  readonly lang: Lang;
  readonly trump?: boolean;
}): JSX.Element {
  const label = cardName(lang, (code[0] ?? 'A') as Rank, (code[1] ?? 'h') as Suit);
  return (
    <img
      className="site-deal__card"
      data-trump={trump ? 'true' : undefined}
      src={`/cards/${code}.svg`}
      alt={label}
      title={label}
      width={48}
      height={74}
      loading="lazy"
    />
  );
}
