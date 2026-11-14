import { ArrowUp, CircleAlert, Loader2, Paperclip, Play, Square, X } from "lucide-react";
import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { ATTACH_LIMITS, ATTACH_TYPES, uploadAttachment, type Attachment } from "../../lib/api";

/** A file being attached: uploading, ready (with the server's attachment), or failed. */
interface Pending {
  key: string;
  file: File;
  kind: "image" | "video";
  local: string; // object URL for the thumbnail
  progress: number;
  attachment: Attachment | null;
  error: string | null;
  abort: () => void;
}

export interface ComposerHandle {
  addFiles: (files: FileList | File[]) => void;
  /** Fill the message box (a starter prompt) and focus it, ready to edit or send. */
  setText: (text: string) => void;
}

const ACCEPT = Object.keys(ATTACH_TYPES).join(",");
const MB = 1024 * 1024;

function problemWith(file: File): string | null {
  const kind = ATTACH_TYPES[file.type];
  if (!kind) {
    if (/hei[cf]$/i.test(file.type) || /\.hei[cf]$/i.test(file.name)) return "HEIC photos aren't supported yet: export it as a JPG";
    return "Attach an image (JPG, PNG, WebP, GIF) or a video (MP4, MOV, WebM)";
  }
  if (file.size > ATTACH_LIMITS[kind]) return `${kind === "image" ? "Images" : "Videos"} can be up to ${ATTACH_LIMITS[kind] / MB} MB`;
  return null;
}

export function formatDuration(seconds: number) {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const Composer = forwardRef<
  ComposerHandle,
  {
    onSend: (text: string, attachments: Attachment[]) => Promise<void> | void;
    onStop: () => void;
    running: boolean;
    disabled?: boolean;
    placeholder?: string;
    toolbar?: ReactNode;
    workspaceId: string;
  }
>(function Composer({ onSend, onStop, running, disabled, placeholder = "Message Roarr AI", toolbar, workspaceId }, handle) {
  const [text, setText] = useState("");
  const [items, setItems] = useState<Pending[]>([]);
  const [notice, setNotice] = useState("");
  const [dragging, setDragging] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const itemsRef = useRef(items);
  itemsRef.current = items;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [text]);

  // Free thumbnails and stop uploads when the composer goes away.
  useEffect(
    () => () => {
      for (const it of itemsRef.current) {
        it.abort();
        URL.revokeObjectURL(it.local);
      }
    },
    [],
  );

  function update(key: string, change: Partial<Pending>) {
    setItems((list) => list.map((it) => (it.key === key ? { ...it, ...change } : it)));
  }

  function addFiles(files: FileList | File[]) {
    const incoming = Array.from(files);
    if (!incoming.length) return;
    const room = ATTACH_LIMITS.count - itemsRef.current.length;
    const problems: string[] = [];
    const added: Pending[] = [];
    for (const file of incoming) {
      if (added.length >= room) {
        problems.push(`Up to ${ATTACH_LIMITS.count} files per message`);
        break;
      }
      const problem = problemWith(file);
      if (problem) {
        problems.push(`${file.name}: ${problem}`);
        continue;
      }
      const key = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const upload = uploadAttachment(workspaceId, file, (fraction) => update(key, { progress: fraction }));
      added.push({
        key,
        file,
        kind: ATTACH_TYPES[file.type],
        local: URL.createObjectURL(file),
        progress: 0,
        attachment: null,
        error: null,
        abort: upload.abort,
      });
      upload.done.then(
        (attachment) => update(key, { attachment, progress: 1 }),
        (e: unknown) => {
          const message = e instanceof Error ? e.message : "Upload failed";
          update(key, { error: message });
          if (message !== "Upload cancelled") setNotice(`${file.name}: ${message}`);
        },
      );
    }
    setNotice(problems.join(" · "));
    if (added.length) setItems((list) => [...list, ...added]);
    ref.current?.focus();
  }

  useImperativeHandle(handle, () => ({
    addFiles,
    setText: (value: string) => {
      setText(value);
      const el = ref.current;
      if (!el) return;
      el.focus();
      requestAnimationFrame(() => el.setSelectionRange(value.length, value.length));
    },
  }));

  function remove(key: string) {
    const it = itemsRef.current.find((i) => i.key === key);
    if (it) {
      it.abort();
      URL.revokeObjectURL(it.local);
    }
    setItems((list) => list.filter((i) => i.key !== key));
  }

  const uploading = items.some((it) => !it.attachment && !it.error);
  const ready = items.filter((it) => it.attachment).map((it) => it.attachment!);
  const canSend = !disabled && !uploading && (!!text.trim() || ready.length > 0);

  async function send() {
    if (!canSend || running) return;
    const value = text.trim();
    const sent = items;
    setText("");
    setItems([]);
    setNotice("");
    for (const it of sent) URL.revokeObjectURL(it.local);
    await onSend(value, ready);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  }

  function onPaste(e: ClipboardEvent<HTMLTextAreaElement>) {
    const files = Array.from(e.clipboardData.files);
    if (files.length) {
      e.preventDefault();
      addFiles(files);
    }
  }

  return (
    <div
      className={`relative rounded-2xl border bg-surface p-2 shadow-[0_2px_12px_-4px_rgba(10,0,69,0.12)] transition-shadow focus-within:border-agent focus-within:ring-4 focus-within:ring-agent/15 ${dragging ? "border-agent" : "border-line"}`}
      onDragOver={(e) => {
        if (disabled || !e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(e) => {
        if (disabled) return;
        e.preventDefault();
        setDragging(false);
        addFiles(e.dataTransfer.files);
      }}
    >
      {items.length ? (
        <div className="flex flex-wrap gap-2 px-1 pt-1 pb-2">
          {items.map((it) => (
            <Thumb key={it.key} item={it} onRemove={() => remove(it.key)} />
          ))}
        </div>
      ) : null}
      <textarea
        ref={ref}
        rows={1}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        placeholder={items.length && !text ? "Add a message, or just send" : placeholder}
        disabled={disabled}
        autoFocus
        className="block max-h-[220px] min-h-[28px] w-full resize-none bg-transparent px-2.5 pt-2 pb-1.5 text-[15px] leading-relaxed outline-none placeholder:text-faint focus-visible:outline-none disabled:cursor-not-allowed"
      />
      {notice ? <p className="px-2 pb-1 text-[12.5px] text-danger">{notice}</p> : null}
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => picker.current?.click()}
          disabled={disabled || items.length >= ATTACH_LIMITS.count}
          title="Attach images or videos"
          aria-label="Attach images or videos"
          className="grid size-8 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
        >
          <Paperclip className="size-[17px]" />
        </button>
        <input
          ref={picker}
          type="file"
          accept={ACCEPT}
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files) addFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <div className="min-w-0 flex-1">{toolbar}</div>
        {uploading ? (
          <span className="text-xs text-faint">Uploading…</span>
        ) : text.trim() && !running ? (
          <span className="hidden text-[11.5px] text-faint sm:inline">
            <kbd className="font-sans">Enter</kbd> to send · <kbd className="font-sans">Shift + Enter</kbd> for a new line
          </span>
        ) : null}
        {running ? (
          <button onClick={onStop} title="Stop" aria-label="Stop" className="ml-1 grid size-9 shrink-0 place-items-center rounded-[10px] bg-near text-white transition-colors hover:bg-near-hover">
            <Square className="size-3.5 fill-current" />
          </button>
        ) : (
          <button
            onClick={() => void send()}
            disabled={!canSend}
            title={uploading ? "Waiting for uploads" : "Send"}
            aria-label="Send"
            className="ml-1 grid size-9 shrink-0 place-items-center rounded-[10px] bg-near text-white transition-colors hover:bg-near-hover disabled:cursor-not-allowed disabled:bg-stone disabled:text-faint"
          >
            <ArrowUp className="size-4" />
          </button>
        )}
      </div>
      {dragging ? (
        <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-2xl bg-wash/90 text-sm font-medium text-link">
          Drop images or videos to attach
        </div>
      ) : null}
    </div>
  );
});

