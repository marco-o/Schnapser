// The table chat, under the felt: the lines so far in a small scrolling box
// and, for a seated player, a line to type into (Enter sends) and a
// microphone button for a voice message of up to 30 seconds. Text shows as
// plain text ("Name: text"), never as HTML; a voice message shows as a
// button with the sender's name that plays it again (it plays by itself
// when it arrives, use_table.ts). Spectators only read and listen.

import {type FormEvent, type JSX, type KeyboardEvent, useEffect, useRef, useState} from 'react';

import {useLang, useT} from '../i18n/lang.tsx';
import {serverError} from '../i18n/strings.ts';
import {api, ApiError, CHAT_AUDIO_SECONDS, CHAT_MAX, type ChatMessage, clipUrl} from '../net/api.ts';
import {playClip} from '../net/use_table.ts';
import {canRecord, type Recording, startRecording} from './recorder.ts';

export function TableChat({
  tableId,
  token,
  messages,
  error,
  canSend,
  send,
}: {
  readonly tableId: string;
  readonly token: string | null;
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
  const [voiceError, setVoiceError] = useState('');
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
      setVoiceError('');
      stick.current = true;
    }
  };

  const sendClip = (clip: Blob, seconds: number) => {
    setVoiceError('');
    stick.current = true;
    api.chatAudio(tableId, clip, seconds, token).catch((e: unknown) => {
      setVoiceError(e instanceof ApiError ? serverError(lang, e.message) : String(e));
    });
  };

  // Typing here must never reach the card table's keyboard controls.
  const keepKeys = (e: KeyboardEvent) => e.stopPropagation();

  const shownError = voiceError || (error ? serverError(lang, error) : '');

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
              {m.audio ? (
                <>
                  <button
                    type="button"
                    className="site-chat__clip"
                    title={tr('chatPlayClip', {name: m.name})}
                    onClick={() => playClip(clipUrl(tableId, m.audio!.clip))}
                  >
                    <span aria-hidden="true">🔊</span> {m.name}
                  </button>{' '}
                  <span className="site-muted">{formatSeconds(m.audio.seconds)}</span>
                </>
              ) : (
                <>
                  <strong className="site-chat__name">{m.name}:</strong> {m.text}
                </>
              )}
            </p>
          ))
        )}
      </div>
      {canSend ? (
        <div className="site-chat__form">
          <form className="site-chat__text" onSubmit={submit}>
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
          <VoiceButton onClip={sendClip} onError={setVoiceError} />
        </div>
      ) : (
        <p className="site-chat__note site-muted">{tr('chatSpectator')}</p>
      )}
      {canSend && shownError && (
        <p className="site-chat__error site-error" role="alert">
          {shownError}
        </p>
      )}
    </section>
  );
}

/** "0:07": a clip's length or the time recorded so far. */
function formatSeconds(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * The microphone: press to record, press again (or wait 30 s) to send, ✕
 * to throw it away. Disabled where the page may not record (plain http on
 * another computer than localhost), with a tooltip saying why.
 */
function VoiceButton({
  onClip,
  onError,
}: {
  readonly onClip: (clip: Blob, seconds: number) => void;
  readonly onError: (message: string) => void;
}): JSX.Element {
  const tr = useT();
  const [recording, setRecording] = useState<Recording | null>(null);
  const [starting, setStarting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const available = canRecord();

  useEffect(() => {
    if (!recording) return;
    const started = performance.now();
    setElapsed(0);
    const tick = window.setInterval(() => setElapsed((performance.now() - started) / 1000), 250);
    return () => window.clearInterval(tick);
  }, [recording]);

  // Leaving the table ends a recording (and frees the microphone).
  const current = useRef<Recording | null>(null);
  current.current = recording;
  useEffect(() => () => current.current?.cancel(), []);

  const start = () => {
    onError('');
    setStarting(true);
    startRecording(CHAT_AUDIO_SECONDS, (clip, seconds) => {
      setRecording(null);
      onClip(clip, seconds);
    })
      .then(setRecording)
      .catch(() => onError(tr('chatMicDenied')))
      .finally(() => setStarting(false));
  };

  if (recording) {
    return (
      <span className="site-chat__recording">
        <span className="site-chat__rec-dot" aria-hidden="true" />
        <span className="site-chat__rec-time" role="timer">
          {formatSeconds(elapsed)} / {formatSeconds(CHAT_AUDIO_SECONDS)}
        </span>
        <button
          type="button"
          className="button button--small"
          onClick={() => recording.stop()}
        >
          {tr('chatSendVoice')}
        </button>
        <button
          type="button"
          className="button button--small"
          aria-label={tr('chatCancelVoice')}
          title={tr('chatCancelVoice')}
          onClick={() => {
            recording.cancel();
            setRecording(null);
          }}
        >
          ✕
        </button>
      </span>
    );
  }
  return (
    <button
      type="button"
      className="button button--small site-chat__mic"
      disabled={!available || starting}
      aria-label={tr('chatRecord')}
      title={available ? tr('chatRecord') : tr('chatNoMic')}
      onClick={start}
    >
      <span aria-hidden="true">🎤</span>
    </button>
  );
}
