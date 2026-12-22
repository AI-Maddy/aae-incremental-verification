"""Source model: split a system's C file into per-function code and contract, resolve configuration, build the call graph."""
import re, hashlib, subprocess, os, tempfile, json

def load_system(sysdir):
    s = json.load(open(os.path.join(sysdir, "system.json")))
    s["dir"] = os.path.abspath(sysdir)
    s["name"] = os.path.basename(s["dir"])
    s["files"] = [s["src"], "config.h", "harness.c"]
    s["sig"] = re.compile(r"^(?:%s)\s+(\w+)\s*\(" % "|".join(map(re.escape, s["types"])), re.M)
    return s

def split_functions(sysm, src):
    """Return {name: {'sig','contract','body','text'}} for each top-level function.
    The contract is the block of column-0 __CPROVER_ clauses between the signature and the body."""
    out = {}
    starts = [(m.start(), m.group(1)) for m in sysm["sig"].finditer(src)]
    for i, (pos, name) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(src)
        text = src[pos:end].rstrip() + "\n"
        lines = text.splitlines()
        contract = []
        j = 1
        while j < len(lines) and lines[j].startswith("__CPROVER_"):
            contract.append(lines[j]); j += 1
        out[name] = {"sig": lines[0], "contract": "\n".join(contract), "body": "\n".join(lines[j:]), "text": text}
    return out

def strip_contracts(src):
    """Remove contract and loop-contract lines so that Frama-C can parse plain C."""
    return "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("__CPROVER_")) + "\n"

def macro_table(srcdir):
    r = subprocess.run(["gcc", "-dM", "-E", "config.h"], cwd=srcdir, capture_output=True, text=True)
    tab = {}
    for l in r.stdout.splitlines():
        m = re.match(r"#define (\w+) (.*)", l)
        if m and not m.group(1).startswith("_"):
            tab[m.group(1)] = m.group(2)
    return tab

def typedef_text(srcdir):
    s = open(os.path.join(srcdir, "config.h")).read()
    m = re.search(r"typedef struct .*?;", s, re.S)
    return m.group(0) if m else ""

def resolve(sysm, text, macros, typedefs):
    """Text plus the value of every configuration macro it uses (transitively) and the record type if mentioned."""
    seen, todo = {}, set(re.findall(r"\b[A-Za-z_]\w*\b", text))
    if sysm["typedef"] in text:
        todo |= set(re.findall(r"\b[A-Za-z_]\w*\b", typedefs))
    while todo:
        t = todo.pop()
        if t in macros and t not in seen:
            seen[t] = macros[t]
            todo |= set(re.findall(r"\b[A-Za-z_]\w*\b", macros[t]))
    extra = "".join(f"{k}={v};" for k, v in sorted(seen.items()))
    if sysm["typedef"] in text:
        extra += typedefs
    return text + "\n/*env*/" + extra

def macros_used(text, macros):
    seen, todo = set(), set(re.findall(r"\b[A-Za-z_]\w*\b", text))
    while todo:
        t = todo.pop()
        if t in macros and t not in seen:
            seen.add(t); todo |= set(re.findall(r"\b[A-Za-z_]\w*\b", macros[t]))
    return seen

def h(*parts):
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:16]

def callgraph(sysm, srcdir):
    """Call edges from Frama-C's Callgraph plugin on the contract-stripped source; None means unknown."""
    with tempfile.TemporaryDirectory() as td:
        stripped = os.path.join(td, "stripped.c")
        open(stripped, "w").write(strip_contracts(open(os.path.join(srcdir, sysm["src"])).read()))
        dot = os.path.join(td, "cg.dot")
        r = subprocess.run(["frama-c", "-cpp-extra-args=-I" + srcdir, stripped, "-cg", dot],
                           capture_output=True, text=True)
        if r.returncode or not os.path.exists(dot):
            return None
        d = open(dot).read()
    edges = {}
    for a, b in re.findall(r'"UV (\w+) \(\d+\)" -> "UV (\w+) \(\d+\)"', d):
        edges.setdefault(a, set()).add(b)
    return edges

def closure(cg, f):
    seen, todo = set(), [f]
    while todo:
        g = todo.pop()
        for c in cg.get(g, ()):
            if c not in seen:
                seen.add(c); todo.append(c)
    return seen
