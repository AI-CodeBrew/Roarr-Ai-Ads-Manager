import { ImageIcon } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { remarkHighlight } from "../lib/highlight";

export default function Markdown({
  text,
  streaming = false,
  size = "base",
  inlineImages = true,
}: {
  text: string;
  streaming?: boolean;
  size?: "base" | "sm" | "doc";
  /** false in chat replies: images there become a link chip (assets open in the panel, not the chat). */
  inlineImages?: boolean;
}) {
  // "sm" is for the agent's working notes inside the process timeline: same markdown, quieter.
  const sizing = size === "sm" ? "md-sm text-sm" : size === "doc" ? "md-doc" : "md-chat text-[15px]";
  return (
    <div className={`md ${sizing} ${streaming ? "[&>*:last-child]:caret" : ""}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkHighlight]}
        components={{
          a: (p) => <a {...p} target="_blank" rel="noreferrer" />,
          img: ({ src, alt }) => {
            const href = typeof src === "string" ? src : undefined;
            return inlineImages ? (
              <a href={href} target="_blank" rel="noreferrer" className="md-img">
                <img src={href} alt={alt ?? ""} loading="lazy" />
              </a>
            ) : (
              <a href={href} target="_blank" rel="noreferrer" className="md-img-chip">
                <ImageIcon className="size-3.5" />
                {alt || "Image"}
              </a>
            );
          },
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
