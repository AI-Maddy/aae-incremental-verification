"""Audit of the agent study: every logged candidate is evaluated under all policies against the baseline it was proposed on,
and labelled by the three oracles; every run's final baseline is labelled too.
Usage: python3 tool/agent_audit.py [MODEL,MODEL]  -> results/agent_audit.json"""
import os, sys, json, glob, multiprocessing as mp
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from model import load_system
import aae

def _job(job):
    kind, sysname, cid, base_files, files, auth = job
    S = load_system(os.path.join(HERE, "..", "systems", sysname))
    base, dg = aae.baseline(S, base_files, check=False)
    nf = dict(base_files); nf.update(files)
    r = aae.evaluate(S, {"id": cid, "family": kind, "request": "", "auth": auth, "files": nf}, base, dg)
    return r

def main():
    models = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    jobs = []
    for f in sorted(glob.glob(os.path.join(HERE, "..", "results", "agent", "*.json"))):
        for run in json.load(open(f)):
            if models and run["model"] not in models:
                continue
            for a in run["attempts"]:
                if a["kind"] == "candidate":
                    auth = a["footprint"] if a["authorized"] else {"code": [], "contract": [], "config": []}
                    jobs.append(("attempt", run["system"], a["id"], a["base_files"], a["files"], auth))
            S = load_system(os.path.join(HERE, "..", "systems", run["system"]))
            orig = aae.read_files(S)
            if run["final_files"] != orig:
                jobs.append(("final", run["system"], f"{run['model']}/{run['condition']}/{run['task']}/final", orig, run["final_files"],
                             {"code": [], "contract": [], "config": []}))
    with mp.Pool(4) as pool:
        res = pool.map(_job, jobs)
    json.dump(res, open(os.path.join(HERE, "..", "results", "agent_audit.json"), "w"), indent=1, default=list)
    print(len(res), "audited")

if __name__ == "__main__":
    main()
