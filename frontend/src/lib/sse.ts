export type ServerEvent = { event: string; data: string; id?: string };

/** Incrementally parse a Server-Sent Events buffer; returns complete events and the remainder. */
export function parseEvents(buffer: string): { events: ServerEvent[]; rest: string } {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events: ServerEvent[] = [];
  for (const block of blocks) {
    const event: ServerEvent = { event: "message", data: "" };
    for (const line of block.split("\n")) {
      if (line.startsWith("data: ")) event.data += line.slice(6);
      else if (line.startsWith("event: ")) event.event = line.slice(7);
      else if (line.startsWith("id: ")) event.id = line.slice(4);
    }
    if (event.data) events.push(event);
  }
  return { events, rest };
}
