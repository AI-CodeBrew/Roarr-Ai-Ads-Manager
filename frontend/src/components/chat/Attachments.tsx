import { ChevronLeft, ChevronRight, Play, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { Attachment } from "../../lib/api";
import { formatDuration } from "./Composer";

/** The images and videos on one of the merchant's messages. Click one to see it full size. */
export function MessageAttachments({ items }: { items: Attachment[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!items.length) return null;
  const single = items.length === 1;
  return (
    <>
      <div className={`flex flex-wrap justify-end gap-2 ${single ? "" : "max-w-[85%]"}`}>
        {items.map((a, i) => (
          <button
            key={a.file_id}
            onClick={() => setOpen(i)}
            title={a.filename}
            className={`relative overflow-hidden rounded-lg border border-hairline bg-stone ${single ? "max-h-[280px] max-w-[280px]" : "size-[112px]"}`}
          >
            {a.kind === "image" || a.poster_url ? (
              <img
                src={a.kind === "image" ? a.url : a.poster_url}
                alt={a.filename}
                className={single ? "block max-h-[280px] max-w-[280px] object-contain" : "size-full object-cover"}
              />
            ) : (
              <video src={`${a.url}#t=0.1`} muted playsInline preload="metadata" className="size-full object-cover" />
            )}
            {a.kind === "video" ? (
              <>
                <span className="absolute inset-0 grid place-items-center">
                  <span className="grid size-10 place-items-center rounded-full bg-ink/60 text-white">
                    <Play className="size-4 translate-x-px fill-current" />
                  </span>
                </span>
                {a.duration ? (
                  <span className="absolute right-1.5 bottom-1.5 rounded bg-ink/70 px-1.5 text-[11px] leading-5 text-white tabular-nums">
                    {formatDuration(a.duration)}
                  </span>
                ) : null}
              </>
            ) : null}
          </button>
        ))}
      </div>
      {open !== null ? <AttachmentViewer items={items} index={open} onIndex={setOpen} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

function AttachmentViewer({
  items,
  index,
  onIndex,
  onClose,
}: {
  items: Attachment[];
  index: number;
  onIndex: (i: number) => void;
  onClose: () => void;
}) {
  const a = items[index];
  const many = items.length > 1;
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
      if (many && e.key === "ArrowRight") onIndex((index + 1) % items.length);
      if (many && e.key === "ArrowLeft") onIndex((index - 1 + items.length) % items.length);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, items.length, many, onClose, onIndex]);

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-near/90" role="dialog" aria-label={a.filename}>
      <div className="flex items-center gap-3 px-4 py-3 text-sm text-white/80">
        <span className="min-w-0 flex-1 truncate">{a.filename}</span>
        {many ? (
          <span className="tabular-nums">
            {index + 1} / {items.length}
          </span>
        ) : null}
        <button onClick={onClose} aria-label="Close" className="grid size-8 place-items-center rounded-full hover:bg-white/10">
          <X className="size-5" />
        </button>
      </div>
      <div className="relative flex min-h-0 flex-1 items-center justify-center px-4 pb-6" onClick={onClose}>
        {a.kind === "image" ? (
          <img src={a.url} alt={a.filename} className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
        ) : (
          <video
            key={a.file_id}
            src={a.url}
            controls
            autoPlay
            playsInline
            poster={a.poster_url}
            className="max-h-full max-w-full"
            onClick={(e) => e.stopPropagation()}
          />
        )}
        {many ? (
          <>
            <button
              onClick={(e) => {
                e.stopPropagation();
                onIndex((index - 1 + items.length) % items.length);
              }}
              aria-label="Previous"
              className="absolute left-4 grid size-10 place-items-center rounded-full bg-white/10 text-white hover:bg-white/20"
            >
              <ChevronLeft className="size-5" />
            </button>
            <button
              onClick={(e) => {
                e.stopPropagation();
                onIndex((index + 1) % items.length);
              }}
              aria-label="Next"
              className="absolute right-4 grid size-10 place-items-center rounded-full bg-white/10 text-white hover:bg-white/20"
            >
              <ChevronRight className="size-5" />
            </button>
          </>
        ) : null}
      </div>
    </div>
  );
}
