"""Bounded, offline Markdown for the sealed Chat and Dot boards."""

from functools import lru_cache

from markdown_it import MarkdownIt

_MAX_TEXT = 24_000
_MAX_NODES = 3_000
_PARSER = MarkdownIt("commonmark", {"html": False, "maxNesting": 20}).enable(["table", "strikethrough"])
_TAGS = frozenset(
    [
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "strong",
        "em",
        "s",
        "ul",
        "ol",
        "li",
        "blockquote",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
    ]
)


def markdown_blocks(text: str) -> tuple:
    """Return a JSON-serializable immutable tree; carries no HTML or destinations."""
    if not isinstance(text, str) or not text:
        return ()
    bounded = text[:_MAX_TEXT]
    try:
        return _parse(bounded)
    except (RecursionError, ValueError):
        return (("text", bounded),)


@lru_cache(maxsize=112)
def _parse(text: str) -> tuple:
    root = []
    stack = [root]
    budget = _MAX_NODES

    def visit(tokens):
        nonlocal budget
        for token in tokens:
            if budget <= 0:
                return
            budget -= 1
            kind, tag = token.type, token.tag
            parent = stack[-1]
            if kind == "inline":
                visit(token.children or ())
            elif kind in {"text", "image", "html_inline", "html_block"}:
                parent.append(("text", token.content))
            elif kind == "softbreak":
                parent.append(("text", "\n"))
            elif kind in {"hardbreak", "hr"}:
                parent.append((kind,))
            elif kind == "code_inline":
                parent.append(("code", token.content))
            elif kind in {"fence", "code_block"}:
                language = token.info.strip().split(maxsplit=1)[:1]
                parent.append(("pre", token.content, language[0][:40] if language else ""))
            elif tag in _TAGS and token.nesting == 1:
                node = [tag, []]
                if tag == "ol":
                    try:
                        node.append(min(999_999_999, int(token.attrGet("start") or 1)))
                    except (TypeError, ValueError):
                        node.append(1)
                parent.append(node)
                stack.append(node[1])
            elif tag in _TAGS and token.nesting == -1 and len(stack) > 1:
                stack.pop()
            # Links deliberately leave only their readable inline label and formatting.

    visit(_PARSER.parse(text))
    if budget <= 0:
        root.append(("p", [("text", "This formatted preview was shortened.")]))
    return _freeze(root)


def _freeze(nodes) -> tuple:
    return tuple(
        (node[0], _freeze(node[1]), *node[2:]) if len(node) > 1 and isinstance(node[1], list) else tuple(node)
        for node in nodes
    )


MARKDOWN_RENDER_SCRIPT = r"""(container, blocks) => {
  const allowed = new Set('p h1 h2 h3 h4 h5 h6 strong em s ul ol li blockquote table thead tbody tr th td'
    .split(' '));
  const fragment = document.createDocumentFragment();
  const makeCode = (value, language) => {
    const card = document.createElement('div');
    card.className = 'code naadan-md-code';
    const header = document.createElement('div');
    header.className = 'ct';
    header.textContent = language || 'Code';
    const pre = document.createElement('pre');
    const code = document.createElement('code');
    code.textContent = value;
    pre.append(code);
    card.append(header, pre);
    return card;
  };
  let remaining = 3000;
  const draw = (parent, nodes, depth) => {
    if (!Array.isArray(nodes) || depth > 24) return;
    for (const row of nodes) {
      if (!Array.isArray(row) || --remaining < 0) break;
      const [tag, content, meta] = row;
      if (tag === 'text') {
        if (typeof content === 'string') parent.append(document.createTextNode(content));
      } else if (tag === 'pre' && typeof content === 'string') {
        parent.append(makeCode(content, typeof meta === 'string' ? meta : ''));
      } else if (tag === 'hardbreak' || tag === 'hr') {
        parent.append(document.createElement(tag === 'hr' ? 'hr' : 'br'));
      } else if (tag === 'code' && typeof content === 'string') {
        const inline = document.createElement('code');
        inline.textContent = content;
        parent.append(inline);
      } else if (allowed.has(tag)) {
        const n = document.createElement(tag);
        if (tag === 'ol' && Number.isSafeInteger(meta)) n.start = meta;
        draw(n, content, depth + 1);
        if (tag === 'table') {
          const scroll = document.createElement('div');
          scroll.className = 'naadan-md-table';
          scroll.append(n);
          parent.append(scroll);
        } else parent.append(n);
      }
    }
  };
  draw(fragment, blocks, 0);
  container.classList.add('naadan-markdown');
  container.replaceChildren(fragment);
}"""

MARKDOWN_CSS = """
.naadan-markdown { min-width: 0; white-space: normal; overflow-wrap: anywhere; }
.naadan-markdown :is(p, ul, ol, blockquote, hr) { margin: .65em 0; }
.naadan-markdown :is(h1,h2,h3,h4,h5,h6) { line-height: 1.35; margin: 1em 0 .45em; font-weight: 650; }
.naadan-markdown h1 { font-size: 1.6em; }
.naadan-markdown h2 { font-size: 1.4em; }
.naadan-markdown h3 { font-size: 1.22em; }
.naadan-markdown :is(h4,h5,h6) { font-size: 1.08em; }
.naadan-markdown :first-child { margin-top: 0; }
.naadan-markdown :last-child { margin-bottom: 0; }
.naadan-markdown :is(ul, ol) { padding-inline-start: 1.5em; }
.naadan-markdown ul { list-style: disc; }
.naadan-markdown ol { list-style: decimal; }
.naadan-markdown blockquote { border-inline-start: 3px solid var(--bd); padding-inline-start: .8em; }
.naadan-markdown :not(pre) > code { background: var(--hd, var(--soft, var(--bd))); border-radius: 4px;
  padding: .08em .3em; font-family: 'JetBrains Mono', monospace; }
.naadan-markdown .naadan-md-code pre { max-width: 100%; overflow: auto; white-space: pre; }
.naadan-markdown .naadan-md-code pre code { padding: 0; }
.naadan-markdown .naadan-md-table { max-width: 100%; overflow: auto; margin: .7em 0; }
.naadan-markdown table { border-collapse: collapse; text-align: start; }
.naadan-markdown :is(th, td) { border: 1px solid var(--bd); padding: .45em .7em; text-align: start; }
"""
