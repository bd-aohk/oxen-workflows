#!/usr/bin/env python3
"""Estimate what a planned tool or pipeline will cost on Oxen, from real prices.

    python3 estimate_cost.py usage.json --live      # fetch prices from the public catalog (no key)
    python3 estimate_cost.py usage.json             # use prices written into the file
    python3 estimate_cost.py usage.json --live --json

usage.json:
    {
      "budget_per_month": 50,
      "retries": 2.5,                     # tries per keeper until tested; default 1
      "items": [
        {"label": "panel drafts", "model": "nano-banana-2-edit",
         "per_run": {"images": 4}, "runs_per_month": 32},
        {"label": "teaser clip", "model": "bytedance-seedance-2-5-reference-to-video",
         "per_run": {"seconds": 5, "resolution": "720p"}, "runs_per_month": 4, "retries": 2}
      ]
    }

Usage keys by pricing method (read the model's "pricing" to see which it uses):
    per_image                  images, and optionally quality + resolution (e.g. "high", "2K")
    per_video_output_second    seconds, optionally resolution ("480p", "720p", "1080p", "4k") or with_audio
    per_character              characters
    per_audio_output_second    seconds
    per_audio_input_second     input_seconds
    token                      input_tokens, output_tokens, optionally cached_input_tokens

Comparing candidate models for one need? Give each candidate the same "option_of"
(e.g. "option_of": "panel drafts"). Options are priced side by side, and the total
counts only the most expensive option per need, so alternatives aren't added up.

An item may carry its own "pricing" object instead of being fetched. Prices change:
the report says when they were read. Model reads are public, so no key is needed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oxen_client import OxenClient  # noqa: E402


class PricingError(ValueError):
    pass


def unit_cost(pricing: Dict[str, Any], usage: Dict[str, Any]) -> float:
    """Cost of one run with this usage, under this pricing object."""
    method = pricing.get("method")
    if method == "per_image":
        n = usage.get("images", 1)
        grid = pricing.get("cost_per_image_grid") or {}
        q, r = usage.get("quality"), usage.get("resolution")
        if q and r:
            if q not in grid or r not in grid[q]:
                raise PricingError(f"no price for quality={q!r} resolution={r!r}; grid has {json.dumps(grid)}")
            return grid[q][r] * n
        return _need(pricing, "cost_per_image") * n
    if method == "per_video_output_second":
        s = _usage(usage, "seconds")
        res = usage.get("resolution")
        if res:
            table = pricing.get("cost_per_second_by_resolution") or {}
            if res not in table:
                raise PricingError(f"no price for resolution={res!r}; model has {sorted(table) or 'one rate'}")
            return table[res] * s
        if usage.get("with_audio"):
            return _need(pricing, "cost_per_second_with_audio") * s
        return _need(pricing, "cost_per_second") * s
    if method == "per_character":
        return _need(pricing, "cost_per_character") * _usage(usage, "characters")
    if method == "per_audio_output_second":
        return _need(pricing, "cost_per_second") * _usage(usage, "seconds")
    if method == "per_audio_input_second":
        return _need(pricing, "cost_per_input_second") * _usage(usage, "input_seconds")
    if method == "token":
        cost = _need(pricing, "input_cost_per_token") * usage.get("input_tokens", 0)
        cost += _need(pricing, "output_cost_per_token") * usage.get("output_tokens", 0)
        if usage.get("cached_input_tokens"):
            cost += _need(pricing, "cached_input_cost_per_token") * usage["cached_input_tokens"]
        return cost
    raise PricingError(f"unknown pricing method {method!r}: {json.dumps(pricing)}; work it out by hand")


def _need(pricing: Dict[str, Any], key: str) -> float:
    if key not in pricing:
        raise PricingError(f"pricing has no {key!r}: {json.dumps(pricing)}")
    return float(pricing[key])


def _usage(usage: Dict[str, Any], key: str) -> float:
    if key not in usage:
        raise PricingError(f"usage needs {key!r} for this model")
    return float(usage[key])


def estimate(plan: Dict[str, Any], client: Optional[OxenClient] = None) -> Dict[str, Any]:
    default_retries = float(plan.get("retries", 1))
    rows: List[Dict[str, Any]] = []
    total = 0.0
    options: Dict[str, float] = {}
    for item in plan["items"]:
        row: Dict[str, Any] = {"label": item.get("label", item["model"]), "model": item["model"]}
        if item.get("option_of"):
            row["option_of"] = item["option_of"]
        try:
            pricing = item.get("pricing")
            if pricing is None:
                if client is None:
                    raise PricingError("no pricing in the file; run with --live to read it from the catalog")
                obj = client.get_model(item["model"])
                pricing = (obj.get("model", obj) if isinstance(obj, dict) else {}).get("pricing")
                if not pricing:
                    raise PricingError("the catalog lists no pricing for this model")
            retries = float(item.get("retries", default_retries))
            per_run = unit_cost(pricing, item.get("per_run", {}))
            runs = float(item.get("runs_per_month", 1))
            month = per_run * retries * runs
            row.update(pricing_method=pricing.get("method"), per_run=round(per_run, 4), retries=retries,
                       runs_per_month=runs, per_month=round(month, 2))
            if item.get("option_of"):
                options[item["option_of"]] = max(options.get(item["option_of"], 0.0), month)
            else:
                total += month
        except PricingError as exc:
            row["error"] = str(exc)
        rows.append(row)
    total += sum(options.values())
    out: Dict[str, Any] = {"items": rows, "total_per_month": round(total, 2),
                           "options_counted_at_most_expensive": sorted(options),
                           "priced_on": dt.date.today().isoformat(),
                           "unpriced": [r["label"] for r in rows if "error" in r]}
    if "budget_per_month" in plan:
        budget = float(plan["budget_per_month"])
        out["budget_per_month"] = budget
        out["within_budget"] = total <= budget
    return out


def report(result: Dict[str, Any]) -> str:
    lines = [f"{'Item':28} {'Model':42} {'Per run':>9} {'x tries':>7} {'Runs/mo':>8} {'Per month':>10}"]
    for r in result["items"]:
        label = (f"{r['label']} (option)" if r.get("option_of") else r["label"])[:28]
        if "error" in r:
            lines.append(f"{label:28} {r['model'][:42]:42}  NOT PRICED: {r['error']}")
        else:
            lines.append(f"{label:28} {r['model'][:42]:42} {r['per_run']:>9.4f} {r['retries']:>7g} "
                         f"{r['runs_per_month']:>8g} {r['per_month']:>10.2f}")
    lines.append(f"{'Total per month':>98} {result['total_per_month']:>10.2f}")
    if result.get("options_counted_at_most_expensive"):
        lines.append("Alternatives (option_of) counted once, at the most expensive option: "
                     + ", ".join(result["options_counted_at_most_expensive"]))
    if "budget_per_month" in result:
        verdict = "within" if result["within_budget"] else "OVER"
        lines.append(f"Budget {result['budget_per_month']:.2f}/month: {verdict} budget.")
    lines.append(f"Prices in USD, read {result['priced_on']}. They change: re-run before relying on them.")
    if result["unpriced"]:
        lines.append("Not included in the total: " + ", ".join(result["unpriced"]))
    return "\n".join(lines)


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("usage")
    ap.add_argument("--live", action="store_true", help="read prices from the public Oxen catalog")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    a = ap.parse_args(argv)
    with open(a.usage) as fh:
        plan = json.load(fh)
    result = estimate(plan, OxenClient() if a.live else None)
    print(json.dumps(result, indent=2) if a.json else report(result))
    return 0 if not result["unpriced"] else 4


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
