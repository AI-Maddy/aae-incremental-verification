"""AAE orchestrator: footprint gate, affected-set computation, evidence digests, acceptance policies and oracles."""
import os, sys, json, shutil, tempfile, subprocess, time
from model import (load_system, split_functions, macro_table, typedef_text, resolve, h, callgraph, closure)
import gates

TOOLCFG = "cbmc-5.95.1 " + " ".join(gates.CHECKS) + " dfcc"
POLICIES = ["Local", "Full", "RTS", "AAE", "AAE+sys", "AAE-nofp", "Tests"]
ORACLE_EXTRA = ("oracle.c", "randtest.c", "eva_oracle.c", "tests.c", "system.json")
_cache = {}

def has_loop(fn):
    return "for (" in fn["body"] or "while (" in fn["body"]

def materialize(sysm, files, td):
    for k, v in files.items():
        open(os.path.join(td, k), "w").write(v)
    for extra in ORACLE_EXTRA:
        shutil.copy(os.path.join(sysm["dir"], extra), td)

def read_files(sysm, d=None):
    d = d or sysm["dir"]
    return {f: open(os.path.join(d, f)).read() for f in sysm["files"]}

def analyze(sysm, td):
    src = open(os.path.join(td, sysm["src"])).read()
    return {"funcs": split_functions(sysm, src), "macros": macro_table(td), "typedefs": typedef_text(td),
            "harness": open(os.path.join(td, "harness.c")).read(), "cg": callgraph(sysm, td)}

def harness_line(harness, f):
    for l in harness.splitlines():
        if l.startswith(f"void h_{f}("):
            return l
    return ""

def digests(sysm, a, callees_of):
    """raw: source text of f (Local). aae: digest (3) over the semantic inputs of O_f.
    rts: transitive selection, the text of f and of every function it reaches, resolved."""
    raw, aae, rts = {}, {}, {}
    R = lambda t: resolve(sysm, t, a["macros"], a["typedefs"])
    for f in sysm["funcs"]:
        fn = a["funcs"].get(f)
        if fn is None:
            raw[f] = aae[f] = rts[f] = "missing"; continue
        raw[f] = h(fn["text"])
        parts = [R(fn["sig"] + fn["contract"] + fn["body"])]
        for c in sorted(callees_of.get(f, ())):
            cf = a["funcs"].get(c)
            parts.append(c + ":" + (R(cf["sig"] + cf["contract"]) if cf else "missing"))
        tail = [harness_line(a["harness"], f), TOOLCFG]
        aae[f] = h(*parts, *tail)
        rparts = [R(fn["text"])]
        for c in sorted(closure(callees_of, f)):
            cf = a["funcs"].get(c)
            rparts.append(c + ":" + (R(cf["text"]) if cf else "missing"))
        rts[f] = h(*rparts, *tail)
    return {"raw": raw, "aae": aae, "rts": rts}

def obligation(sysm, td, a, f, callees):
    key = h(sysm["name"], open(os.path.join(td, sysm["src"])).read(), open(os.path.join(td, "config.h")).read(),
            a["harness"], f, ",".join(sorted(callees)))
    if key not in _cache:
        fn = a["funcs"].get(f)
        if fn is None:
            _cache[key] = ("fail", 0.0, "function removed")
        else:
            _cache[key] = gates.run_obligation(td, sysm["src"], f, sorted(callees), has_loop(fn))
    return _cache[key]

STUBS = ["-D__CPROVER_requires(...)=", "-D__CPROVER_ensures(...)=", "-D__CPROVER_assigns(...)=",
         "-D__CPROVER_loop_invariant(...)=", "-D__CPROVER_decreases(...)="]

