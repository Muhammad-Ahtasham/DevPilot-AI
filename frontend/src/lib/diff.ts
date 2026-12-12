export type DiffLine = {
  kind: "add" | "del" | "context" | "hunk";
  text: string;
  oldNumber?: number;
  newNumber?: number;
};
export type DiffFile = { path: string; added: number; removed: number; lines: DiffLine[] };

/** Parse git's unified diff into files with numbered lines. */
export function parseDiff(diff: string): DiffFile[] {
  const files: DiffFile[] = [];
  let oldNumber = 0;
  let newNumber = 0;
  let inHunk = false;
  for (const raw of diff.split("\n")) {
    const header = raw.match(/^diff --git a\/(.+) b\/(.+)$/);
    if (header) {
      files.push({ path: header[2], added: 0, removed: 0, lines: [] });
      inHunk = false;
      continue;
    }
    const file = files[files.length - 1];
    if (!file) continue;
    const hunk = raw.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk) {
      oldNumber = Number(hunk[1]);
      newNumber = Number(hunk[2]);
      inHunk = true;
      file.lines.push({ kind: "hunk", text: raw });
    } else if (!inHunk) {
      continue;
    } else if (raw.startsWith("+")) {
      file.added += 1;
      file.lines.push({ kind: "add", text: raw.slice(1), newNumber: newNumber++ });
    } else if (raw.startsWith("-")) {
      file.removed += 1;
      file.lines.push({ kind: "del", text: raw.slice(1), oldNumber: oldNumber++ });
    } else if (raw.startsWith(" ")) {
      file.lines.push({
        kind: "context",
        text: raw.slice(1),
        oldNumber: oldNumber++,
        newNumber: newNumber++,
      });
    }
  }
  return files;
}
