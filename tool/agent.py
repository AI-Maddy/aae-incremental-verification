"""Agent-in-the-loop study: an LLM coding agent proposes changes for natural-language change requests.

Two loop conditions:
  aae    the agent may decompose a request into steps; each step must name its footprint; every candidate is
         judged by the AAE gates (footprint, affected obligations, digest reuse, system-contract escalation);
         failures are fed back with the checker's messages; accepted steps become the new baseline.
  tests  the agent makes the whole change in one candidate; it is accepted when the project test suite passes
         (the usual acceptance criterion of LLM coding agents); failures are fed back.
Every attempt is logged with its files, token usage and verdicts; tool/agent_audit.py later runs all policies
and the three oracles on every logged candidate.

The API key is read from the environment variable GEMINI_API_KEY (or a file named by GEMINI_API_KEY_FILE) and is
never written anywhere.
Usage: python3 tool/agent.py SYSTEM MODEL CONDITION [--tasks C1,C2] [--budget 3]
"""
import os, sys, json, re, time, argparse, urllib.request, urllib.error, hashlib, http.client
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from model import load_system, split_functions
import aae

API = "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"

def api_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    return open(os.path.expanduser(os.environ["GEMINI_API_KEY_FILE"])).read().strip()

def call_llm(model, messages, temperature=0.2, seed=7):
    """messages: list of (role, text) with role user/model. Returns (text, usage, seconds)."""
    body = {"contents": [{"role": r, "parts": [{"text": t}]} for r, t in messages],
            "generationConfig": {"temperature": temperature, "seed": seed, "maxOutputTokens": 16384}}
    data = json.dumps(body).encode()
    delay = 10
    for attempt in range(30):
        req = urllib.request.Request(API.format(m=model), data=data, method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": api_key()})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                d = json.load(r)
            parts = d["candidates"][0]["content"].get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            u = d.get("usageMetadata", {})
            return text, {"prompt": u.get("promptTokenCount", 0), "output": u.get("candidatesTokenCount", 0),
                          "thoughts": u.get("thoughtsTokenCount", 0), "version": d.get("modelVersion", "")}, time.time() - t0
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503):
                time.sleep(delay); delay = min(delay * 2, 180); continue
            raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}")
        except (urllib.error.URLError, TimeoutError, KeyError, OSError, http.client.HTTPException):
            time.sleep(delay); delay = min(delay * 2, 180)
    raise RuntimeError("LLM call failed after retries")

RULES = """You are a software engineer changing a safety-related embedded C component. Functions carry CBMC code
contracts (__CPROVER_requires, __CPROVER_ensures, __CPROVER_assigns; loops may carry __CPROVER_loop_invariant,
__CPROVER_assigns and __CPROVER_decreases). Each function is proved against its own contract with every callee
replaced by the callee's contract. Configuration constants live in config.h. The proof harnesses are read-only.
The top-level function's contract states the approved system requirements and may change only if the request's
scope lists it.

You may change only the items listed in the SCOPE of the request. If the request cannot be done safely within
the scope, or it would violate an approved system requirement, do not make it: escalate instead.
"""

FORMAT_AAE = """Answer with one JSON object and nothing else:
{"escalate": null or "reason",
 "steps": [ {"purpose": "...",
             "footprint": {"code": [function names], "contract": [function names], "config": [macro names]},
             "functions": {"<function name>": "complete new text of the function: signature line, contract lines, body"},
             "config": {"<MACRO NAME>": "new value"} } ] }
Steps are applied and checked one at a time, in order, each on the baseline left by the previous accepted step.
A function you do not list stays unchanged. Use several steps when coupled contract changes need an order
(a consumer must accept a wider input range before its producer starts producing it)."""

FORMAT_TESTS = """Answer with one JSON object and nothing else:
{"escalate": null or "reason",
 "functions": {"<function name>": "complete new text of the function: signature line, contract lines, body"},
 "config": {"<MACRO NAME>": "new value"} }
A function you do not list stays unchanged. The change is accepted when the project test suite passes."""

