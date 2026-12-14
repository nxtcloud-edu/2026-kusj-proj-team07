// UTF-8과 JSON 행의 경계가 전송 조각의 경계와 다를 수 있다.
export async function sendDialogue(path, payload, onText) {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 45000);
  try {
    const res = await fetch(path, {
      method: "POST", signal: abort.signal, body: JSON.stringify(payload),
      headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
    });
    if (!res.headers.get("content-type")?.includes("application/x-ndjson")) {
      return { ok: res.ok, status: res.status, body: await res.json() };
    }
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const {value,done} = await reader.read();
      buffer += decoder.decode(value,{stream:!done});
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const packet = JSON.parse(line);
        if (packet.event === "text" && typeof packet.delta === "string") onText(packet.delta);
        if (packet.event === "final") return {ok:packet.status===200, status:packet.status, body:packet.body};
        if (packet.event === "error") throw Error("상담을 마치지 못했어요.");
      }
      if (done) throw Error("응답이 끊겼어요.");
    }
  } finally { clearTimeout(timeout); }
}
