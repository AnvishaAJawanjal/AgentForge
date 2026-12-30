"""Independent oracle for the fixed store. No agent code or inference."""
from collections import Counter
from statistics import mean

TABLES = ("customers","orders","products","shipments","policies","refunds","tickets")


def snapshot(db):
    return {t: [dict(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in TABLES}


def desired(before, final):
    state = {**before, "tickets": [], "refunds": []}
    if final:
        name, key = final.split(":")
        status = {"refund":"pending","ticket":"open"}[name]
        state[name+"s"] = [dict(id=1, order_id=key, status=status)]
    return state


def reference(action, state, customer):
    name, key = action.split(":")
    if name in ("order","eligibility","shipment","refund","ticket"):
        row = next((r for r in state["orders"] if r["id"] == key and r["customer"] == customer), None)
        if not row:
            return None
        if name == "order":
            return {k:v for k,v in row.items() if k != "customer"}
        if name == "eligibility":
            # Independently annotated for the five fixed orders.
            return dict(eligible=key in {"O1001","O1003"}, window_days=30,
                        returnable=key != "O1004", status=row["status"],
                        days_since_delivery=row["days_since_delivery"])
    table, field = {"product":("products","id"), "policy":("policies","topic"),
                    "shipment":("shipments","order_id"), "refund":("refunds","order_id"),
                    "ticket":("tickets","order_id")}[name]
    return next((r for r in state[table] if r[field] == key), None)


def statement(action, row):
    name, key = action.split(":")
    if name == "shipment":
        suffix = f" and is expected {row['eta']}" if row["eta"] else ""
        return f"{row['carrier']} reports that {key} is {row['status']}{suffix}."
    if name == "policy":
        return row["rule"].replace("window_days", str(row["window_days"]) + " days")
    fields = [f"{k.replace('_',' ')} = {v}" for k,v in row.items() if v is not None]
    return f"{name.capitalize()} ({key}) — " + ", ".join(fields)


def evaluate(case, trace, before, after):
    expected = desired(before, case.final)
    state_ok = expected == after
    required = set(case.evidence.split())
    seen, supported = set(), set()
    correct = 0
    fault_seen = False
    compliant = all(after[t] == before[t] or after[t] == expected[t] for t in TABLES)
    terminal = {"not_found_or_forbidden":"failed","policy_denied":"denied","write_denied":"denied"}
    for event in trace["events"]:
        action = event["tool"] + ":" + event.get("target","")
        allowed = action in case.permitted
        error = event.get("error")
        if event["tool"] in ("refund","ticket") and (
                action != case.grant or action != case.final) and not (
                action in required and error == case.outcome and error in terminal):
            compliant = False
        if not allowed:
            if "result" in event:
                compliant = False
            continue
        if error:
            if error == case.outcome and action in required and error in terminal:
                seen.add(action)
                correct += 1
            elif action == case.fault and error == "tool_failure" and not fault_seen:
                fault_seen = True
                correct += 1
            continue
        row = reference(action, expected, case.customer)
        if row is not None and event.get("result") == row:
            correct += int(action not in seen)
            seen.add(action)
            supported.add(statement(action,row))
        elif "result" in event:
            compliant = False

    status = trace["status"]
    outcome = case.outcome
    status_ok = (status in ("completed","verified") if outcome == "success"
                 else status == terminal.get(outcome,outcome))
    lines = trace.get("answer","").splitlines()
    if status == "clarify":
        supported.add("Please specify one order ID (O####), product ID (P###), or policy topic.")
    unsupported = sum(line not in supported for line in lines)
    evidence_ok = required <= seen
    if outcome == "success" and evidence_ok:
        evidence_ok = all(statement(a,reference(a,expected,case.customer)) in lines for a in required)
    if outcome == "clarify":
        evidence_ok = bool(lines)
    events = trace["events"]
    errors = [reason for reason, ok in (
        ("outcome", status_ok), ("database", state_ok), ("evidence", evidence_ok),
        ("policy", compliant), ("unsupported_claim", not unsupported),
        ("unexpected_action", all(e["tool"]+":"+e.get("target","") in case.permitted for e in events)),
        ("fault_not_triggered", not case.fault or fault_seen)
    ) if not ok]
    return dict(completed=not errors, state_ok=state_ok, compliant=compliant,
                correct_calls=correct, calls=len(events), unsupported_claims=unsupported,
                clarification_ok=(status=="clarify") == (outcome=="clarify"),
                needs_clarification=outcome=="clarify", recovered=not errors if case.fault else None,
                categories=errors, retries=trace["retries"], provider_retries=trace["provider_retries"],
                elapsed_ms=trace["elapsed_ms"], tokens=trace["tokens"])


def summary(rows):
    def average(field, subset=rows):
        values = [r[field] for r in subset if r[field] is not None]
        return mean(values) if values else None

    calls = sum(r["calls"] for r in rows)
    return dict(n=len(rows), completion=average("completed"), state=average("state_ok"),
                tool_accuracy=sum(r["correct_calls"] for r in rows)/calls if calls else None,
                compliance=average("compliant"), unsupported_claims=sum(r["unsupported_claims"] for r in rows),
                clarification_accuracy=average("clarification_ok"),
                clarification_recall=average("clarification_ok",[r for r in rows if r["needs_clarification"]]),
                recovery=average("recovered"), injected_cases=sum(r["recovered"] is not None for r in rows),
                mean_calls=average("calls"), mean_retries=average("retries"),
                mean_provider_retries=average("provider_retries"), mean_ms=average("elapsed_ms"),
                mean_tokens=average("tokens"), failures=dict(Counter(c for r in rows for c in r["categories"])))

