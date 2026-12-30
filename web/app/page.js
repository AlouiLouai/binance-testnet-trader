import { getSnapshot } from "../lib/snapshot";
import Dashboard from "./dashboard";

export const dynamic = "force-dynamic";

export default async function Page() {
  return <Dashboard initial={await getSnapshot()} now={Date.now() / 1000} />;
}
