import "server-only";
import { connectRequest, type ConnectState } from "./connect";
import { activeOrganizationId, currentUser } from "./server";

const github = "https://api.github.com/repos/mateomaralcantara/captia";

type Check = { name: string; status: string; conclusion: string | null };
type Deployment = { context: string; state: string };

export async function releaseChecks(revision: string | undefined) {
  if (!revision || !/^[0-9a-f]{7,40}$/i.test(revision)) return null;
  async function read<T>(suffix: string): Promise<T | null> {
    try {
      const response = await fetch(`${github}/commits/${revision}/${suffix}`, {
        headers: { Accept: "application/vnd.github+json" },
        next: { revalidate: 120 },
        signal: AbortSignal.timeout(4000),
      });
      return response.ok ? await response.json() as T : null;
    } catch {
      return null;
    }
  }
  const [checks, deployments] = await Promise.all([
    read<{ check_runs: Check[] }>("check-runs"),
    read<{ statuses: Deployment[] }>("status"),
  ]);
  return {
    checks: checks?.check_runs ?? null,
    deployments: deployments?.statuses.filter(({ context }) => context.startsWith("Vercel")) ?? null,
  };
}

export async function continuityState() {
  try {
    const me = await currentUser();
    const org = await activeOrganizationId(me);
    if (!org || (me.mfaRequiredForAdmins && me.aal !== "aal2")) return null;
    const { devices, jobs }: ConnectState = await connectRequest(org);
    // The API marks an unrenewed job as expired after 45 seconds.
    const recent = Date.now() - 45_000;
    return {
      devices: devices.filter(device => device.last_seen && Date.parse(device.last_seen) >= recent).length,
      active: jobs.filter(job => job.status === "running" || job.status === "cancelling").length,
      pending: jobs.filter(job => job.status === "queued").length,
    };
  } catch {
    return null;
  }
}
