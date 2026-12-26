"""Minimal Markdown emphasis for text items and panel labels.

``*italic*``, ``**bold**`` and ``***bold italic***``, following the
CommonMark rules for ``*`` closely enough for figure text:

* A run of stars opens emphasis only if it is followed by a non-space
  character, and closes it only if it follows one, so a lone star (as in
  ``p < 0.05 *``) stays a star.
* ``\\*`` is a literal star.
* Stars inside mathtext (``$...$``) are left alone.

Emphasis does not continue across line breaks.  No Qt, no matplotlib here.
"""

__all__ = ['parse_line', 'parse', 'has_markup', 'split_math', 'to_latex']


def _math_spans(line):
    """``[(start, end)]`` of the ``$...$`` parts, if matplotlib would see math."""
    dollars = [i for i, c in enumerate(line) if c == '$' and (i == 0 or line[i - 1] != '\\')]
    if not dollars or len(dollars) % 2:
        return []
    return [(dollars[k], dollars[k + 1] + 1) for k in range(0, len(dollars), 2)]


def split_math(text):
    """Split ``text`` into ``[(piece, is_math)]``, math pieces keeping their ``$``."""
    out = []
    pos = 0
    for a, b in _math_spans(text):
        if a > pos:
            out.append((text[pos:a], False))
        out.append((text[a:b], True))
        pos = b
    if pos < len(text):
        out.append((text[pos:], False))
    return out


def parse_line(line):
    """Split one line into runs ``[(text, bold, italic)]``.

    Adjacent pieces with the same style are merged; an empty line gives ``[]``.
    """
    # Tokens: [text, None] for text, or ['*', count, can_open, can_close, left_over].
    tokens = []
    buf = []
    math = _math_spans(line)
    n = len(line)
    i = 0

    def flush():
        if buf:
            tokens.append([''.join(buf), None])
            buf.clear()

    while i < n:
        span = next((s for s in math if s[0] == i), None)
        if span is not None:
            buf.append(line[span[0]:span[1]])
            i = span[1]
        elif line.startswith('\\*', i):
            buf.append('*')
            i += 2
        elif line[i] == '*':
            j = i
            while j < n and line[j] == '*':
                j += 1
            before = line[i - 1] if i > 0 else ' '
            after = line[j] if j < n else ' '
            flush()
            tokens.append(['*', j - i, not after.isspace(), not before.isspace(), j - i])
            i = j
        else:
            buf.append(line[i])
            i += 1
    flush()

    # Match closers with the nearest opener before them (CommonMark's
    # "process emphasis", without the rule of three).
    matches = []                 # (opener index, closer index, 1 = italic / 2 = bold)
    for ci, tok in enumerate(tokens):
        if tok[1] is None or not tok[3]:
            continue
        while tok[4] > 0:
            oi = next((k for k in range(ci - 1, -1, -1)
                       if tokens[k][1] is not None and tokens[k][2] and tokens[k][4] > 0), None)
            if oi is None:
                break
            k = 2 if tok[4] >= 2 and tokens[oi][4] >= 2 else 1
            tokens[oi][4] -= k
            tok[4] -= k
            matches.append((oi, ci, k))
            # Delimiters in between can no longer open anything.
            for t in range(oi + 1, ci):
                if tokens[t][1] is not None:
                    tokens[t][2] = False

    runs = []
    for t, tok in enumerate(tokens):
        text = tok[0] if tok[1] is None else '*' * tok[4]
        if not text:
            continue
        bold = any(k == 2 and o < t < c for o, c, k in matches)
        italic = any(k == 1 and o < t < c for o, c, k in matches)
        if runs and runs[-1][1:] == (bold, italic):
            runs[-1] = (runs[-1][0] + text, bold, italic)
        else:
            runs.append((text, bold, italic))
    return runs


def parse(text):
    """Runs of every line of ``text``: ``[[(text, bold, italic), ...], ...]``."""
    return [parse_line(line) for line in str(text).split('\n')]


def has_markup(text):
    """True if ``text`` would look different with the markup applied."""
    for line, runs in zip(str(text).split('\n'), parse(text)):
        if runs != ([(line, False, False)] if line else []):
            return True
    return False


def to_latex(runs, bold=False, italic=False):
    """LaTeX source for the runs of one line (for usetex).

    ``bold``/``italic`` apply to the whole line, e.g. from the text's font
    weight.  The text itself is passed through: it is already LaTeX.
    """
    out = []
    for text, b, i in runs:
        if i or italic:
            text = r'\textit{%s}' % text
        if b or bold:
            text = r'\textbf{%s}' % text
        out.append(text)
    return ''.join(out)
