// The table chat, under the felt: the lines so far in a small scrolling box
// and, for a seated player, a line to type into (Enter sends). Every line
// shows as plain text ("Name: text"), never as HTML. Spectators only read.

import {type FormEvent, type JSX, type KeyboardEvent, useEffect, useRef, useState} from 'react';

import {useLang, useT} from '../i18n/lang.tsx';
import {serverError} from '../i18n/strings.ts';
import {CHAT_MAX, type ChatMessage} from '../net/api.ts';

export function TableChat({
  messages,
  error,
  canSend,
  send,
}: {
  readonly messages: readonly ChatMessage[];
  /** The server's refusal of our last line, in English ('' for none). */
  readonly error: string;
  /** A seated player (spectators and the all-cards view only read). */
  readonly canSend: boolean;
  /** Sends a line; false when it could not go out (no connection). */
  readonly send: (text: string) => boolean;
}): JSX.Element {
  const lang = useLang();
  const tr = useT();
  const [draft, setDraft] = useState('');
  const log = useRef<HTMLDivElement>(null);
  const stick = useRef(true); // scrolled to the newest line

  // Follow new lines, unless the reader scrolled back to read older ones.
  useEffect(() => {
    const box = log.current;
    if (box && stick.current) box.scrollTop = box.scrollHeight;
  }, [messages]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text) return;
    if (send(text)) {
      setDraft('');
      stick.current = true;
    }
  };

  // Typing here must never reach the card table's keyboard controls.
  const keepKeys = (e: KeyboardEvent) => e.stopPropagation();

  return (
    <section className="site-card site-chat" aria-label={tr('chat')}>
      <div
        ref={log}
        className="site-chat__log"
        role="log"
        aria-live="polite"
        onScroll={() => {
          const box = log.current;
          if (box) stick.current = box.scrollHeight - box.scrollTop - box.clientHeight < 8;
        }}
      >
        {messages.length === 0 ? (
          <p className="site-chat__empty site-muted">{tr('chatEmpty')}</p>
        ) : (
          messages.map(m => (
            <p key={m.id} className="site-chat__line">
              <strong className="site-chat__name">{m.name}:</strong> {m.text}
            </p>
          ))
        )}
      </div>
      {canSend ? (
        <form className="site-chat__form" onSubmit={submit}>
          <input
            className="site-chat__input"
            type="text"
            value={draft}
            maxLength={CHAT_MAX}
            placeholder={tr('chatPlaceholder')}
            aria-label={tr('chatPlaceholder')}
            enterKeyHint="send"
            autoComplete="off"
            onChange={e => setDraft(e.target.value)}
            onKeyDown={keepKeys}
            onKeyUp={keepKeys}
          />
        </form>
      ) : (
        <p className="site-chat__note site-muted">{tr('chatSpectator')}</p>
      )}
      {canSend && error && (
        <p className="site-chat__error site-error" role="alert">
          {serverError(lang, error)}
        </p>
      )}
    </section>
  );
}
