// Voice messages: the browser records and encodes the clip itself
// (MediaRecorder), as Opus in WebM or Ogg where it can, else AAC in MP4
// (older Safari). No codec of our own; the server relays the bytes as they
// are. The microphone is offered only on HTTPS pages and on localhost.

/** The recordings to ask for, best first. */
const RECORD_TYPES = [
  'audio/webm;codecs=opus',
  'audio/ogg;codecs=opus',
  'audio/webm',
  'audio/mp4',
] as const;

/** Opus speech sounds fine at this rate; 30 s is about 120 KB. */
const BITS_PER_SECOND = 32000;

/** Whether this page may record at all (an API, and a secure page). */
export function canRecord(): boolean {
  return (
    typeof MediaRecorder !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    typeof navigator.mediaDevices?.getUserMedia === 'function'
  );
}

/** A recording under way. */
export interface Recording {
  /** Ends it; the clip goes to `done`. */
  stop(): void;
  /** Ends it and throws the clip away. */
  cancel(): void;
}

/**
 * Asks for the microphone and starts recording; after `maxSeconds` it
 * stops by itself. `done` gets the clip (its type is the recorded MIME
 * type) and its length in seconds. Rejects when the microphone is refused.
 */
export async function startRecording(
  maxSeconds: number,
  done: (clip: Blob, seconds: number) => void,
): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({audio: true});
  const mimeType = RECORD_TYPES.find(t => MediaRecorder.isTypeSupported(t));
  let recorder: MediaRecorder;
  try {
    recorder = new MediaRecorder(stream, {
      ...(mimeType ? {mimeType} : {}),
      audioBitsPerSecond: BITS_PER_SECOND,
    });
  } catch (e) {
    stream.getTracks().forEach(t => t.stop());
    throw e;
  }
  const chunks: Blob[] = [];
  let cancelled = false;
  const started = performance.now();
  recorder.ondataavailable = e => {
    if (e.data.size > 0) chunks.push(e.data);
  };
  recorder.onstop = () => {
    window.clearTimeout(timer);
    stream.getTracks().forEach(t => t.stop());
    if (cancelled || chunks.length === 0) return;
    const seconds = Math.min(maxSeconds, (performance.now() - started) / 1000);
    const type = recorder.mimeType || mimeType || chunks[0]?.type || 'audio/webm';
    done(new Blob(chunks, {type}), seconds);
  };
  const stop = () => {
    if (recorder.state !== 'inactive') recorder.stop();
  };
  const timer = window.setTimeout(stop, maxSeconds * 1000);
  recorder.start();
  return {
    stop,
    cancel: () => {
      cancelled = true;
      stop();
    },
  };
}
