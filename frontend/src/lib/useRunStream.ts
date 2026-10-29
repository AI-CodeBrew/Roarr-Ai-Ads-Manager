import { useEffect, useRef, useState } from "react";
import type { RunEvent } from "./api";
import { Transcript } from "./transcript";

export interface LiveRun {
  transcript: Transcript;
  version: number;
  finished: RunEvent | null;
}

/** Subscribe to a run's SSE stream. Replays from the start, so it also rebuilds an in-progress run after reload. */
export function useRunStream(runId: string | null, onFinished: (ev: RunEvent) => void): LiveRun | null {
  const [version, setVersion] = useState(0);
  const ref = useRef<{ runId: string; transcript: Transcript; finished: RunEvent | null } | null>(null);
  const finishedCb = useRef(onFinished);
  finishedCb.current = onFinished;

  useEffect(() => {
    if (!runId) {
      ref.current = null;
      setVersion((v) => v + 1);
      return;
    }
    const state = { runId, transcript: new Transcript(), finished: null as RunEvent | null };
    ref.current = state;
    setVersion((v) => v + 1);

    let frame = 0;
    const flush = () => {
      frame = 0;
      setVersion((v) => v + 1);
    };
    const es = new EventSource(`/api/runs/${runId}/events`);
    es.onmessage = (msg) => {
      const ev = JSON.parse(msg.data) as RunEvent;
      if (ev.type === "run.finished") {
        state.finished = ev;
        es.close();
        if (frame) cancelAnimationFrame(frame);
        flush();
        finishedCb.current(ev);
        return;
      }
      state.transcript.apply(ev);
      if (!frame) frame = requestAnimationFrame(flush);
    };
    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED && !state.finished) {
        state.finished = { type: "run.finished", status: "failed", error: "Lost connection to the run" };
        flush();
        finishedCb.current(state.finished);
      }
    };
    return () => {
      es.close();
      if (frame) cancelAnimationFrame(frame);
    };
  }, [runId]);

  const s = ref.current;
  return s && s.runId === runId ? { transcript: s.transcript, finished: s.finished, version } : null;
}
