// Which words changed between two texts: [{ kind: "same" | "added" | "removed", text }].
// Joining the same and added parts gives the new text, exactly, line breaks included.
const MAX_CELLS = 6_000_000; // beyond this (about 2,400 words each) it would stall the page

export function wordDiff(before, after) {
  const a = before.match(/\s+|\S+/g) || [];
  const b = after.match(/\s+|\S+/g) || [];
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const x = a.slice(start, a.length - end);
  const y = b.slice(start, b.length - end);

  const parts = [];
  const push = (kind, text) => {
    if (!text) return;
    if (parts.at(-1)?.kind === kind) parts.at(-1).text += text;
    else parts.push({ kind, text });
  };
  push("same", a.slice(0, start).join(""));
  if (x.length * y.length > MAX_CELLS) {
    push("removed", x.join(""));
    push("added", y.join(""));
  } else {
    // Longest common run of words, worked out from the end so it can be read off from the start.
    const width = y.length + 1;
    const longest = new Uint16Array((x.length + 1) * width);
    for (let i = x.length - 1; i >= 0; i -= 1) {
      for (let j = y.length - 1; j >= 0; j -= 1) {
        longest[i * width + j] = x[i] === y[j]
          ? longest[(i + 1) * width + j + 1] + 1
          : Math.max(longest[(i + 1) * width + j], longest[i * width + j + 1]);
      }
    }
    let i = 0;
    let j = 0;
    while (i < x.length || j < y.length) {
      if (i < x.length && j < y.length && x[i] === y[j]) { push("same", x[i]); i += 1; j += 1; }
      else if (i < x.length && (j === y.length || longest[(i + 1) * width + j] >= longest[i * width + j + 1])) { push("removed", x[i]); i += 1; }
      else { push("added", y[j]); j += 1; }
    }
  }
  push("same", a.slice(a.length - end).join(""));
  return parts;
}
