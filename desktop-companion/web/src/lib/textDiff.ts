export interface DiffSegment {
  text: string;
  changed: boolean;
  isNewline?: boolean;
}

export interface WordDiffResult {
  before: DiffSegment[];
  after: DiffSegment[];
  changedCount: number;
  hasNewlineChange: boolean;
}

const MAX_LCS_TOKENS = 180;

/**
 * Splits text into word, punctuation, whitespace, and newline tokens while
 * preserving exact Unicode NFC characters and visible line breaks (`\n`).
 */
export function tokenizeForDiff(input: string): string[] {
  const normalized = (input ?? '').normalize('NFC').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  if (!normalized) return [];
  return normalized.match(/\n|[^\S\n]+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu) ?? [];
}

/**
 * Ignores only a single trailing ASCII space injected by `append_trailing_space`
 * so untouched sentences are not falsely highlighted as modified.
 */
export function normalizeTrailingSpace(text: string): string {
  return (text ?? '').normalize('NFC').replace(/\r\n/g, '\n').replace(/\r/g, '\n').replace(/[ \t]+$/g, '');
}

export function hasMeaningfulChange(before: string, after: string): boolean {
  return normalizeTrailingSpace(before) !== normalizeTrailingSpace(after);
}

function mergeSegments(segments: DiffSegment[]): DiffSegment[] {
  const merged: DiffSegment[] = [];
  for (const seg of segments) {
    if (!seg.text) continue;
    const prev = merged[merged.length - 1];
    if (prev && prev.changed === seg.changed && !prev.isNewline && !seg.isNewline) {
      prev.text += seg.text;
    } else {
      merged.push({ ...seg });
    }
  }
  return merged;
}

function makeSeg(token: string, changed: boolean): DiffSegment {
  if (token === '\n') {
    return { text: '\n', changed, isNewline: true };
  }
  return { text: token, changed };
}

/**
 * Computes a compact word-level diff highlighting ONLY modified tokens between
 * `beforeText` and `afterText`. Falls back safely to prefix/suffix diffing when
 * a very long utterance exceeds `MAX_LCS_TOKENS`.
 */
export function computeWordDiff(beforeText: string, afterText: string): WordDiffResult {
  const aClean = normalizeTrailingSpace(beforeText);
  const bClean = normalizeTrailingSpace(afterText);

  if (aClean === bClean) {
    const tokens = tokenizeForDiff(aClean).map((t) => makeSeg(t, false));
    return {
      before: mergeSegments(tokens),
      after: mergeSegments(tokens),
      changedCount: 0,
      hasNewlineChange: false,
    };
  }

  const a = tokenizeForDiff(aClean);
  const b = tokenizeForDiff(bClean);

  let prefix = 0;
  while (prefix < a.length && prefix < b.length && a[prefix] === b[prefix]) {
    prefix++;
  }

  let suffix = 0;
  while (
    suffix < a.length - prefix &&
    suffix < b.length - prefix &&
    a[a.length - 1 - suffix] === b[b.length - 1 - suffix]
  ) {
    suffix++;
  }

  const midA = a.slice(prefix, a.length - suffix);
  const midB = b.slice(prefix, b.length - suffix);

  const beforeOut: DiffSegment[] = [];
  const afterOut: DiffSegment[] = [];

  for (let i = 0; i < prefix; i++) {
    beforeOut.push(makeSeg(a[i], false));
    afterOut.push(makeSeg(b[i], false));
  }

  let changedCount = 0;
  let hasNewlineChange = false;

  if (midA.length === 0 && midB.length === 0) {
    // No middle differences
  } else if (midA.length > MAX_LCS_TOKENS || midB.length > MAX_LCS_TOKENS) {
    for (const t of midA) {
      beforeOut.push(makeSeg(t, true));
      if (t === '\n') hasNewlineChange = true;
      if (t.trim() !== '' || t === '\n') changedCount++;
    }
    for (const t of midB) {
      afterOut.push(makeSeg(t, true));
      if (t === '\n') hasNewlineChange = true;
      if (t.trim() !== '' || t === '\n') changedCount++;
    }
  } else {
    const m = midA.length;
    const n = midB.length;
    const dp: number[][] = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        if (midA[i] === midB[j]) {
          dp[i][j] = 1 + dp[i + 1][j + 1];
        } else {
          dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
        }
      }
    }

    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (midA[i] === midB[j]) {
        beforeOut.push(makeSeg(midA[i], false));
        afterOut.push(makeSeg(midB[j], false));
        i++;
        j++;
      } else if (dp[i + 1][j] >= dp[i][j + 1]) {
        beforeOut.push(makeSeg(midA[i], true));
        if (midA[i] === '\n') hasNewlineChange = true;
        if (midA[i].trim() !== '' || midA[i] === '\n') changedCount++;
        i++;
      } else {
        afterOut.push(makeSeg(midB[j], true));
        if (midB[j] === '\n') hasNewlineChange = true;
        if (midB[j].trim() !== '' || midB[j] === '\n') changedCount++;
        j++;
      }
    }
    while (i < m) {
      beforeOut.push(makeSeg(midA[i], true));
      if (midA[i] === '\n') hasNewlineChange = true;
      if (midA[i].trim() !== '' || midA[i] === '\n') changedCount++;
      i++;
    }
    while (j < n) {
      afterOut.push(makeSeg(midB[j], true));
      if (midB[j] === '\n') hasNewlineChange = true;
      if (midB[j].trim() !== '' || midB[j] === '\n') changedCount++;
      j++;
    }
  }

  for (let i = a.length - suffix; i < a.length; i++) {
    beforeOut.push(makeSeg(a[i], false));
  }
  for (let i = b.length - suffix; i < b.length; i++) {
    afterOut.push(makeSeg(b[i], false));
  }

  return {
    before: mergeSegments(beforeOut),
    after: mergeSegments(afterOut),
    changedCount,
    hasNewlineChange,
  };
}
