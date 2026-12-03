export async function queryAgent(sessionId, query) {
  const res = await fetch("/agent/query", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({session_id: sessionId, query})
  });
  if (!res.ok) throw new Error(`Agent request failed (${res.status}).`);
  return res.json();
}
