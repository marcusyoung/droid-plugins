"""Check SDD routing decisions and generate skill sections from decisions.yaml.

Usage (from any directory):
  python sdd_decisions.py check      # schema, overlaps, gaps, unused items, scenarios
  python sdd_decisions.py generate   # rewrite generated sections in the plugin's SKILL.md files
  python sdd_decisions.py verify     # exit 1 if any generated section is out of date

Generated sections sit between
  <!-- BEGIN GENERATED: decision <id> ... -->   or   <!-- BEGIN GENERATED: lookup <id> ... -->
  <!-- END GENERATED -->
"""
from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
YAML_PATH = HERE.parent / "references" / "decisions.yaml"
SKILLS_ROOT = HERE.parent.parent
# Droid replaces this variable with the installed plugin folder when it loads a skill.
SDD_DIR = "${DROID_PLUGIN_ROOT}/skills/sdd"
INPUTS_MD = HERE.parent / "references" / "inputs.md"
SOURCES = ("board", "plan", "report", "git", "judgement")
MARKER = re.compile(
    r"(<!-- BEGIN GENERATED: (decision|lookup) (\w+)[^>]*-->\n)(.*?)(<!-- END GENERATED -->)",
    re.S,
)


def norm(v):
    # YAML 1.1 reads unquoted yes/no as booleans; treat them as the strings they stand for.
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def as_list(v):
    return [norm(x) for x in (v if isinstance(v, list) else [v])]


def load(path=YAML_PATH):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


class Model:
    def __init__(self, data):
        self.data = data
        self.inputs = data["inputs"]
        self.outcomes = data["outcomes"]
        self.decisions = data["decisions"]
        self.domain = {k: [norm(x) for x in v["values"]] for k, v in self.inputs.items()}

    def targets(self, branches):
        for br in branches:
            t = br.get("then", br.get("else"))
            if isinstance(t, list):
                yield from self.targets(t)
            elif isinstance(t, dict):
                yield ("goto", t["goto"])
            else:
                yield ("outcome", t)

    def reach(self, name):
        """Decision ids reachable from `name`, in first-visit order (including itself)."""
        order, queue = [], [name]
        while queue:
            d = queue.pop(0)
            if d in order:
                continue
            order.append(d)
            queue += [v for k, v in self.targets(self.decisions[d]["branches"]) if k == "goto"]
        return order

    def own_inputs(self, name):
        """Inputs tested directly in this decision's branches (not through goto)."""
        found = set()

        def walk(branches):
            for br in branches:
                found.update(br.get("when", {}))
                t = br.get("then", br.get("else"))
                if isinstance(t, list):
                    walk(t)

        walk(self.decisions[name]["branches"])
        return [k for k in self.inputs if k in found]

    def used_inputs(self, name):
        found = set()
        for d in self.reach(name):
            found.update(self.own_inputs(d))
        return [k for k in self.inputs if k in found]

    def evaluate(self, branches, state, path=None, hits=None, depth=0):
        """Return (outcome | OVERLAP | GAP | LOOP, path). `hits` collects id() of every branch taken."""
        path = list(path or [])
        if depth > 20:
            return "LOOP", path
        matched = [br for br in branches if "when" in br and all(
            state[k] in as_list(v) for k, v in br["when"].items())]
        if len(matched) > 1:
            return "OVERLAP", path
        if matched:
            br = matched[0]
            keys = list(br["when"])
        else:
            rest = [b for b in branches if "else" in b]
            if not rest:
                return "GAP", path
            br = rest[0]
            keys = [k for b in branches if "when" in b for k in b["when"]]
        if hits is not None:
            hits.add(id(br))
        # A lazy state (sdd_status.py) has looked up only the inputs a question needed; leave the rest out.
        known = getattr(state, "known", None)
        for k in dict.fromkeys(keys):
            if known and not known(k):
                continue
            step = f"{k} is {state[k]}"
            if step not in path:
                path.append(step)
        target = br.get("then", br.get("else"))
        if isinstance(target, list):
            return self.evaluate(target, state, path, hits, depth + 1)
        if isinstance(target, dict):
            return self.evaluate(self.decisions[target["goto"]]["branches"], state, path, hits, depth + 1)
        return target, path

    def states(self, name, given=None):
        given = given or {}
        free = [i for i in self.used_inputs(name) if i not in given]
        for combo in itertools.product(*[self.domain[i] for i in free]):
            yield dict(given, **dict(zip(free, combo)))


# ---------- check ----------

