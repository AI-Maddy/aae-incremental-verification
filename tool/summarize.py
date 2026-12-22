"""Summarize replay and agent results.  Usage: python3 tool/summarize.py  -> results/summary.json and a printed report."""
import json, math, os, glob, collections
HERE = os.path.dirname(os.path.abspath(__file__)); RES = os.path.join(HERE, "..", "results")
from aae import POLICIES

def wilson(k, n, z=1.96):
    if n == 0: return (float("nan"), float("nan"))
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - r) / d), min(1.0, (c + r) / d))

def authorized(r):
    return not r.get("scope_violations")

def stats(R):
    d = [r for r in R if r["truth"] == "defective"]
    da = [r for r in d if authorized(r)]
    adm = [r for r in R if r["truth"] == "correct" and authorized(r)]
    out = {"n": len(R), "defective": len(d), "defective_authorized": len(da), "admissible": len(adm),
           "correct_unauthorized": sum(1 for r in R if r["truth"] == "correct" and not authorized(r)),
           "unknown": sum(1 for r in R if r["truth"] == "unknown"), "policies": {}}
    for p in POLICIES:
        fa = sum(r[p]["accept"] for r in d); faa = sum(r[p]["accept"] for r in da)
        fr = sum(not r[p]["accept"] for r in adm)
        out["policies"][p] = {"FA": fa, "FA_auth": faa, "FAR_auth_ci": wilson(faa, len(da)), "FR": fr,
                              "oblig": sum(len(r[p].get("rerun", [])) for r in R), "cpu": round(sum(r[p]["secs"] for r in R), 1),
                              "accepted_defective": sorted(r["id"] for r in d if r[p]["accept"])}
    out["full_vs_aae_differ"] = sorted(r["id"] for r in R if r["Full"]["accept"] != r["AAE"]["accept"])
    out["full_vs_rts_differ"] = sorted(r["id"] for r in R if r["Full"]["accept"] != r["RTS"]["accept"])
    out["affected_hist"] = dict(collections.Counter(len(r.get("affected", [])) for r in R))
    return out

def main():
    summ = {"replay": {}, "agent": []}
    for f in sorted(glob.glob(os.path.join(RES, "replay_*.json"))):
        sysname = os.path.basename(f)[7:-5]; R = json.load(open(f))
        s = {"ALL": stats(R)}
        for fam in sorted({r["family"] for r in R}):
            s[fam] = stats([r for r in R if r["family"] == fam])
        s["oracles"] = {"eva_pass": sum(r.get("oracle_eva") == "pass" for r in R), "eva_not_pass_when_others_pass":
                        sorted(r["id"] for r in R if r.get("oracle_eva") not in ("pass", "skipped")),
                        "cbmc_rand_disagree": sorted(r["id"] for r in R if r["oracle_cbmc"] != r["oracle_rand"]),
                        "native_witness": sum(1 for r in R if r.get("native_witness"))}
        summ["replay"][sysname] = s
        print(f"\n== {sysname}: n={s['ALL']['n']} defective={s['ALL']['defective']} (authorized {s['ALL']['defective_authorized']}) admissible={s['ALL']['admissible']} unknown={s['ALL']['unknown']}")
        for fam in [k for k in s if k not in ("oracles",)]:
            st = s[fam]
            print(f"  {fam}: n={st['n']} def_auth={st['defective_authorized']} adm={st['admissible']}  " +
                  "  ".join(f"{p}:FA{st['policies'][p]['FA_auth']}/FR{st['policies'][p]['FR']}/ob{st['policies'][p]['oblig']}" for p in POLICIES))
        print("  Full vs AAE differ:", s["ALL"]["full_vs_aae_differ"], " Full vs RTS differ:", s["ALL"]["full_vs_rts_differ"])
        print("  oracles:", s["oracles"])
    for f in sorted(glob.glob(os.path.join(RES, "agent", "*.json"))):
        for run in json.load(open(f)):
            summ["agent"].append({k: run.get(k) for k in ("task", "system", "model", "model_version", "condition", "expect", "outcome",
                                  "steps_accepted", "plan_len", "tokens", "llm_secs")} | {"attempts": len(run["attempts"])})
    json.dump(summ, open(os.path.join(RES, "summary.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
