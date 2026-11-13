// `==key line==` in the agent's markdown becomes a yellow highlighter mark (<mark>), so the reader's
// eye lands on what matters. A small remark plugin: the marks may wrap other inline markup
// (`==**Scale** by 20%==`), and one still open at the end (a reply mid-stream) is shown highlighted.

interface Node {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName?: string };
}

const SKIP = new Set(["code", "inlineCode", "html", "math", "inlineMath"]);

function markInline(children: Node[]): Node[] {
  const out: Node[] = [];
  let open: Node[] | null = null;
  const close = () => {
    if (open?.length) out.push({ type: "highlight", data: { hName: "mark" }, children: open });
    open = null;
  };
  children.forEach((child, at) => {
    if (child.type !== "text" || !child.value?.includes("==")) {
      (open ?? out).push(child);
      return;
    }
    const pieces = child.value.split("==");
    pieces.forEach((piece, i) => {
      if (i > 0) {
        if (open) close();
        else {
          // Opens a mark only when text follows directly; "a == b" stays as written.
          const next = piece || (i === pieces.length - 1 && children[at + 1] ? "x" : "");
          if (next && !/^\s/.test(next)) open = [];
          else out.push({ type: "text", value: "==" });
        }
      }
      if (piece) (open ?? out).push({ type: "text", value: piece });
    });
  });
  close();
  return out;
}

function walk(node: Node) {
  if (!node.children || SKIP.has(node.type)) return;
  node.children.forEach(walk);
  if (node.children.some((c) => c.type === "text" && c.value?.includes("=="))) node.children = markInline(node.children);
}

export function remarkHighlight() {
  return (tree: Node) => walk(tree);
}

/** The same text without the marks (for copying). */
export const stripHighlights = (text: string) => text.replace(/==(\S(?:[^\n]*?\S)?)==/g, "$1");
