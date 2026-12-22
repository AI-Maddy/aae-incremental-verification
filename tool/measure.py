"""Size of each system and its contracts, and the CPU cost of AAE's own analysis (call graph, macro table, digests) per candidate.
Usage: python3 tool/measure.py -> results/measure.json"""
import os, sys, json, resource, time, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from model import load_system
import aae, corpus

def cpu():
    a, b = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return a.ru_utime + a.ru_stime + b.ru_utime + b.ru_stime

out = {}
for name in ("ctrl", "tmon"):
    S = load_system(os.path.join(HERE, "..", "systems", name))
    src = open(os.path.join(S["dir"], S["src"])).read().splitlines()
    code = [l for l in src if l.strip()]
    ctr = [l for l in code if l.lstrip().startswith("__CPROVER_")]
    files = aae.read_files(S)
    C = corpus.generate(S, files)
    secs = []
    for c in C:
        td = tempfile.mkdtemp(); aae.materialize(S, c["files"], td)
        t0 = cpu(); a = aae.analyze(S, td)
        if a["cg"] is not None and all(f in a["funcs"] for f in S["funcs"]):
            aae.digests(S, a, a["cg"])
        secs.append(cpu() - t0); shutil.rmtree(td)
    secs.sort()
    out[name] = {"functions": len(S["funcs"]), "nonblank_lines": len(code), "contract_lines": len(ctr),
                 "config_lines": len([l for l in files["config.h"].splitlines() if l.startswith("#define")]),
                 "analysis_cpu_median": round(secs[len(secs) // 2], 3), "analysis_cpu_max": round(secs[-1], 3), "n": len(secs)}
    print(name, out[name], flush=True)
json.dump(out, open(os.path.join(HERE, "..", "results", "measure.json"), "w"), indent=1)
