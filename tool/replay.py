"""Replay study: evaluate every corpus candidate of a system under all policies and the three oracles.
Usage: python3 tool/replay.py SYSTEM [--jobs N]   -> results/replay_SYSTEM.json"""
import os, sys, json, argparse, multiprocessing as mp
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from model import load_system
import aae, corpus

def _init(name):
    global S, BASE, DG
    S = load_system(os.path.join(HERE, "..", "systems", name))
    BASE, DG = aae.baseline(S)

def _run(c):
    r = aae.evaluate(S, c, BASE, DG)
    return r

def candidates(S):
    C = corpus.generate(S, aae.read_files(S))
    if S["name"] == "ctrl":
        import handwritten_ctrl
        C += handwritten_ctrl.handwritten(aae.read_files(S))
    for c in C:
        c["auth"] = {k: sorted(v) for k, v in c["auth"].items()}
    return C

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("system"); ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    S = load_system(os.path.join(HERE, "..", "systems", args.system))
    C = candidates(S)
    out = os.path.join(HERE, "..", "results", f"replay_{args.system}.json")
    res = []
    with mp.Pool(args.jobs, initializer=_init, initargs=(args.system,)) as pool:
        for i, r in enumerate(pool.imap_unordered(_run, C)):
            res.append(r)
            print(i, r["id"], r.get("truth"), {p: r[p]["accept"] for p in aae.POLICIES}, flush=True)
    res.sort(key=lambda r: r["id"])
    json.dump(res, open(out, "w"), indent=1, default=list)