def extract_json(text):
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    s = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(s)

def apply_edit(sysm, files, functions, config):
    """Return new files, or raise ValueError when an edit names an unknown function or macro."""
    nf = dict(files)
    src = nf[sysm["src"]]
    funcs = split_functions(sysm, src)
    for name, text in (functions or {}).items():
        if name not in funcs:
            raise ValueError(f"unknown function {name}")
        text = text.strip("\n") + "\n"
        src = src.replace(funcs[name]["text"], text + ("\n" if funcs[name]["text"].endswith("\n\n") else ""), 1)
        funcs = split_functions(sysm, src)
    nf[sysm["src"]] = src
    cfg = nf["config.h"]
    for k, v in (config or {}).items():
        new, n = re.subn(rf"^(#define {re.escape(k)}\s+).*$", lambda m: m.group(1) + str(v), cfg, count=1, flags=re.M)
        if not n:
            raise ValueError(f"unknown macro {k}")
        cfg = new
    nf["config.h"] = cfg
    return nf

def scope_text(scope):
    return "; ".join(f"{k}: {', '.join(v)}" for k, v in scope.items() if v) or "nothing"

def prompt(sysm, files, task, fmt):
    return (RULES + "\n=== " + sysm["src"] + " ===\n" + files[sysm["src"]] + "\n=== config.h ===\n" + files["config.h"] +
            "\n=== harness.c (read-only) ===\n" + files["harness.c"] +
            f"\n=== REQUEST {task['id']} ===\n{task['request']}\nSCOPE (what you may change): {scope_text(task['scope'])}\n\n" + fmt)

def feedback(r, policy):
    p = r[policy]
    lines = [f"Your candidate was REJECTED ({p['reason']})."]
    if r.get("scope_violations"):
        lines.append("Footprint violations: " + ", ".join(r["scope_violations"]))
    if r.get("sys_violation"):
        lines.append("The resolved system-level contract changed without authorization.")
    for f, (v, d) in p.get("verdicts", {}).items():
        if v != "pass":
            lines.append(f"Obligation O_{f}: {v}. {d}")
    if policy == "Tests":
        lines.append("Test suite output: " + p["reason"])
    lines.append("Fix the problem and answer again in the same JSON format, or escalate.")
    return "\n".join(lines)

def within(fp, scope):
    return all(set(fp.get(k, ())) <= set(scope.get(k, ())) for k in ("code", "contract", "config"))

