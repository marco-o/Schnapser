// Copyright 2026 DeepMind Technologies Limited
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//      http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// The schnaps renderer: a four-seat table laid out as a bridge table, the
// bottom seat's partner across, play running clockwise (bottom, left, top,
// right), the trick in the middle and the contract and score in a corner.
//
// Copied for schnaps-web from the OpenSpiel GUI
// (gui/src/games/schnaps/schnaps_renderer.tsx). Changes: it takes its props
// directly instead of the GUI's renderer registry, draws the viewer's seat
// at the bottom (spectators: `bottomSeat`), and names seats by
// `seatLabels` (nicknames) instead of "Player N", and shows its text in the
// table's language (i18n/strings.ts; the language comes from LangContext).

import {type JSX, useEffect, useRef, useState} from 'react';

import {useLang} from '../../../i18n/lang.tsx';
import {
  actionText,
  bidText,
  contractName,
  type Key,
  type Lang,
  type Params,
  t,
} from '../../../i18n/strings.ts';
import {parseCard, type Suit} from '../../cards/card.ts';
import {CardFace} from '../../cards/card_face.tsx';
import {cardActions} from '../../cards/card_hints.ts';
import {Hand} from '../../cards/hand.tsx';
import {readHints} from '../../renderers/hints.ts';
import {
  field,
  number,
  optionalField,
  record,
  string,
} from '../../renderers/struct_reader.ts';
import type {Frame, Presentation} from '../../table_types.ts';
import {
  type SchnapsDeclaration,
  type SchnapsPlay,
  type SchnapsTrick,
  type SchnapsView,
  readSchnapsView,
  schnapsSkin,
  suitName as suitNameIn,
} from './schnaps_view.ts';

import './schnaps.css';

/** Where a seat sits, relative to the seat drawn at the bottom. */
type Place = 'bottom' | 'left' | 'top' | 'right';

const PLACES: readonly Place[] = ['bottom', 'left', 'top', 'right'];

function placeOf(seat: number, bottom: number): Place {
  return PLACES[(seat - bottom + 4) % 4] ?? 'bottom';
}

/** The props of the table. */
export interface SchnapsTableProps {
  /** The frame, as the server built it for the viewer. */
  readonly frame: Frame;
  /** The frame's presentation: the view and the viewer's hinted moves. */
  readonly presentation: Presentation;
  /** Plays an action id; null when the viewer cannot move. */
  readonly play: ((action: number) => void) | null;
  /** The name of each game seat (0..3); default "Player N". */
  readonly seatLabels?: readonly string[];
  /** The game seat drawn at the bottom when the viewer has none. */
  readonly bottomSeat?: number;
}

// The seat names and the language of the table being drawn (set at the top
// of each render).
let labels: readonly string[] = [];
let lang: Lang = 'it';

/** t() in the language of the table being drawn. */
function tr(key: Key, params?: Params): string {
  return t(lang, key, params);
}

function suitName(suit: Suit): string {
  return suitNameIn(lang, suit);
}

function seatName(seat: number): string {
  return labels[seat] ?? tr('playerN', {n: seat});
}

function teamName(team: number): string {
  return tr('teamOf', {a: seatName(team), b: seatName(team + 2)});
}

function statusText(view: SchnapsView, frame: Frame): string {
  const mover = view.toMove === null ? '' : seatName(view.toMove);
  switch (view.phase) {
    case 'deal':
      return tr('dealing');
    case 'trump':
      return tr('choosesTrump', {name: mover});
    case 'bidding':
      return tr('bidding', {name: mover});
    case 'play':
      return tr('toPlay', {name: mover});
    case 'terminal': {
      const returns = frame.returns ?? [];
      const value = returns[0] ?? 0;
      const winner = value >= 0 ? 0 : 1;
      const n = Math.abs(value);
      return tr(n === 1 ? 'winPoint' : 'winPoints', {pair: teamName(winner), n});
    }
    default: {
      const unreachable: never = view.phase;
      throw new Error(`Unhandled phase: ${String(unreachable)}`);
    }
  }
}

