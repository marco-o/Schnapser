// The table's live snapshot and chat over its WebSocket, reconnecting by
// itself.

import {useCallback, useEffect, useRef, useState} from 'react';

import {type ChatMessage, clipUrl, type SocketMessage, type TableSnapshot} from './api.ts';

export type Connection = 'connecting' | 'live' | 'lost' | 'gone';

/**
 * `token`: the seat token (null: a spectator). `adminKey`: the admin's
 * device key, for the all-cards view (the token is then ignored).
 */
export function useTable(
  tableId: string,
  token: string | null,
  adminKey: string | null = null,
): {
  snapshot: TableSnapshot | null;
  connection: Connection;
  /** The chat so far, oldest first. */
  chat: readonly ChatMessage[];
  /** The server's last refusal of one of our chat lines ('' after a send). */
  chatError: string;
  /** Sends a chat line; false when the socket is not open. */
  sendChat: (text: string) => boolean;
} {
  const [snapshot, setSnapshot] = useState<TableSnapshot | null>(null);
  const [connection, setConnection] = useState<Connection>('connecting');
  const [chat, setChat] = useState<readonly ChatMessage[]>([]);
  const [chatError, setChatError] = useState('');
  const socketRef = useRef<WebSocket | null>(null);
  const youRef = useRef<number | null>(null);
  youRef.current = snapshot?.reveal ? null : (snapshot?.you ?? null);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let ping: number | undefined;
    let stopped = false;

    const open = () => {
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
      const query = adminKey
        ? `?admin=${encodeURIComponent(adminKey)}`
        : token
          ? `?token=${encodeURIComponent(token)}`
          : '';
      socket = new WebSocket(
        `${scheme}://${location.host}/ws/tables/${tableId}${query}`,
      );
      socketRef.current = socket;
      socket.onopen = () => {
        setConnection('live');
        ping = window.setInterval(() => socket?.send('ping'), 25000);
      };
      socket.onmessage = event => {
        const message = JSON.parse(String(event.data)) as SocketMessage;
        switch (message.type) {
          case 'chat': {
            const m = message.message;
            setChat(old => addChat(old, [m]));
            // A voice message plays as it arrives (not our own, nor the
            // old ones a connection gets first).
            if (m.audio && m.seat !== youRef.current) playClip(clipUrl(tableId, m.audio.clip));
            break;
          }
          case 'chatLog':
            setChat(old => addChat(old, message.messages));
            break;
          case 'chatError':
            setChatError(message.error);
            break;
          default:
            setSnapshot(message);
        }
      };
      socket.onclose = event => {
        window.clearInterval(ping);
        if (stopped) return;
        if (event.code === 4404) {
          setConnection('gone');
          return;
        }
        setConnection('lost');
        retry = window.setTimeout(open, 2000);
      };
    };
    open();
    return () => {
      stopped = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      socket?.close();
      socketRef.current = null;
    };
  }, [tableId, token, adminKey]);

  useEffect(() => {
    setChat([]);
    setChatError('');
  }, [tableId]);

  const sendChat = useCallback((text: string) => {
    const socket = socketRef.current;
    if (socket?.readyState !== WebSocket.OPEN) return false;
    setChatError('');
    socket.send(JSON.stringify({type: 'chat', text}));
    return true;
  }, []);

  return {snapshot, connection, chat, chatError, sendChat};
}

/** The chat kept on the page: the lines so far and the new ones, by id
 *  (a reconnect sends the recent lines again), at most CHAT_KEEP. */
export function addChat(
  old: readonly ChatMessage[],
  more: readonly ChatMessage[],
): readonly ChatMessage[] {
  const seen = new Set(old.map(m => m.id));
  const fresh = more.filter(m => !seen.has(m.id));
  if (fresh.length === 0) return old;
  return [...old, ...fresh].sort((a, b) => a.id - b.id).slice(-CHAT_KEEP);
}

const CHAT_KEEP = 200;

let player: HTMLAudioElement | null = null;

/** Plays a voice clip, stopping the one playing. Browsers may refuse until
 *  the page has been clicked; then it just doesn't play (the chat line's
 *  button still does). */
export function playClip(url: string): void {
  player?.pause();
  player = new Audio(url);
  player.play().catch(() => {});
}
