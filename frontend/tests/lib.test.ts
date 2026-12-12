import assert from "node:assert/strict";
import { test } from "node:test";
import { parseDiff } from "../src/lib/diff.ts";
import { parseEvents } from "../src/lib/sse.ts";

test("parseDiff numbers lines and counts changes", () => {
  const [file] = parseDiff(
    "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n keep\n-old\n+new\n",
  );
  assert.equal(file.path, "a.py");
  assert.deepEqual([file.added, file.removed], [1, 1]);
  assert.equal(file.lines.at(-1)?.newNumber, 2);
});

test("parseDiff keeps added lines that look like headers", () => {
  const [file] = parseDiff("diff --git a/a b/a\n@@ -0,0 +1 @@\n+++ counter\n");
  assert.equal(file.lines.at(-1)?.text, "++ counter");
});

test("parseEvents keeps the incomplete tail", () => {
  const { events, rest } = parseEvents('id: 1\ndata: {"a":1}\n\n: keep-alive\n\ndata: par');
  assert.equal(events.length, 1);
  assert.equal(events[0].id, "1");
  assert.equal(rest, "data: par");
});