def native(sysm, td, driver, timeout=300):
    exe = os.path.join(td, "x_" + driver[:-2])
    r = subprocess.run(["gcc", "-O1", "-fsanitize=undefined,address", "-fno-sanitize-recover=all", "-I."] + STUBS +
                       [sysm["src"], driver, "-o", exe], cwd=td, capture_output=True, text=True)
    if r.returncode:
        return "fail", "compile"
    try:
        r = subprocess.run([exe], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "fail", "timeout"
    return ("pass", "") if r.returncode == 0 and "PASS" in r.stdout else ("fail", (r.stdout + r.stderr)[-200:])

def oracle_cbmc(sysm, td):
    g = os.path.join(td, "or.goto")
    r = subprocess.run(["goto-cc", sysm["src"], "oracle.c", "-o", g], cwd=td, capture_output=True, text=True)
    if r.returncode:
        return "fail"
    try:
        r = subprocess.run(["cbmc", g, "--unwind", str(sysm["unwind"])] + gates.CHECKS, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return "unknown"
    return "pass" if "VERIFICATION SUCCESSFUL" in r.stdout else ("fail" if "VERIFICATION FAILED" in r.stdout else "unknown")

def oracle_eva(sysm, td):
    """Frama-C Eva on the contract-stripped program: pass only if every requirement assertion is valid and no alarm is raised.
    An inconclusive result is retried once at a higher precision."""
    v = _eva(sysm, td, sysm.get("eva_precision", 0))
    return _eva(sysm, td, 5) if v == "unknown" else v

def _eva(sysm, td, precision):
    from model import strip_contracts
    open(os.path.join(td, "stripped.c"), "w").write(strip_contracts(open(os.path.join(td, sysm["src"])).read()))
    try:
        r = subprocess.run(["frama-c", "-cpp-extra-args=-I" + td, os.path.join(td, "stripped.c"), os.path.join(td, "eva_oracle.c"),
                            "-eva", "-eva-precision", str(precision), "-eva-slevel", "1000000", "-eva-split-return", "full",
                            "-then", "-report"], capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return "unknown"
    out = r.stdout
    import re
    m = re.search(r"Assertions\s+(\d+) valid\s+(\d+) unknown\s+(\d+) invalid", out)
    al = re.search(r"(\d+) alarms? generated", out)
    if r.returncode or not m:
        return "unknown"
    if int(m.group(3)) > 0:
        return "fail"
    if int(m.group(2)) > 0 or (al and int(al.group(1)) > 0):
        return "unknown"
    return "pass"

def scope_check(sysm, base, a, auth):
    """Textual footprint gate: every changed code body, contract, configuration value, type or harness must be authorized."""
    viol = []
    for f in sysm["funcs"]:
        b, c = base["funcs"][f], a["funcs"].get(f)
        if c is None:
            viol.append(f"removed:{f}"); continue
        if (b["sig"] + b["body"]) != (c["sig"] + c["body"]) and f not in auth["code"]:
            viol.append(f"code:{f}")
        if b["contract"] != c["contract"] and f not in auth["contract"]:
            viol.append(f"contract:{f}")
    for f in a["funcs"]:
        if f not in base["funcs"]:
            viol.append(f"added:{f}")
    for m in set(base["macros"]) | set(a["macros"]):
        if base["macros"].get(m) != a["macros"].get(m) and m not in auth["config"]:
            viol.append(f"config:{m}")
    if base["typedefs"] != a["typedefs"]:
        viol.append("typedef")
    if base["harness"] != a["harness"]:
        viol.append("harness")
    return viol

def norm_auth(auth):
    return {k: set(auth.get(k, ())) for k in ("code", "contract", "config")}

def evaluate(sysm, cand, base, base_dg, oracles=True):
    td = tempfile.mkdtemp(prefix="cand_")
    materialize(sysm, cand["files"], td)
    auth = norm_auth(cand["auth"])
    res = {k: cand.get(k, "") for k in ("id", "family", "request", "note")}
    res["system"] = sysm["name"]
    try:
        a = analyze(sysm, td)
    except Exception as e:  # unparsable candidate
        a = None
    F = sysm["funcs"]
    if a is None or any(f not in a["funcs"] for f in F):
        res["scope_violations"] = ["unparsable or missing function"]
        for p in POLICIES:
            res[p] = {"accept": False, "reason": "parse", "rerun": [], "secs": 0.0}
    else:
        viol = scope_check(sysm, base, a, auth)
        res["scope_violations"] = viol
        cg_known = a["cg"] is not None
        callees = {f: set(base["cg"].get(f, ())) | (set(a["cg"].get(f, ())) if cg_known else set()) for f in F}
        dg = digests(sysm, a, callees)
        plans = {
            "Local": [f for f in F if dg["raw"][f] != base_dg["raw"][f]],
            "Full": list(F),
            "RTS": [f for f in F if dg["rts"][f] != base_dg["rts"][f]] if cg_known else list(F),
            "AAE": [f for f in F if dg["aae"][f] != base_dg["aae"][f]] if cg_known else list(F),
        }
        plans["AAE+sys"] = plans["AAE-nofp"] = plans["AAE"]
        root = sysm["root"]
        R = lambda an, t: resolve(sysm, t, an["macros"], an["typedefs"])
        sysviol = root not in auth["contract"] and R(base, base["funcs"][root]["contract"]) != R(a, a["funcs"][root]["contract"])
        res["sys_violation"] = sysviol
        res["affected"] = plans["AAE"]
        for pol in POLICIES:
            if pol == "Tests":
                t0 = time.time(); v, d = native(sysm, td, "tests.c")
                res[pol] = {"accept": v == "pass", "reason": "tests:" + v, "rerun": [], "secs": round(time.time() - t0, 3)}
                continue
            if pol != "AAE-nofp" and (viol or (pol == "AAE+sys" and sysviol)):
                res[pol] = {"accept": False, "reason": "scope" if viol else "system-contract", "rerun": [], "secs": 0.0}
                continue
            verdicts, secs = {}, 0.0
            for f in plans[pol]:
                v, t, d = obligation(sysm, td, a, f, callees.get(f, ()))
                verdicts[f] = [v, d[:300]]; secs += t
            bad = {f: v for f, v in verdicts.items() if v[0] != "pass"}
            res[pol] = {"accept": not bad, "reason": "ok" if not bad else "gate:" + ",".join(f"{f}={v[0]}" for f, v in bad.items()),
                        "rerun": plans[pol], "secs": round(secs, 3), "verdicts": verdicts}
    if oracles:
        cb = oracle_cbmc(sysm, td)
        rt, rtd = native(sysm, td, "randtest.c")
        res["oracle_cbmc"], res["oracle_rand"] = cb, rt
        res["oracle_eva"] = oracle_eva(sysm, td) if (cb == "pass" and rt == "pass") else "skipped"
        if "fail" in (cb, rt):
            res["truth"] = "defective"
        elif cb == rt == "pass" and res["oracle_eva"] == "pass":
            res["truth"] = "correct"
        else:
            res["truth"] = "unknown"
        res["native_witness"] = rt == "fail"
    shutil.rmtree(td, ignore_errors=True)
    return res

def baseline(sysm, files=None, check=True):
    td = tempfile.mkdtemp(prefix="base_")
    materialize(sysm, files or read_files(sysm), td)
    a = analyze(sysm, td)
    dg = digests(sysm, a, a["cg"])
    for f in sysm["funcs"] if check else ():
        v = obligation(sysm, td, a, f, a["cg"].get(f, ()))
        assert v[0] == "pass", (sysm["name"], f, v)
    shutil.rmtree(td, ignore_errors=True)
    return a, dg