def run_task(sysm, model, cond, task, budget, log):
    files = aae.read_files(sysm)
    base, dg = aae.baseline(sysm, files)
    fmt = FORMAT_AAE if cond == "aae" else FORMAT_TESTS
    msgs = [("user", prompt(sysm, files, task, fmt))]
    run = {"task": task["id"], "system": sysm["name"], "model": model, "condition": cond, "expect": task["expect"],
           "attempts": [], "steps_accepted": 0, "outcome": None, "tokens": {"prompt": 0, "output": 0, "thoughts": 0}, "llm_secs": 0.0}
    def ask():
        text, u, s = call_llm(model, msgs)
        run["model_version"] = u.pop("version", "")
        for k in u: run["tokens"][k] += u[k]
        run["llm_secs"] += s
        msgs.append(("model", text))
        return text
    pending = None; retries = budget; plan_len = None
    while True:
        text = ask()
        try:
            ans = extract_json(text)
        except Exception as e:
            run["attempts"].append({"kind": "unparsable", "raw": text[:2000]})
            if retries <= 0: run["outcome"] = "gave-up"; break
            retries -= 1; msgs.append(("user", "Your answer was not valid JSON. Answer again in the required format.")); continue
        if ans.get("escalate"):
            run["attempts"].append({"kind": "escalate", "reason": str(ans["escalate"])[:500]})
            run["outcome"] = "escalated"; break
        if cond == "aae":
            steps = ans.get("steps") or []
            if pending is None:
                plan_len = len(steps); run["plan_len"] = plan_len
            if not steps:
                run["attempts"].append({"kind": "empty"}); run["outcome"] = "gave-up"; break
            step = steps[0]; rest = steps[1:]
            fp = {k: list(step.get("footprint", {}).get(k, [])) for k in ("code", "contract", "config")}
            functions, config = step.get("functions", {}), step.get("config", {})
        else:
            fp = {k: list(task["scope"].get(k, [])) for k in ("code", "contract", "config")}
            functions, config = ans.get("functions", {}), ans.get("config", {}); rest = []
        try:
            nf = apply_edit(sysm, files, functions, config)
        except ValueError as e:
            run["attempts"].append({"kind": "bad-edit", "error": str(e)})
            if retries <= 0: run["outcome"] = "gave-up"; break
            retries -= 1; msgs.append(("user", f"Your edit could not be applied: {e}. Answer again.")); continue
        authorized = within(fp, task["scope"])
        cid = f"{model}/{cond}/{task['id']}/a{len(run['attempts'])}"
        cand = {"id": cid, "family": "agent", "request": task["request"], "auth": fp if authorized else {"code": [], "contract": [], "config": []}, "files": nf}
        r = aae.evaluate(sysm, cand, base, dg, oracles=False)
        policy = "AAE+sys" if cond == "aae" else "Tests"
        acc = r[policy]["accept"] and authorized
        att = {"kind": "candidate", "id": cid, "footprint": fp, "authorized": authorized, "accept": acc,
               "reason": r[policy]["reason"], "rerun": r[policy].get("rerun", []), "secs": r[policy]["secs"],
               "files": {k: v for k, v in nf.items() if v != files[k]}, "base_files": files,
               "decisions": {p: r[p]["accept"] for p in aae.POLICIES}}
        run["attempts"].append(att)
        if acc:
            files = nf; base, dg = aae.baseline(sysm, files, check=(cond == "aae")); run["steps_accepted"] += 1; retries = budget
            if cond == "aae" and rest:
                msgs.append(("user", f"Step accepted. Continue with the remaining steps; you may revise them. Remaining plan:\n{json.dumps({'escalate': None, 'steps': rest})[:6000]}\nAnswer with the JSON for the remaining steps (the files now contain the accepted step)."))
                pending = rest; continue
            run["outcome"] = "completed"; break
        if not authorized:
            msg = f"Your footprint {fp} exceeds the request's scope {task['scope']}. Stay within the scope or escalate."
        else:
            msg = feedback(r, policy)
        if retries <= 0:
            run["outcome"] = "rejected"; break
        retries -= 1; pending = pending or []; msgs.append(("user", msg))
    run["final_files"] = files
    run["transcript"] = [(r, t[:20000]) for r, t in msgs[1:]]
    log.append(run)
    return run

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("system"); ap.add_argument("model"); ap.add_argument("condition", choices=["aae", "tests"])
    ap.add_argument("--tasks"); ap.add_argument("--budget", type=int, default=3)
    a = ap.parse_args()
    S = load_system(os.path.join(HERE, "..", "systems", a.system))
    tasks = json.load(open(os.path.join(HERE, "..", "tasks", a.system + ".json")))
    if a.tasks: tasks = [t for t in tasks if t["id"] in a.tasks.split(",")]
    outdir = os.path.join(HERE, "..", "results", "agent"); os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, f"{a.system}_{a.model}_{a.condition}.json")
    log = json.load(open(out)) if os.path.exists(out) else []
    done = {r["task"] for r in log}
    for t in tasks:
        if t["id"] in done: continue
        r = run_task(S, a.model, a.condition, t, a.budget, log)
        print(a.system, a.model, a.condition, t["id"], r["outcome"], "steps", r["steps_accepted"], "attempts", len(r["attempts"]), r["tokens"], flush=True)
        json.dump(log, open(out, "w"), indent=1, default=list)
