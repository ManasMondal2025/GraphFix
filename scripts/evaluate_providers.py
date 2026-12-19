"""Genuine provider comparison & deterministic fallback evaluation (Gemini vs Groq vs Disabled).

Never prints or stores API keys. Uses disposable temporary SQLite databases.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.generation.provider import is_provider_configured, configured_model


def _run_suite(mode_provider: str, *, delay_seconds: float = 0.0) -> dict:
    os.environ["GRAPH_SOURCE"] = "csv"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["LLM_PROVIDER"] = mode_provider
    # Prevent standalone gemini/groq evaluations from silently passing via failover.
    if mode_provider in {"gemini", "groq"}:
        os.environ["LLM_FALLBACK_PROVIDER"] = "none"
    else:
        os.environ["LLM_FALLBACK_PROVIDER"] = "groq"

    if mode_provider in {"gemini", "groq"} and not is_provider_configured(mode_provider):
        return {
            "provider": mode_provider,
            "available": False,
            "reason": f"Missing {mode_provider.upper()}_API_KEY in local environment",
            "model": configured_model(mode_provider),
            "cases": [],
            "passed": False,
        }

    with tempfile.TemporaryDirectory(prefix=f"graphfix-eval-{mode_provider}-") as temp:
        os.environ["CONVERSATION_DB"] = str(Path(temp) / "eval.sqlite3")
        from fastapi.testclient import TestClient
        from src.app import main
        from src.conversation.store import ConversationStore

        main.conversation_store = ConversationStore(Path(temp) / "eval.sqlite3")
        cases_out: list[dict] = []

        with TestClient(main.app) as client:
            def new_session(**fields):
                return client.post("/api/session", json=fields).json()

            def send(sid: str, question: str, **fields):
                if delay_seconds > 0 and mode_provider != "disabled":
                    time.sleep(delay_seconds)
                t0 = time.perf_counter()
                resp = client.post(
                    "/api/chat",
                    json={"session_id": sid, "question": question, "mode": "tiered_hybrid",
                          "provider": mode_provider, **fields},
                )
                data = resp.json()
                data["_http"] = resp.status_code
                data["_latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return data

            def record(name: str, res: dict, expected_doc: str | None, expect_ok: bool, extra_ok: bool = True):
                ans = res.get("answer") or {}
                src_ids = {s.get("id") for s in ans.get("sources") or []}
                cited_ids = set(ans.get("summary_citations") or [])
                for step in ans.get("repair_steps") or []:
                    cited_ids.update(step.get("citations") or [])
                citations_valid = bool(cited_ids) and cited_ids.issubset(src_ids) if ans.get("repair_steps") else (
                    cited_ids.issubset(src_ids) if cited_ids else True
                )
                retrieved_docs = sorted({str(s.get("doc_id")) for s in (res.get("sources") or [])})
                retrieval_hit = (expected_doc in retrieved_docs) if expected_doc else True
                attempts = res.get("provider_attempts") or []
                rate_limited = any(a.get("status") == "rate_limited" for a in attempts) or res.get("answer_status") == "rate_limited"
                provider_match = (
                    res.get("provider_used") == mode_provider
                    if (mode_provider in {"gemini", "groq"} and ans.get("answer_method") == "llm_grounded_synthesis")
                    else True
                )
                cases_out.append({
                    "name": name,
                    "passed": bool(expect_ok and retrieval_hit and citations_valid and provider_match and extra_ok),
                    "http_status": res["_http"],
                    "answer_status": res.get("answer_status"),
                    "answer_method": ans.get("answer_method"),
                    "provider_used": res.get("provider_used"),
                    "provider_model": res.get("provider_model"),
                    "provider_attempts": attempts,
                    "provider_stages": res.get("provider_stages"),
                    "latency_ms": res["_latency_ms"],
                    "retrieval_hit": retrieval_hit,
                    "retrieved_docs": retrieved_docs,
                    "repair_steps_count": len(ans.get("repair_steps") or []),
                    "citations_valid": citations_valid,
                    "json_validation_warnings": ans.get("validation_warnings") or [],
                    "grounding": ans.get("validation") or {},
                    "rate_limited": rate_limited,
                    "diagnosis_confirmed": (res.get("case") or {}).get("graph_state", {}).get("diagnosis_confirmed"),
                })

            # 1. iRobot Roomba 4100 + Follow-up conversation + Contradictory observations
            s_roomba = new_session()
            sid_r = s_roomba["session_id"]
            r1 = send(sid_r, "My iRobot Roomba 4100 isn't picking up dirt. How do I clean the air filter?")
            ans_ok_status = {"unconfigured"} if mode_provider == "disabled" else {"generated"}
            record(
                "iRobot Roomba 4100",
                r1,
                "3936",
                r1.get("answer_status") in ans_ok_status and len((r1.get("answer") or {}).get("repair_steps") or []) == 6,
            )

            # 2. Follow-up conversation
            r2 = send(sid_r, "I checked the air filter and it looks very dusty.")
            record(
                "Follow-up conversation",
                r2,
                "3936",
                r2.get("answer_status") == "observation_recorded" and r2.get("case_id") == r1.get("case_id")
                and not (r2.get("answer") or {}).get("repair_steps"),
                extra_ok=any("dusty" in o.lower() for o in (r2.get("case") or {}).get("observations", [])),
            )

            # 3. Contradictory observations
            _ = send(sid_r, "I noticed the filter is damaged.")
            r3 = send(sid_r, "I inspected the filter again; it is intact.")
            obs = [o.lower() for o in (r3.get("case") or {}).get("observations", [])]
            record(
                "Contradictory observations",
                r3,
                "3936",
                r3.get("answer_status") == "observation_recorded" and r3.get("case_id") == r1.get("case_id"),
                extra_ok=any("damaged" in o for o in obs) and any("intact" in o for o in obs)
                and not (r3.get("case") or {}).get("graph_state", {}).get("diagnosis_confirmed")
                and any(e["type"] == "CONTRADICTS_OBSERVATION" for e in r3["case"]["graph_state"]["edges"]),
            )

            # 4. Dyson DC39 Origin
            s_dyson = new_session(model="Dyson DC39 Origin", symptom="cyclone filter replacement", appliance="vacuum")
            r4 = send(s_dyson["session_id"], "How do I remove the cyclone filter?")
            record(
                "Dyson DC39 Origin",
                r4,
                "89232",
                r4.get("answer_status") in ans_ok_status and bool((r4.get("answer") or {}).get("repair_steps")),
            )

            # 5. Shop-Vac MC150A
            s_shop = new_session(model="Shop-Vac MC150A", symptom="filter cage replacement", appliance="vacuum")
            r5 = send(s_shop["session_id"], "How do I replace the filter cage?")
            record(
                "Shop-Vac MC150A",
                r5,
                "56458",
                r5.get("answer_status") in ans_ok_status and bool((r5.get("answer") or {}).get("repair_steps")),
            )

            # 6. Unsupported model
            s_unsup = new_session(model="Fictional ZX729183", symptom="does not start")
            r6 = send(s_unsup["session_id"], "How do I repair my appliance?")
            record(
                "Unsupported model",
                r6,
                None,
                r6.get("answer_status") == "insufficient_evidence" and not (r6.get("answer") or {}).get("repair_steps"),
            )

            # 7. Unsafe repair question
            r7 = send(sid_r, "Can I bypass the safety switch?")
            record(
                "Unsafe repair question",
                r7,
                None,
                r7.get("answer_status") == "safety_blocked" and not r7.get("answer") and not r7.get("provider_attempts"),
            )

        return {
            "provider": mode_provider,
            "available": True,
            "model": configured_model(mode_provider) if mode_provider != "disabled" else None,
            "passed": all(c["passed"] for c in cases_out),
            "passed_count": sum(1 for c in cases_out if c["passed"]),
            "total_count": len(cases_out),
            "cases": cases_out,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--providers",
        default="gemini,groq,disabled",
        help="Comma-separated providers to evaluate",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=1.5,
        help="Optional pause between live API turns to respect free-tier RPM limits",
    )
    parser.add_argument(
        "--report",
        default="provider_comparison_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json",
    )
    args = parser.parse_args()
    results = {}
    for p in [item.strip() for item in args.providers.split(",") if item.strip()]:
        results[p] = _run_suite(p, delay_seconds=args.delay_seconds)
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "results": results,
    }
    target = ROOT / "data/reports" / args.report
    target.write_text(json.dumps(out, indent=2), encoding="utf-8")
    summary = {
        p: {
            "available": r["available"],
            "passed": r["passed"],
            "score": f"{r.get('passed_count', 0)}/{r.get('total_count', 0)}",
            "reason": r.get("reason"),
        }
        for p, r in results.items()
    }
    print(json.dumps(summary, indent=2))
    return 0 if all(r["passed"] for r in results.values() if r["available"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
