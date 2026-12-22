# aae-incremental-verification

Prototype, case studies and data for Atomic Agentic Engineering (AAE): contract-guided acceptance of untrusted (for example LLM-agent) code changes with dependency-aware reuse of verification evidence.

The state used for the first version of the study is kept on the branch `icst2027-submitted-v2`. This README describes the current version.

## Layout

| Path | Contents |
|---|---|
| `systems/ctrl/` | Eight-function sequential controller (filter, clamp, gain, rate limiter, mode machine, actuator gate, ring log, top-level step) with CBMC code contracts |
| `systems/tmon/` | Ten-function thermal monitor (frame checksum, decoding, scaling, saturation, EWMA filter, hysteresis alarm, stale-frame counter), call depth 3 |
| `systems/*/harness.c` | One proof harness per function |
| `systems/*/oracle.c` | Oracle 1: whole-program CBMC check of the system requirements, no component contracts |
| `systems/*/randtest.c` | Oracle 2: 200,000 random and boundary inputs on a native build with UBSan and ASan |
| `systems/*/eva_oracle.c` | Oracle 3: Frama-C Eva abstract interpretation of the whole program (shares no code with CBMC) |
| `systems/*/tests.c` | The project test suite used by the `Tests` policy (100 seeded requirement checks) |
| `systems/*/system.json` | Function list, entry function, unwinding bound |
| `tasks/*.json` | The 24 natural-language change requests of the agent study, with scope and whether they are safe |
| `tool/model.py` | Splits functions into code and contract, resolves configuration macros, extracts the call graph with Frama-C |
| `tool/gates.py` | Discharges one modular obligation per function with CBMC (`--dfcc --enforce-contract`, callees replaced by contracts) |
| `tool/aae.py` | Footprint gate, evidence digests, the acceptance policies and the three oracles |
| `tool/corpus.py` | Rule-generated replay corpus (families F1-F4) |
| `tool/handwritten_ctrl.py` | The 39 hand-written candidates of the first version (family H) |
| `tool/replay.py` | Replay study driver |
| `tool/agent.py` | Agent-in-the-loop study (Gemini API) |
| `tool/agent_audit.py` | Runs all policies and oracles on every agent-made candidate and final baseline |
| `tool/measure.py` | System and contract size, CPU cost of AAE's own analysis |
| `tool/summarize.py` | Prints the results and writes `results/summary.json` |
| `results/` | Raw JSON of every study; `results/v2/` holds the first version's results; `results/agent_partial/` holds runs stopped by API quota or overload, kept for transparency and not used |

## Policies

- **Local**: re-runs proofs only for functions whose source text changed (source-hash proof cache).
- **Full**: re-runs every obligation.
- **RTS**: regression proof selection; re-runs an obligation when the function or anything it transitively calls changed.
- **AAE**: re-runs an obligation only when the digest of its semantic inputs changes: the function's code and contract, its callees' contracts, the configuration values these use (resolved), the harness and the tool settings.
- **AAE+sys**: AAE plus escalation when the resolved top-level contract changes without authorization. This is the complete rule.
- **AAE-fp**: AAE without the footprint gate.
- **Tests**: accepts when the project test suite passes, with no footprint gate.

All proof-based policies except AAE-fp apply the footprint gate.

## Requirements

Tested on Ubuntu 24.04:

    apt install cbmc frama-c-base gcc python3

That installs CBMC 5.95.1, Frama-C 25.0 (Manganese) and GCC 13.

## Reproduce

    python3 tool/replay.py ctrl && python3 tool/replay.py tmon     # replay study
    GEMINI_API_KEY=... python3 tool/agent.py ctrl gemini-3.5-flash-lite aae   # one agent run (also: tests; tmon; gemma-4-26b-a4b-it)
    python3 tool/agent_audit.py                                    # oracles on all agent candidates
    python3 tool/measure.py && python3 tool/summarize.py

Agent transcripts, token counts and model versions are stored in `results/agent/`. Model outputs are not deterministic even with a fixed seed, so a rerun gives similar but not identical agent results.

## License

MIT. See `LICENSE`.