def schema_errors(data) -> list[str]:
    """Shape errors that would stop the model or the generator from loading the file at all."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["decisions.yaml must be a mapping"]
    for key in ("inputs", "outcomes", "decisions"):
        if not isinstance(data.get(key), dict) or not data[key]:
            errors.append(f"`{key}` must be a non-empty mapping")
    if errors:
        return errors
    for k, i in data["inputs"].items():
        if not isinstance(i, dict) or not isinstance(i.get("values"), list) or not i["values"]:
            errors.append(f"inputs.{k}: `values` must be a non-empty list")
        elif len({norm(x) for x in i["values"]}) != len(i["values"]):
            errors.append(f"inputs.{k}: `values` repeats a value")
        if not isinstance(i, dict) or not isinstance(i.get("how"), str) or not i["how"].strip():
            errors.append(f"inputs.{k}: `how` must be text")
    for oid, o in data["outcomes"].items():
        if not isinstance(o, dict) or not isinstance(o.get("text"), str) or not o["text"].strip():
            errors.append(f"outcomes.{oid}: `text` must be text")
    for name, d in data["decisions"].items():
        if not isinstance(d, dict) or not isinstance(d.get("branches"), list) or not d["branches"]:
            errors.append(f"decisions.{name}: `branches` must be a non-empty list")
    for name, lk in (data.get("lookups") or {}).items():
        if not (isinstance(lk, dict) and isinstance(lk.get("columns"), dict) and isinstance(lk.get("rows"), dict)
                and all(isinstance(r, dict) for r in lk["rows"].values())):
            errors.append(f"lookups.{name}: needs `columns` and `rows` mappings, each row a mapping")
    for sc in data.get("scenarios") or []:
        if not (isinstance(sc, dict) and {"name", "decision", "given", "expect"} <= set(sc)
                and isinstance(sc["given"], dict)):
            errors.append(f"scenario {sc!r}: needs `name`, `decision`, `given` (a mapping) and `expect`")
    return errors


def check(data) -> list[str]:
    errors = schema_errors(data)
    if errors:
        return errors
    m = Model(data)

    def walk(branches, where):
        elses = [i for i, br in enumerate(branches) if "else" in br]
        if elses and elses != [len(branches) - 1]:
            errors.append(f"{where}: `else` must be the last branch, once")
        for br in branches:
            if not ("when" in br) ^ ("else" in br):
                errors.append(f"{where}: a branch needs exactly one of `when`/`else`")
            if "when" in br and "then" not in br:
                errors.append(f"{where}: `when` without `then`")
            for k, v in br.get("when", {}).items():
                if k not in m.domain:
                    errors.append(f"{where}: unknown input `{k}`")
                    continue
                for x in as_list(v):
                    if x not in m.domain[k]:
                        errors.append(f"{where}: `{k}` has no value `{x}`")
            t = br.get("then", br.get("else"))
            if isinstance(t, list):
                walk(t, where)
            elif isinstance(t, dict):
                if t.get("goto") not in m.decisions:
                    errors.append(f"{where}: goto unknown decision `{t.get('goto')}`")
            elif t not in m.outcomes:
                errors.append(f"{where}: unknown outcome `{t}`")

    for name, dec in m.decisions.items():
        walk(dec["branches"], f"decisions.{name}")
    for k, i in m.inputs.items():
        if i.get("source") not in SOURCES:
            errors.append(f"inputs.{k}: `source` must be one of {', '.join(SOURCES)}")
    scripts = [d["script"] for d in m.decisions.values() if d.get("script")]
    errors += [f"decisions: script command `{s}` used twice" for s in set(scripts) if scripts.count(s) > 1]
    if scripts and not data.get("manual"):
        errors.append("`manual` is required when a decision has `script`")
    for oid, o in m.outcomes.items():
        ref = o.get("ref")
        if ref and not (isinstance(ref, dict) and {"skill", "section"} <= set(ref)):
            errors.append(f"outcomes.{oid}: `ref` needs `skill` and `section`")
    if errors:
        return errors

    for name in m.decisions:
        bad = {}
        for state in m.states(name):
            result, path = m.evaluate(m.decisions[name]["branches"], state)
            if result in ("OVERLAP", "GAP", "LOOP"):
                bad.setdefault(result, (state, path))
        for kind, (state, path) in bad.items():
            errors.append(f"decisions.{name}: {kind} for {state} after {' → '.join(path) or 'start'}")

    used_outcomes = {v for d in m.decisions.values() for k, v in m.targets(d["branches"]) if k == "outcome"}
    errors += [f"outcomes.{o}: never used" for o in m.outcomes if o not in used_outcomes]
    used_ins = {i for d in m.decisions for i in m.own_inputs(d)}
    errors += [f"inputs.{i}: never used" for i in m.inputs if i not in used_ins]

    for sc in data.get("scenarios", []):
        name = sc["decision"]
        if name not in m.decisions:
            errors.append(f"scenario '{sc['name']}': unknown decision `{name}`")
            continue
        given = {k: norm(v) for k, v in sc["given"].items()}
        unknown = [k for k in given if k not in m.domain]
        if unknown:
            errors.append(f"scenario '{sc['name']}': unknown inputs {unknown}")
            continue
        bad = [f"{k}={v}" for k, v in given.items() if v not in m.domain[k]]
        if bad or sc["expect"] not in m.outcomes:
            errors.append(f"scenario '{sc['name']}': values outside their inputs {bad}" if bad else
                          f"scenario '{sc['name']}': unknown outcome `{sc['expect']}`")
            continue
        results = {m.evaluate(m.decisions[name]["branches"], s)[0] for s in m.states(name, given)}
        if results != {sc["expect"]}:
            errors.append(f"scenario '{sc['name']}': expected {sc['expect']}, got {sorted(results)}")
    return errors


# ---------- render ----------

def title(name):
    return name.replace("_", " ").capitalize()


def code_list(text):
    """'sdd-implement, sdd-branching' -> '`sdd-implement`, `sdd-branching`'; keeps trailing words."""
    parts = []
    for p in text.split(", "):
        mo = re.match(r"([\w-]+)(.*)", p)
        parts.append(f"`{mo.group(1)}`{mo.group(2)}" if mo else p)
    return ", ".join(parts)


def render_outcome(m, oid, skill):
    o = m.outcomes[oid]
    s = o["text"]
    if "load" in o:
        s += f" (load {code_list(o['load'])})"
    ref = o.get("ref")
    if ref:
        same = ref["skill"] == skill
        if not (same and ref["section"] == o["text"]):
            where = ref["section"] if same else f"{ref['section']} in `{ref['skill']}`"
            s += f" (see {where})"
    return s


def render_cond(when):
    parts = []
    for k, v in when.items():
        vals = as_list(v)
        joined = vals[0] if len(vals) == 1 else ", ".join(vals[:-1]) + " or " + vals[-1]
        parts.append(f"{k} is {joined}")
    return ", ".join(parts)


def else_head(m, siblings):
    """Name the other value when the only sibling tests one two-valued input; else 'Otherwise'."""
    whens = [b["when"] for b in siblings if "when" in b]
    if len(whens) == 1 and len(whens[0]) == 1:
        (k, v), = whens[0].items()
        rest = [x for x in m.domain[k] if x not in as_list(v)]
        if len(rest) == 1:
            return f"{k} is {rest[0]}?"
    return "Otherwise"


def render_branches(m, branches, skill, hits, indent=0):
    lines, pad = [], "  " * indent
    shown = [br for br in branches if id(br) in hits]
    for br in shown:
        head = f"{render_cond(br['when'])}?" if "when" in br else else_head(m, branches)
        t = br.get("then", br.get("else"))
        if isinstance(t, list):
            lines.append(f"{pad}- {head}")
            lines += render_branches(m, t, skill, hits, indent + 1)
        elif isinstance(t, dict):
            lines.append(f"{pad}- {head} → go to **{title(t['goto'])}**")
        else:
            lines.append(f"{pad}- {head} → {render_outcome(m, t, skill)}")
    return lines


def example_path(m, data, name):
    mine = [s for s in data.get("scenarios", []) if s["decision"] == name]
    sc = next((s for s in mine if s.get("example")), mine[0] if mine else None)
    state = {i: m.domain[i][0] for i in m.used_inputs(name)}
    if sc:
        state.update({k: norm(v) for k, v in sc["given"].items()})
    result, path = m.evaluate(m.decisions[name]["branches"], state)
    end = re.split(r"[:;(]", m.outcomes[result]["text"])[0].strip()
    return " → ".join(path + [end]).replace("`", "")


def script_text(m, data, name, first):
    cmd, ex = m.decisions[name]["script"], example_path(m, data, name)
    if first is not True:
        return (f"Run `sdd_status.py {cmd} TASK-XXX` as in {first} and act on the first line of its output in the "
                f"same way. If it can't route, answer these questions the same way and state your path, such as `{ex}`.")
    # Act on the printed label, not the exit code: some agent shells report every non-zero exit as 1.
    return (f"From the code repository, run `python \"{SDD_DIR}/scripts/sdd_status.py\" {cmd} TASK-XXX`. It uses the "
            "repository's own board (`backlog/config.yml` in that folder or at its git root) if there is one, "
            "otherwise `BACKLOG_CWD`, otherwise the repository; add `--board <folder>` if the task is on another "
            "board. Act on the "
            "first line of its output, not the exit code. `Outcome:` do what it says. `Needs an answer:` get the "
            "answer it asks for and rerun with the `--answer` it shows. `Not set up for SDD:` ask the user to add "
            "what it names to the board and restart the session. `Can't route:`, or the script can't run: answer the "
            f"questions below yourself, looking up each input in `{SDD_DIR}/references/inputs.md` only when a "
            f"question needs it. Start at the top, take the one branch that fits at each level, and state your path, "
            f"such as `{ex}`. If no branch fits, stop and ask the user.")


def render_decision(data, name, skill=None, first=True):
    """`first`: True for the first script-routed section in a skill, else the title of that section."""
    m = Model(data)
    hits: set[int] = set()
    for state in m.states(name):
        m.evaluate(m.decisions[name]["branches"], state, hits=hits)
    dec = m.decisions[name]
    scripted = bool(dec.get("script"))
    out = []
    if dec.get("intro"):
        out += [dec["intro"], ""]
    if scripted:
        out += [script_text(m, data, name, first), ""]
    else:
        out += ["Answer the questions from the top; at each level exactly one branch fits. Look up an input only "
                "when a question needs it; each block lists its inputs and where to find them. "
                f"State the path you took in one line, such as `{example_path(m, data, name)}`. "
                "If no branch fits, stop and ask the user.", ""]
    for i, d in enumerate(m.reach(name)):
        if i:
            out += ["", f"**{title(d)}**", ""]
        ins = [] if scripted else m.own_inputs(d)
        if ins:
            out.append("Inputs:")
            out += [f"- **{k}** ({' / '.join(m.domain[k])}): {m.inputs[k]['how']}" for k in ins]
            out.append("")
            out.append("Questions:")
            out.append("")
        out += render_branches(m, m.decisions[d]["branches"], skill, hits)
    return "\n".join(out) + "\n"


def cell(value):
    """A markdown table cell; a pipe, even inside inline code, would otherwise end the cell."""
    return str(value).replace("|", "\\|")


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def render_lookup(data, name):
    lk = data["lookups"][name]
    cols = lk["columns"]
    out = []
    if lk.get("intro"):
        out += [lk["intro"], ""]
    out.append("| " + cell(title(name)) + " | " + " | ".join(cell(v) for v in cols.values()) + " |")
    out.append("|" + "---|" * (len(cols) + 1))
    for row, cells in lk["rows"].items():
        out.append(f"| {cell(row)} | " + " | ".join(cell(cells.get(c, "")) for c in cols) + " |")
    return "\n".join(out) + "\n"


# ---------- generate / verify ----------

def skill_files():
    return sorted(p for p in SKILLS_ROOT.glob("*/SKILL.md") if not p.parent.name.startswith("_"))


def render_inputs_md(data):
    m = Model(data)
    used = {i for k, d in m.decisions.items() if d.get("script") for i in m.used_inputs(k)}
    out = ["# SDD routing inputs", "",
           "<!-- Generated from decisions.yaml by scripts/sdd_decisions.py generate; edit the YAML, not this file. -->",
           "",
           "For routing by hand when `scripts/sdd_status.py` can't. Look an input up only when a question needs it.",
           "", data["manual"], ""]
    out += [f"- **{k}** ({' / '.join(m.domain[k])}): {m.inputs[k]['how']}" for k in m.inputs if k in used]
    return "\n".join(out) + "\n"


def regenerate(text, data, skill):
    first_script = []

    def sub(mo):
        kind, name = mo.group(2), mo.group(3)
        if kind == "lookup":
            body = render_lookup(data, name)
        else:
            scripted = bool(data["decisions"][name].get("script"))
            first = True if not (scripted and first_script) else first_script[0]
            if scripted and not first_script:
                first_script.append(title(name))
            body = render_decision(data, name, skill, first)
        return mo.group(1) + "\n" + body + "\n" + mo.group(5)
    return MARKER.sub(sub, text)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    data = load()
    if cmd == "check":
        errors = check(data)
        for e in errors:
            print("ERROR", e)
        if not errors:
            m = Model(data)
            print(f"OK: {len(m.decisions)} decisions, {len(m.inputs)} inputs, {len(m.outcomes)} outcomes, "
                  f"{len(data.get('scenarios', []))} scenarios; no overlaps, gaps or unused items")
        return 1 if errors else 0
    if cmd in ("generate", "verify"):
        if check(data):
            print("decisions.yaml has errors; run `check`")
            return 1
        stale = []
        for p in skill_files():
            old = p.read_text(encoding="utf-8")
            new = regenerate(old, data, p.parent.name)
            n = len(MARKER.findall(old))
            if new != old:
                stale.append(p)
                if cmd == "generate":
                    write(p, new)
            if n:
                changed = " updated" if new != old and cmd == "generate" else ""
                print(f"{p.parent.name}/SKILL.md: {n} section(s){changed}")
        old = INPUTS_MD.read_text(encoding="utf-8") if INPUTS_MD.exists() else ""
        new = render_inputs_md(data)
        if new != old:
            stale.append(INPUTS_MD)
            if cmd == "generate":
                write(INPUTS_MD, new)
                print("sdd/references/inputs.md updated")
        if cmd == "verify" and stale:
            print("Out of date:", ", ".join(p.relative_to(SKILLS_ROOT).as_posix() for p in stale))
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