/** The trump, the contract and each team's points and tricks. */
function InfoBox({view}: {readonly view: SchnapsView}): JSX.Element {
  const {trump, contract, score, tricks} = view;
  return (
    <dl className="schnaps-info" aria-label={tr('dealInfo')}>
      <div className="schnaps-info__item">
        <dt>{tr('trump')}</dt>
        <dd>
          {trump === null ? (
            '—'
          ) : (
            <>
              <SuitIcon suit={trump} /> {suitName(trump)}
            </>
          )}
        </dd>
      </div>
      <div className="schnaps-info__item">
        <dt>{tr('contract')}</dt>
        <dd>
          {contract === null
            ? '—'
            : `${contractName(lang, contract.name)} (${seatName(contract.declarer)})`}
          {contract !== null && contract.flecks > 0
            ? ` ×${String(2 ** contract.flecks)}`
            : ''}
        </dd>
      </div>
      {score !== null &&
        tricks !== null &&
        [0, 1].map(team => (
          <div className="schnaps-info__item" key={team}>
            <dt>{teamName(team)}</dt>
            <dd>{tr('ptsTricks', {pts: score[team] ?? 0, tricks: tricks[team] ?? 0})}</dd>
          </div>
        ))}
    </dl>
  );
}

/** A 20 or 40 as the table names it: "40 ♥ Herz". */
function declarationText(d: SchnapsDeclaration): string {
  return `${String(d.points)} ${suitName(d.suit)}`;
}

// schnaps-web: the suits are drawn with the deck's own suit signs
// (client/public/suits, cut by scripts/cut_suits.py), not French glyphs.
const TRUMP_SUITS: readonly Suit[] = ['h', 'd', 's', 'c']; // actions 28..31

/** The suit a trump-choice action names, or null for any other action. */
function trumpOfAction(action: number): Suit | null {
  return action >= 28 && action < 32 ? (TRUMP_SUITS[action - 28] ?? null) : null;
}

/** A suit's sign as a picture, named for screen readers. */
function SuitIcon({suit}: {readonly suit: Suit}): JSX.Element {
  return (
    <img
      className="schnaps-suit"
      src={`/suits/${suit}.svg`}
      alt={suitName(suit)}
      draggable={false}
    />
  );
}

/** The cards dealt: five to each seat. */
const DECK_SIZE = 20;

/** The trick in play, or the last one, each card before its player. */
function TrickArea({
  view,
  bottom,
}: {
  readonly view: SchnapsView;
  readonly bottom: number;
}): JSX.Element {
  const last = view.trick.length === 0 ? view.lastTrick : null;
  const showingLast = last !== null;
  // The 20 or 40 that led the trick shown, announced on the felt.
  // The finished tricks are the cards neither held nor in the trick in play
  // (view.tricks may be withheld).
  const held = view.seats.reduce((n, seat) => n + seat.cards.length, 0);
  const done = (DECK_SIZE - held - view.trick.length) / PLACES.length;
  const shownTrick = showingLast ? done - 1 : done;
  const announced = view.declarations.find(d => d.trick === shownTrick);
  const plays: readonly SchnapsPlay[] = last === null ? view.trick : last.cards;
  const caption =
    last === null ? tr('trick') : tr('lastTrickWon', {name: seatName(last.winner)});
  return (
    <section
      className="schnaps-trick"
      aria-label={caption}
      data-last={showingLast ? 'true' : undefined}
    >
      {plays.map(play => (
        <div
          className="schnaps-trick__card"
          data-place={placeOf(play.seat, bottom)}
          key={play.seat}
        >
          <CardFace code={play.card} skin={schnapsSkin(lang)} />
        </div>
      ))}
      {announced !== undefined && (
        <p className="schnaps-announce" role="status">
          {`${seatName(announced.seat)}: ${String(announced.points)} `}
          <SuitIcon suit={announced.suit} />
          {` ${suitName(announced.suit)}`}
        </p>
      )}
      <p className="schnaps-trick__caption">{caption}</p>
    </section>
  );
}

/** Backs drawn in the taken pile, at most (one per trick won; always this
 *  many when the count is withheld). */
