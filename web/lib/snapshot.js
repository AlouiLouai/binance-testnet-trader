import { readFile } from "node:fs/promises";

// Hosted: free Upstash storage. On the laptop: the file the bot writes.
export async function getSnapshot() {
  const url = process.env.UPSTASH_REDIS_REST_URL || process.env.KV_REST_API_URL;
  const token = process.env.UPSTASH_REDIS_REST_TOKEN || process.env.KV_REST_API_TOKEN;
  try {
    if (url && token) {
      const res = await fetch(`${url.replace(/\/$/, "")}/get/bot-snapshot`, {
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
      const { result } = await res.json();
      return result ? JSON.parse(result) : null;
    }
    const file = process.env.SNAPSHOT_FILE || "../engine/data/snapshot.json";
    return JSON.parse(await readFile(/* turbopackIgnore: true */ file, "utf8"));
  } catch {
    return null;
  }
}
