/**
 * Assistant backend bridge.
 *
 * User text is POSTed to the Python API. In development Vite proxies `/api`
 * to localhost:8000; VITE_API_URL can point the browser at another API host.
 */

const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "");

export async function askAssistant(text: string): Promise<string> {
  const response = await fetch(`${API_URL ?? ""}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: text }),
  });
  const data = (await response.json().catch(() => ({}))) as { reply?: string; error?: string };
  if (!response.ok) throw new Error(data.error || `Assistant API error ${response.status}`);
  return data.reply?.trim() || "Sorry, I didn't get a reply.";
}