const PILE_BACKS = 3;

/**
 * schnaps-web: the tricks the viewer's pair has won, as a face-down pile
 * beside the viewer's hand. Pressing it lays them open in a window over the
 * table, closed by its button, Escape or a press beside it. The server sends
 * only the viewer's own pair's tricks (game/view.py "taken").
 */
function TakenPile({
  taken,
  counted,
}: {
  readonly taken: readonly SchnapsTrick[];
  /** Whether the pile shows how many cards it holds (at a "+" table only
   *  once the deal is over). */
  readonly counted: boolean;
}): JSX.Element {
  const [open, setOpen] = useState(false);
  const pile = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    pile.current?.focus();
  };
  const count = taken.reduce((n, trick) => n + trick.cards.length, 0);
  const name = counted ? tr('takenShow', {n: count}) : tr('takenShowPro');
  const backs = counted ? Math.min(taken.length, PILE_BACKS) : PILE_BACKS;
  return (
    <>
      <button
        ref={pile}
        type="button"
        className="schnaps-taken"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={name}
        title={name}
        onClick={() => {
          setOpen(true);
        }}
      >
        {Array.from({length: backs}, (_, i) => (
          <CardFace key={i} code={null} skin={schnapsSkin(lang)} />
        ))}
        {counted && <span className="schnaps-taken__count">{count}</span>}
      </button>
      {open && <TakenWindow taken={taken} close={close} />}
    </>
  );
}

