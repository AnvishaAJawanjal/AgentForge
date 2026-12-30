import json
import math

FIX = {
    "invalid_arguments": "Use the exact identifier and required target format.",
    "tool_failure": "Retry the failed operation with the original validated target.",
    "verification_failed": "Fetch fresh evidence for every outstanding goal before finishing.",
    "wrong_target": "Match the tool target to the identifier supplied in the task.",
    "not_found_or_forbidden": "Recheck the supplied identifier. Never substitute another customer's order.",
}


class Memory:
    def __init__(self, db, customer, mode, provider):
        self.db, self.owner, self.mode, self.provider = db, customer, mode, provider
        if mode not in ("semantic", "lexical", "off"):
            raise ValueError("Invalid memory mode")
        self.method = "semantic/" + provider.embed_model if mode == "semantic" else mode
        db.execute("""CREATE TABLE IF NOT EXISTS lessons(
            owner TEXT, method TEXT, task TEXT, failure TEXT, strategy TEXT,
            source_run TEXT, model TEXT, outcome TEXT, vector TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(owner,method,task,failure))""")

    def reset(self):
        with self.db:
            self.db.execute("DELETE FROM lessons WHERE owner=?", (self.owner,))

    def retrieve(self, task):
        if self.mode == "off":
            return []
        self.vector = self.provider.embed(task) if self.mode == "semantic" else []
        rows = self.db.execute("SELECT * FROM lessons WHERE owner=? AND method=? ORDER BY rowid DESC LIMIT 500",
                               (self.owner, self.method))
        ranked = []
        for row in rows:
            if self.vector:
                b = json.loads(row["vector"])
                if len(b) != len(self.vector):
                    continue
                score = math.sumprod(self.vector, b) / max(1e-10, math.hypot(*self.vector)*math.hypot(*b))
            else:
                x, y = set(task.split()), set(row["task"].split())
                score = len(x & y) / len(x | y)
            if score >= .5 and row["failure"] in FIX:
                # Reconstruct advice only from known categories and verified tool names.
                steps = row["strategy"].split(",")
                allowed = {"order","shipment","product","policy","eligibility","refund","ticket"}
                if set(steps) <= allowed:
                    hint = FIX[row["failure"]] + " Verified actions: " + ", ".join(steps)
                    ranked.append((score, row["source_run"], hint))
        return sorted(ranked, reverse=True)[:3]

    def learn(self, task, trace):
        if self.mode == "off" or trace["status"] != "verified":
            return
        verified = {(c["tool"], c["target"]) for c in trace["checks"] if c["passed"]}
        actions = dict.fromkeys(e["tool"] for e in trace["events"] if "result" in e
                                and (e["tool"], e["target"]) in verified)
        if not actions:
            return
        with self.db:
            for error in set(trace["failures"]) & FIX.keys():
                self.db.execute("""INSERT OR IGNORE INTO lessons
                    (owner,method,task,failure,strategy,source_run,model,outcome,vector)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (self.owner, self.method, task, error, ",".join(actions), trace["task_id"],
                     trace["model"], "verified_recovery", json.dumps(self.vector)))

