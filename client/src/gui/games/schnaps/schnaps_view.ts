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

// The schnaps view as the server's adapter sends it (schnaps_adapter.py),
// read with the checked struct readers, and the skin its cards are drawn
// with: Unter, Ober, Koenig, Zehn and As travel as J, Q, K, T and A.

import type {Suit} from '../../cards/card.ts';
import type {Skin} from '../../cards/skins.ts';
import {
  cardName,
  type Lang,
  rankIndex,
  suitName as translatedSuit,
  t,
} from '../../../i18n/strings.ts';
import {
  array,
  field,
  integer,
  nullable,
  string,
} from '../../renderers/struct_reader.ts';

/** One card on the table and the seat that played it. */
export interface SchnapsPlay {
  readonly seat: number;
  readonly card: string;
}

/** One seat: its team and its hand, null for each hidden card. */
export interface SchnapsSeat {
  readonly seat: number;
  readonly team: number;
  readonly cards: ReadonlyArray<string | null>;
}

/** The contract being played. */
export interface SchnapsContract {
  readonly name: string;
  readonly declarer: number;
  readonly flecks: number;
}

/** A 20 or 40 declared: who, in which suit, and the trick it led. */
export interface SchnapsDeclaration {
  readonly seat: number;
  readonly suit: Suit;
  readonly points: number;
  readonly trick: number;
}

/** schnaps-web: one bid: "Pass", "Fleck" or a contract's name. */
export interface SchnapsBid {
  readonly seat: number;
  readonly bid: string;
}

/** A finished trick and the seat that won it. */
export interface SchnapsTrick {
  readonly cards: readonly SchnapsPlay[];
  readonly winner: number;
}

/** The stage of the deal. */
export type SchnapsPhase = 'deal' | 'trump' | 'bidding' | 'play' | 'terminal';

/** The whole table, as one viewer may see it. */
export interface SchnapsView {
  readonly seats: readonly SchnapsSeat[];
  readonly phase: SchnapsPhase;
  readonly trump: Suit | null;
  readonly contract: SchnapsContract | null;
  readonly trick: readonly SchnapsPlay[];
  readonly lastTrick: SchnapsTrick | null;
  /** schnaps-web: the tricks the viewer's own pair won, in order (empty for
   *  a spectator or from an older server). */
  readonly taken: readonly SchnapsTrick[];
  /** Each team's card points and tricks; null at an "Open table +" table
   *  until the deal is over: the players count for themselves. */
  readonly score: readonly number[] | null;
  readonly tricks: readonly number[] | null;
  readonly toMove: number | null;
  /** Every 20 or 40 declared so far (empty from an older server). */
  readonly declarations: readonly SchnapsDeclaration[];
  /** schnaps-web: every bid so far, in order (empty from an older server). */
  readonly bids: readonly SchnapsBid[];
}

const PHASES: readonly SchnapsPhase[] = [
  'deal',
  'trump',
  'bidding',
  'play',
  'terminal',
];
const SUITS: readonly Suit[] = ['h', 'd', 's', 'c'];

function readPhase(value: unknown, path: string): SchnapsPhase {
  const text = string(value, path);
  const phase = PHASES.find(candidate => candidate === text);
  if (phase === undefined) throw new Error(`${path}: unknown phase ${text}.`);
  return phase;
}

function readSuit(value: unknown, path: string): Suit {
  const text = string(value, path);
  const suit = SUITS.find(candidate => candidate === text);
  if (suit === undefined) throw new Error(`${path}: unknown suit ${text}.`);
  return suit;
}

function readPlays(value: unknown, path: string): SchnapsPlay[] {
  return array(value, path, (play, playPath) => ({
    seat: field(play, playPath, 'seat', integer),
    card: field(play, playPath, 'card', string),
  }));
}

function readTrick(value: unknown, path: string): SchnapsTrick {
  return {
    cards: field(value, path, 'cards', readPlays),
    winner: field(value, path, 'winner', integer),
  };
}

function readTaken(view: unknown, path: string): SchnapsTrick[] {
  if (typeof view !== 'object' || view === null || !('taken' in view)) {
    return [];
  }
  return field(view, path, 'taken', (value, listPath) =>
    array(value, listPath, readTrick),
  );
}