/** The window over the table with the pair's tricks, face up. */
function TakenWindow({
  taken,
  close,
}: {
  readonly taken: readonly SchnapsTrick[];
  readonly close: () => void;
}): JSX.Element {
  const closeButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeButton.current?.focus({preventScroll: true});
  }, []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, [close]);
  return (
    <div
      className="schnaps-overlay"
      onClick={event => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <section className="schnaps-window" role="dialog" aria-label={tr('takenTitle')}>
        <header className="schnaps-window__header">
          <h3>{tr('takenTitle')}</h3>
          <button
            ref={closeButton}
            type="button"
            className="button button--small"
            aria-label={tr('takenClose')}
            title={tr('takenClose')}
            onClick={close}
          >
            ✕
          </button>
        </header>
        <ol className="schnaps-window__tricks">
          {taken.map(trick => (
            <li key={trick.cards.map(play => play.card).join()}>
              <p>{tr('takenBy', {name: seatName(trick.winner)})}</p>
              <div className="schnaps-window__cards">
                {trick.cards.map(play => (
                  <CardFace key={play.card} code={play.card} skin={schnapsSkin(lang)} />
                ))}
              </div>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

/** One seat's hand at its place, marked while it is that seat's turn. */
function SeatArea({
  view,
  seat,
  bottom,
  playable,
  play,
}: {
  readonly view: SchnapsView;
  readonly seat: number;
  readonly bottom: number;
  readonly playable: ReadonlyMap<string, number>;
  readonly play: ((action: number) => void) | null;
}): JSX.Element {
  const entry = view.seats[seat];
  // schnaps-web: the Caller (game seat 0) shows the trump's sign; every
  // seat shows its bids (Pass, Fleck, a contract) next to its name.
  const trump = seat === 0 ? view.trump : null;
  const bids = view.bids
    .filter(b => b.seat === seat)
    .map(b => bidText(lang, b.bid))
    .join(', ');
  const said = view.declarations
    .filter(d => d.seat === seat)
    .map(declarationText)
    .join(', ');
  const label = [
    seatName(seat),
    trump === null ? '' : tr('trumpSuit', {suit: suitName(trump)}),
    bids,
    said,
  ]
    .filter(Boolean)
    .join(' · ');
  const title = (
    <>
      {seatName(seat)}
      {trump !== null && (
        <>
          {' '}
          <SuitIcon suit={trump} />
        </>
      )}
      {bids && <span className="schnaps-bids"> {bids}</span>}
      {said && ` · ${said}`}
    </>
  );
  return (
    <div
      className="schnaps-seat"
      data-place={placeOf(seat, bottom)}
      data-active={view.toMove === seat ? 'true' : undefined}
    >
      <Hand
        label={label}
        title={title}
        cards={entry?.cards ?? []}
        playable={playable}
        play={play}
        skin={schnapsSkin(lang)}
        fanned={seat !== bottom}
      />
    </div>
  );
}

/** schnaps-web: a call's chance of success is shown above this. */
const CHANCE_SHOWN = 0.2;

/** The buttons for every action that is not a card: calls, declarations. */
function MoveButtons({
  presentation,
  play,
  trump: dealTrump,
  onFelt = false,
}: Pick<SchnapsTableProps, 'presentation' | 'play'> & {
  readonly trump: Suit | null;
  /** schnaps-web: drawn over the trick area (schnaps.css). */
  readonly onFelt?: boolean;
}): JSX.Element | null {
  const buttons = readHints(presentation, (hint, path) => {
    if (hint === null) return null;
    const fields = record(hint, path);
    // schnaps-web: a call may carry its chance of success ("chance").
    const chance = optionalField(hint, path, 'chance', number, null);
    // schnaps-web: the text is built in the table's language from the
    // action id (i18n/strings.ts actionText); the server's is the fallback.
    if ('button' in fields) {
      return {text: field(hint, path, 'button', string), declared: null, chance};
    }
    if ('declare' in fields) {
      return {
        text: field(hint, path, 'label', string),
        declared: parseCard(field(hint, path, 'declare', string)),
        chance,
      };
    }
    return null;
  });
  if (buttons.length === 0) return null;
  return (
    <div
      className={onFelt ? 'schnaps-moves schnaps-moves--felt' : 'schnaps-moves'}
      role="group"
      aria-label={tr('moves')}
    >
      {buttons.map(({action, hint: {text: serverText, declared, chance}}) => {
        const name = actionText(lang, action, serverText, declared, dealTrump);
        // schnaps-web: a call's chance of success shows when above 20%.
        const text =
          chance !== null && chance > CHANCE_SHOWN
            ? `${name} ${String(Math.round(chance * 100))}%`
            : name;
        // schnaps-web: a trump choice shows the suit's picture, not its name.
        const trump = trumpOfAction(action);
        return (
          <button
            type="button"
            className={trump === null ? 'button' : 'button button--suit'}
            key={action}
            disabled={play === null}
            aria-label={text}
            title={text}
            onClick={() => {
              play?.(action);
            }}
          >
            {trump === null ? text : <SuitIcon suit={trump} />}
          </button>
        );
      })}
    </div>
  );
}

/** Draws a schnaps frame as a bridge-style card table. */
export function SchnapsRenderer({
  frame,
  presentation,
  play,
  seatLabels = [],
  bottomSeat = 0,
}: SchnapsTableProps): JSX.Element {
  labels = seatLabels;
  lang = useLang();
  const view = readSchnapsView(presentation.view);
  const bottom = frame.viewer.seat ?? bottomSeat;
  const playable = cardActions(presentation);
  const calling = view.phase === 'trump' || view.phase === 'bidding';
  return (
    <div className="schnaps">
      <p className="schnaps-status" role="status">
        {statusText(view, frame)}
      </p>
      <div className="schnaps-table">
        <InfoBox view={view} />
        {[0, 1, 2, 3].map(seat => (
          <SeatArea
            key={seat}
            view={view}
            seat={seat}
            bottom={bottom}
            playable={playable}
            play={play}
          />
        ))}
        <TrickArea view={view} bottom={bottom} />
        {/* schnaps-web: unmounted between deals, which also closes its window. */}
        {view.taken.length > 0 && (
          <TakenPile taken={view.taken} counted={view.tricks !== null} />
        )}
        {/* schnaps-web: the trump choice and the bids sit over the middle of
            the felt (the empty trick), so nothing moves when they come and go. */}
        {calling && (
          <MoveButtons presentation={presentation} play={play} trump={view.trump} onFelt />
        )}
      </div>
      {!calling && <MoveButtons presentation={presentation} play={play} trump={view.trump} />}
    </div>
  );
}
