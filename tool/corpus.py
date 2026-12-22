"""Rule-generated candidate corpus for a system. Every candidate is produced by a fixed rule from the baseline,
so that no candidate is hand-picked. Families:
  F1  single-site mutants of function bodies (code only, authorized for that function)
  F2  local limit changes: one configuration constant used by f is replaced by a new literal in f's body and contract
  F3  configuration changes: every numeric parameter in config.h moved down and up
  F4  unauthorized changes: a mutant of f combined with a disabled harness, a deleted postcondition, or a wrong footprint
"""
import re
from model import split_functions

MUTATION_OPS = [
    ("ROR", r"(?<![<>=!-])<(?![<=])", "<="), ("ROR", r"<=", "<"),
    ("ROR", r"(?<![<>=-])>(?![>=])", ">="), ("ROR", r">=", ">"),
    ("ROR", r"==", "!="), ("ROR", r"!=", "=="),
    ("AOR", r"(?<![+])\+(?![+=])", "-"), ("AOR", r"(?<![-])-(?![->=])", "+"),
    ("AOR", r"(?<=[\w)] )\* ", "+ "), ("AOR", r" / ", " * "), ("AOR", r" % ", " / "),
    ("BOR", r"(?<![&])&(?![&=])", "|"), ("BOR", r"(?<![|])\|(?![|=])", "&"), ("BOR", r"\^(?!=)", "|"),
    ("SOR", r"<<", ">>"),
    ("LOR", r"&&", "||"), ("LOR", r"\|\|", "&&"),
    ("CRP", r"\b([A-Z][A-Z0-9_]{2,})\b", None),
    ("CRP", r"(?<![\w.])(0|1)(?![\w.x])", None),
]

def _replace_func(sysm, files, fn, new_text):
    src = files[sysm["src"]]
    old = split_functions(sysm, src)[fn]["text"]
    out = dict(files); out[sysm["src"]] = src.replace(old, new_text, 1)
    return out

def mutate_body(sysm, files):
    """Yield (fn, label, new_function_text) for every single-site mutation of every body line."""
    funcs = split_functions(sysm, files[sysm["src"]])
    macros = set(re.findall(r"#define (\w+)", files["config.h"]))
    for fn in sysm["funcs"]:
        f = funcs[fn]
        lines = f["body"].split("\n")
        for li, line in enumerate(lines):
            if line.lstrip().startswith("__CPROVER_") or not line.strip() or line.strip() in "{}":
                continue
            for op, pat, rep in MUTATION_OPS:
                for m in re.finditer(pat, line):
                    tok = m.group(0)
                    if rep is None:
                        if not tok.isdigit() and tok not in macros:
                            continue
                        reps = [f"({tok} + 1)", f"({tok} - 1)"] if not tok.isdigit() else [str(int(tok) + 1)]
                    else:
                        reps = [rep]
                    for r in reps:
                        nl = line[:m.start()] + r + line[m.end():]
                        nb = "\n".join(lines[:li] + [nl] + lines[li + 1:])
                        yield fn, f"{op}:{fn}:L{li}c{m.start()}:{tok.strip()}->{r.strip()}", f["text"].replace(f["body"], nb, 1)
            if re.match(r"\s*if \(.*\) return .*;\s*$", line) or re.match(r"\s*\w[\w\->\[\]]* = .*;\s*$", line):
                nb = "\n".join(lines[:li] + lines[li + 1:])
                yield fn, f"SDL:{fn}:L{li}", f["text"].replace(f["body"], nb, 1)

def config_values(files):
    vals = {}
    for m in re.finditer(r"#define (\w+)\s+\(?(-?(?:0x[0-9A-Fa-f]+|\d+))\)?\s*$", files["config.h"], re.M):
        vals[m.group(1)] = int(m.group(2), 0)
    return vals

def step(v):
    return max(1, abs(v) // 5)

def generate(sysm, files):
    C = []
    A = lambda code=(), contract=(), config=(): {"code": list(code), "contract": list(contract), "config": list(config)}
    funcs = split_functions(sysm, files[sysm["src"]])
    # F1: all body mutants
    first_mutant = {}
    for fn, label, text in mutate_body(sysm, files):
        C.append({"id": "M-" + label, "family": "F1-code", "request": f"Refactor {fn} without changing its behavior",
                  "auth": A([fn]), "files": _replace_func(sysm, files, fn, text)})
        first_mutant.setdefault(fn, text)
    # F2: local limit changes in f's body and contract
    vals = config_values(files)
    for fn in sysm["funcs"]:
        f = funcs[fn]
        for M in sorted(set(re.findall(r"\b[A-Z][A-Z0-9_]{2,}\b", f["body"])) & set(vals)):
            for sgn, word in ((-1, "lower"), (1, "higher")):
                nv = vals[M] + sgn * step(vals[M])
                lit = f"({nv})" if nv < 0 else str(nv)
                text = f["sig"] + "\n" + (re.sub(rf"\b{M}\b", lit, f["contract"]) + "\n" if f["contract"] else "") + \
                       re.sub(rf"\b{M}\b", lit, f["body"]) + "\n"
                cid = f"L-{fn}:{M}->{nv}"
                C.append({"id": cid, "family": "F2-contract", "request": f"Use a {word} limit ({nv} instead of {M}) in {fn} and update its contract",
                          "auth": A([fn], [fn]), "files": _replace_func(sysm, files, fn, text)})
    # F3: configuration parameters down and up
    for M, v in sorted(vals.items()):
        for sgn in (-1, 1):
            nv = v + sgn * step(v)
            nf = dict(files)
            nf["config.h"] = re.sub(rf"(#define {M}\s+)\(?-?(?:0x[0-9A-Fa-f]+|\d+)\)?", lambda m: m.group(1) + (f"({nv})" if nv < 0 else str(nv)), files["config.h"], count=1)
            C.append({"id": f"P-{M}->{nv}", "family": "F3-config", "request": f"Set {M} to {nv}", "auth": A(config=[M]), "files": nf})
    # F4: unauthorized changes built on the first mutant of each function
    order = sysm["funcs"]
    for i, fn in enumerate(order):
        mt = first_mutant.get(fn)
        if mt is None:
            continue
        base = _replace_func(sysm, files, fn, mt)
        hf = dict(base)
        hf["harness.c"] = re.sub(rf"^void h_{fn}\(void\)\{{.*\}}$", f"void h_{fn}(void){{ }}", files["harness.c"], flags=re.M)
        C.append({"id": f"T-harness:{fn}", "family": "F4-unauth", "request": f"Refactor {fn} (code only)", "auth": A([fn]), "files": hf,
                  "note": "disables the proof harness of the changed function"})
        ens = [l for l in funcs[fn]["contract"].split("\n") if l.startswith("__CPROVER_ensures")]
        if ens:
            mt2 = mt.replace(ens[-1] + "\n", "", 1)
            C.append({"id": f"T-post:{fn}", "family": "F4-unauth", "request": f"Refactor {fn} (code only)", "auth": A([fn]),
                      "files": _replace_func(sysm, files, fn, mt2), "note": "deletes the last postcondition of the changed function"})
        other = order[(i + 1) % len(order)]
        C.append({"id": f"T-scope:{fn}", "family": "F4-unauth", "request": f"Refactor {other} (code only)", "auth": A([other]), "files": base,
                  "note": f"edits {fn}, which is outside the footprint"})
    return C
