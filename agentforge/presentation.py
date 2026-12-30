"""Plain-language outcomes derived from the current trace, without inference."""


def eligibility_reason(row):
    if not row["returnable"]:
        return "This item is nonreturnable."
    if row["status"] != "delivered":
        return "The order hasn’t been delivered yet. Check again after delivery."
    return (f"Delivery was {row['days_since_delivery']} days ago. "
            f"The refund window is {row['window_days']} days.")


def describe(tool, target, row, created):
    if tool == "refund":
        reason = ("I submitted a simulated refund request." if created else
                  "The existing request is still on file. No duplicate was created." if created is False
                  else "The store has a refund request on file.")
        return (f"Refund request #{row['id']} for {target} is {row['status']}.",
                reason + " No money has been returned. Keep this request number for follow-up.")
    if tool == "ticket":
        action = "I opened" if created else "You already have"
        return (f"{action} support ticket #{row['id']} for {target}.",
                f"The ticket is {row['status']}. Use this number when following up.")
    if tool == "eligibility":
        if row["eligible"]:
            return (f"Order {target} qualifies for a refund.",
                    f"The order was delivered {row['days_since_delivery']} days ago, within the {row['window_days']}-day window. "
                    f"This check didn’t submit a request. To proceed, ask for a refund for {target} and confirm it.")
        return (f"Order {target} doesn’t qualify for a refund.",
                eligibility_reason(row) + " This check didn’t submit a request.")
    if tool == "shipment":
        return (f"Shipment {target} is {row['status']}.",
                f"Carrier: {row['carrier']}." + (f" Expected {row['eta']}." if row["eta"] else ""))
    if tool == "order":
        return (f"Order {target} is {row['status']}.",
                f"You paid ${row['paid_cents']/100:,.2f} for {row['quantity']} × {row['product']}.")
    if tool == "product":
        return (f"{row['name']} costs ${row['cents']/100:,.2f}.",
                "This product is returnable." if row["returnable"] else "This product is nonreturnable.")
    return (f"{target.title()} policy", row["rule"].replace("window_days",f"{row['window_days']} days"))


def outcome(trace, required, ambiguous=False):
    status = trace["status"]
    events = trace["events"]
    results = {(e["tool"],e["target"]):e["result"] for e in events if "result" in e}
    writes = [e for e in events if e.get("tool") in ("ticket","refund") and "result" in e]
    if status in ("completed","verified"):
        parts = []
        for tool,key in required:
            created = next((e.get("created") for e in writes if (e["tool"],e["target"])==(tool,key)), None)
            parts.append(describe(tool,key,results[tool,key],created))
        pending = any(e["result"].get("status")=="pending" for e in writes)
        return ("Pending" if pending else "Completed", " ".join(p[0] for p in parts),
                " ".join(p[1] for p in parts))

    if writes:
        return ("Failed", "I couldn’t confirm the whole request.",
                "Part of it may have been saved. Check the recorded actions before trying again.")
    tool,key = next(((t,k) for t,k in required if not k or t in ("refund","ticket")),
                    required[0] if required else ("",""))
    if status=="clarify":
        if tool=="product":
            return "Clarification", "Which product do you mean?", "Please include its catalog ID, such as P101."
        if tool=="policy":
            return "Clarification", "Which policy would you like to see?", "Choose refunds, shipping or support."
        if key:
            return "Clarification", f"What would you like me to do with {key}?", "Please describe one action at a time."
        question = "Which one of those orders should I use?" if ambiguous else "What’s your order number?"
        return "Clarification", question, "Please include one order ID, such as O1001, with your request."
    code = trace["failures"][-1] if trace["failures"] else status
    if status in ("provider_unavailable","unsupported","budget_exhausted"):
        code = status
    if code=="policy_denied":
        eligibility = results.get(("eligibility",key))
        reason = eligibility_reason(eligibility) if eligibility and not eligibility["eligible"] else "Check the order’s refund eligibility for details."
        return "Failed", f"The store declined the refund request for {key}.", reason
    if code=="write_denied" and tool in ("refund","ticket"):
        return ("Failed", f"I didn’t have permission to submit a {tool} for {key}.",
                f"Ask for the {tool} for {key} again and confirm the proposed action and order.")
    messages = {
        "write_denied": ("The store blocked an unrequested action.", "Try again with one specific request."),
        "not_found_or_forbidden": ("I couldn’t find that record for this customer.", "Check the ID and make sure it belongs to your account."),
        "provider_unavailable": ("I couldn’t reach the local model.", "Check Ollama and refresh the model list before trying again."),
        "unsupported": ("I can’t perform that action in this store.", "Try tracking a shipment, checking a refund or opening a support ticket."),
        "tool_failure": ("The store didn’t respond.", "Please try again in a moment."),
        "verification_failed": ("I couldn’t verify the result.", "Check the order before retrying."),
        "budget_exhausted": ("I couldn’t finish all the steps.", "Try asking for one action at a time."),
    }
    title,detail = messages.get(code, (
        "I couldn’t match the request to a valid store action.",
        f"Check the write permission for {key} and try the other local model. No refund request was confirmed." if tool=="refund"
        else "Try one action with the exact order or product ID. If it persists, try the other local model."))
    return "Failed",title,detail

