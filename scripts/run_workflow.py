#!/usr/bin/env python3
"""Run a JSON workflow spec: Ground -> Generate -> Verify -> Version -> Dispose.

    python run_workflow.py workflows/reference-images.json --inputs inputs.json
    python run_workflow.py SPEC --inputs inputs.json --external checks.json --live --approve generate

Step types
  external  A step done outside Oxen: a lookup in your own database, a style-guide
            check, a human review, a call to another tool. The runner cannot make
            that call itself, so the run stops at that step and says what is needed.
            Do it, put the result in the --external file under the step id, and run
            again.
  oxen      An Oxen tool from oxen_tools.py (same names and arguments as tools.json).
  approval  A Dispose gate. The run stops here unless the step id is in --approve.
  note      Text for the person, no call.

Templating: any string "{{inputs.x}}", "{{steps.<id>.<path>}}" or "{{external.<id>.<path>}}"
is replaced. A string that is only one placeholder keeps the value's type (list,
dict, number). Paths take dict keys and list indexes: steps.gen.urls.0

Safety
  * Dry run unless --live. A dry run records the requests and sends nothing.
  * A step whose tool spends credits runs live only if --spend is given AND its id
    is in --approve. The person approves each paid step; nothing else can.
  * OXEN_API_KEY is read from the environment by the client, never from the spec.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oxen_client import OxenClient  # noqa: E402
from oxen_tools import TOOL_INDEX, call_tool  # noqa: E402

PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")


class Stop(Exception):
    def __init__(self, step_id: str, reason: str, needs: Optional[Dict[str, Any]] = None):
        super().__init__(f"{step_id}: {reason}")
        self.step_id, self.reason, self.needs = step_id, reason, needs or {}


def lookup(ctx: Dict[str, Any], dotted: str) -> Any:
    cur: Any = ctx
    for part in dotted.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            if part not in cur:
                raise KeyError(dotted)
            cur = cur[part]
        else:
            raise KeyError(dotted)
    return cur


def render(value: Any, ctx: Dict[str, Any]) -> Any:
    if isinstance(value, str):
        whole = PLACEHOLDER.fullmatch(value.strip())
        if whole:
            return lookup(ctx, whole.group(1))
        return PLACEHOLDER.sub(lambda m: str(lookup(ctx, m.group(1))), value)
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    return value


def run(spec: Dict[str, Any], inputs: Dict[str, Any], external: Dict[str, Any], *, live: bool = False,
        spend: bool = False, approve: Optional[List[str]] = None, client: Optional[OxenClient] = None) -> Dict[str, Any]:
    approve = set(approve or [])
    missing = [k for k in spec.get("inputs", {}) if k not in inputs and "default" not in spec["inputs"][k]]
    if missing:
        raise SystemExit(f"missing inputs: {', '.join(missing)}")
    full_inputs = {k: v.get("default") for k, v in spec.get("inputs", {}).items() if isinstance(v, dict)}
    full_inputs.update(inputs)
    ctx: Dict[str, Any] = {"inputs": full_inputs, "steps": {}, "external": external}
    log: List[Dict[str, Any]] = []
    result = {"workflow": spec.get("name"), "live": live, "log": log, "status": "completed"}

    for step in spec["steps"]:
        sid, kind = step["id"], step["type"]
        entry: Dict[str, Any] = {"id": sid, "type": kind, "phase": step.get("phase")}
        log.append(entry)
        try:
            if kind == "note":
                entry["text"] = render(step.get("text", ""), ctx)
            elif kind == "external":
                args = render(step.get("args", {}), ctx)
                entry.update(action=step.get("action"), args=args)
                if sid not in external:
                    raise Stop(sid, f"do this outside Oxen and save the result under '{sid}' in the --external file: "
                                    f"{step.get('action', '(see step)')}",
                               {"action": step.get("action"), "args": args})
                ctx["steps"][sid] = external[sid]
                entry["result"] = "from --external file"
            elif kind == "approval":
                entry["message"] = render(step.get("message", ""), ctx)
                if sid not in approve:
                    raise Stop(sid, "waiting for the person's yes (Dispose)", {"message": entry["message"]})
                entry["approved"] = True
            elif kind == "oxen":
                tool = TOOL_INDEX[step["tool"]]
                args = render(step.get("args", {}), ctx)
                entry.update(tool=tool["name"], args=args, spends=tool["spends"])
                paid_ok = spend and sid in approve
                step_client = client or OxenClient()
                step_client.dry_run = not live or (tool["spends"] and not paid_ok)
                step_client.allow_spend = paid_ok
                out = call_tool(step_client, tool["name"], args)
                entry["dry_run"] = step_client.dry_run
                if step_client.dry_run and tool["spends"] and live:
                    entry["note"] = "paid step not approved: shown, not sent"
                ctx["steps"][sid] = out
                entry["result"] = out
            else:
                raise ValueError(f"unknown step type {kind}")
        except Stop as stop:
            entry["stopped"] = stop.reason
            result.update(status="stopped", stopped_at=stop.step_id, reason=stop.reason, needs=stop.needs)
            break
    return result


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--inputs", help="JSON file of inputs")
    ap.add_argument("--external", help="JSON file of results from external steps, keyed by step id")
    ap.add_argument("--live", action="store_true", help="send free calls for real")
    ap.add_argument("--spend", action="store_true", help="allow approved paid calls")
    ap.add_argument("--approve", default="", help="comma-separated step ids the person approved")
    ap.add_argument("--out", help="write the run log here")
    a = ap.parse_args(argv)

    def load(path):
        with open(path) as fh:
            return json.load(fh)

    spec = load(a.spec)
    inputs = load(a.inputs) if a.inputs else {}
    external = load(a.external) if a.external else {}
    res = run(spec, inputs, external, live=a.live, spend=a.spend, approve=[s for s in a.approve.split(",") if s])
    text = json.dumps(res, indent=2, default=str)
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(text)
    print(text)
    return 0 if res["status"] == "completed" else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