export default Composer;

function Thumb({ item, onRemove }: { item: Pending; onRemove: () => void }) {
  const busy = !item.attachment && !item.error;
  return (
    <div
      title={item.error ?? item.file.name}
      className={`group relative size-16 shrink-0 overflow-hidden rounded-lg border bg-stone ${item.error ? "border-danger" : "border-hairline"}`}
    >
      {item.kind === "image" ? (
        <img src={item.local} alt={item.file.name} className="size-full object-cover" />
      ) : (
        <video src={`${item.local}#t=0.1`} muted playsInline preload="metadata" className="size-full object-cover" />
      )}
      {item.kind === "video" && !busy && !item.error ? (
        <span className="absolute bottom-1 left-1 flex items-center gap-0.5 rounded bg-ink/70 px-1 text-[10px] leading-4 text-white tabular-nums">
          <Play className="size-2.5 fill-current" />
          {item.attachment?.duration ? formatDuration(item.attachment.duration) : null}
        </span>
      ) : null}
      {busy ? (
        <div className="absolute inset-0 grid place-items-center bg-ink/35">
          {item.progress > 0 && item.progress < 1 ? (
            <span className="text-[11px] font-medium text-white tabular-nums">{Math.round(item.progress * 100)}%</span>
          ) : (
            <Loader2 className="spin size-4 text-white" />
          )}
        </div>
      ) : null}
      {item.error ? (
        <div className="absolute inset-0 grid place-items-center bg-danger-soft/90">
          <CircleAlert className="size-4 text-danger" />
        </div>
      ) : null}
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${item.file.name}`}
        className="absolute top-0.5 right-0.5 grid size-5 place-items-center rounded-full bg-ink/70 text-white opacity-90 hover:bg-near-hover group-hover:opacity-100"
      >
        <X className="size-3" />
      </button>
    </div>
  );
}
