import fs from 'node:fs';
import path from 'node:path';

export function loadLeanBadgeMap(): Map<string, string> {
  const map = new Map<string, string>();
  try {
    const manifest = JSON.parse(
      fs.readFileSync(path.resolve(process.cwd(), 'src/data/verified_proofs.json'), 'utf-8')
    );
    for (const pf of manifest.proofs || []) {
      const pid = String(pf.problem_id || '');
      if (!pid) continue;
      const existing = map.get(pid);
      if (pf.tier === 2 || !existing) {
        map.set(pid, pf.tier === 2 ? 'Lean Optimal' : 'Lean Feasible');
      }
    }
  } catch {
    // Optional manifest
  }
  return map;
}