function readSeat(value: unknown, path: string): SchnapsSeat {
  return {
    seat: field(value, path, 'seat', integer),
    team: field(value, path, 'team', integer),
    cards: field(value, path, 'cards', (cards, cardsPath) =>
      array(cards, cardsPath, (card, cardPath) =>
        nullable(card, cardPath, string),
      ),
    ),
  };
}

function readContract(value: unknown, path: string): SchnapsContract {
  return {
    name: field(value, path, 'name', string),
    declarer: field(value, path, 'declarer', integer),
    flecks: field(value, path, 'flecks', integer),
  };
}

function readIntegers(value: unknown, path: string): number[] {
  return array(value, path, integer);
}

function readTeamCounts(value: unknown, path: string): number[] | null {
  return nullable(value, path, readIntegers);
}

function readDeclarations(view: unknown, path: string): SchnapsDeclaration[] {
  if (typeof view !== 'object' || view === null || !('declarations' in view)) {
    return [];
  }
  return field(view, path, 'declarations', (value, listPath) =>
    array(value, listPath, (d, p) => ({
      seat: field(d, p, 'seat', integer),
      suit: field(d, p, 'suit', readSuit),
      points: field(d, p, 'points', integer),
      trick: field(d, p, 'trick', integer),
    })),
  );
}

function readBids(view: unknown, path: string): SchnapsBid[] {
  if (typeof view !== 'object' || view === null || !('bids' in view)) {
    return [];
  }
  return field(view, path, 'bids', (value, listPath) =>
    array(value, listPath, (b, p) => ({
      seat: field(b, p, 'seat', integer),
      bid: field(b, p, 'bid', string),
    })),
  );
}

/** The schnaps view of a presentation; throws naming a malformed field. */
export function readSchnapsView(view: unknown): SchnapsView {
  const path = 'view';
  return {
    seats: field(view, path, 'seats', (value, seatsPath) =>
      array(value, seatsPath, readSeat),
    ),
    phase: field(view, path, 'phase', readPhase),
    trump: field(view, path, 'trump', (value, trumpPath) =>
      nullable(value, trumpPath, readSuit),
    ),
    contract: field(view, path, 'contract', (value, contractPath) =>
      nullable(value, contractPath, readContract),
    ),
    trick: field(view, path, 'trick', readPlays),
    lastTrick: field(view, path, 'lastTrick', (value, lastPath) =>
      nullable(value, lastPath, readTrick),
    ),
    taken: readTaken(view, path),
    score: field(view, path, 'score', readTeamCounts),
    tricks: field(view, path, 'tricks', readTeamCounts),
    toMove: field(view, path, 'toMove', (value, movePath) =>
      nullable(value, movePath, integer),
    ),
    declarations: readDeclarations(view, path),
    bids: readBids(view, path),
  };
}

const GLYPHS: Record<Suit, string> = {h: '♥', d: '♦', s: '♠', c: '♣'};

/** A suit's name in `lang`: "Herz" (schnaps-web: i18n/strings.ts). */
export function suitName(lang: Lang, suit: Suit): string {
  return translatedSuit(lang, suit);
}

/** The glyph of a suit: "♥". */
export function suitGlyph(suit: Suit): string {
  return GLYPHS[suit];
}

const SKINS = new Map<Lang, Skin>();

/**
 * The schnaps skin in `lang`: U, O, K, 10 and A (Italian N, C, R, 10, A),
 * with the card names of that language (schnaps-web: i18n/strings.ts).
 */
export function schnapsSkin(lang: Lang): Skin {
  let skin = SKINS.get(lang);
  if (skin === undefined) {
    skin = makeSchnapsSkin(lang);
    SKINS.set(lang, skin);
  }
  return skin;
}

function makeSchnapsSkin(lang: Lang): Skin {
  return {
    name: `schnaps-${lang}`,
    rankLabel: rank => rankIndex(lang, rank),
    suitGlyph: suit => GLYPHS[suit],
    suitTone: suit => (suit === 'h' || suit === 'd' ? 'red' : 'black'),
    cardName: ({rank, suit}) => cardName(lang, rank, suit),
    faceDownName: t(lang, 'faceDownCard'),
    // schnaps-web: the vector deck (client/public/cards, built by
    // scripts/svg_cards/run.sh), served at /cards/<rank><suit>.svg.
    faceImage: ({rank, suit}) => `/cards/${rank}${suit}.svg`,
  };
}
