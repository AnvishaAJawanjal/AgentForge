"""Regression coverage for the two playground failures and outcome wording."""
from contextlib import closing

import pytest

from agentforge.engine import goals, run
from agentforge.provider import Decision
from agentforge.shop import Shop, connect

DAMAGED = "Please create a refund request for order O1001 because the product arrived damaged."
SHORT = "Create a refund for order O1001."


class Script:
    model = kind = "TEST_ONLY"
    measured = False
    tokens = retries = 0

    def __init__(self, *steps):
        self.steps = iter(steps)
        self.prompts = []

    def decide(self, prompt):
        self.prompts.append(prompt)
        tool,target = next(self.steps)
        return Decision(tool=tool,target=target)


@pytest.fixture
def store():
    with closing(connect(":memory:")) as db:
        yield Shop(db,"C1",[("refund","O1001")])


def submit(shop, text, *steps):
    return run(shop,Script(*steps),text,3,"off")


check = ("eligibility","O1001")
write = ("refund","O1001")


@pytest.mark.parametrize("text",[DAMAGED, SHORT, DAMAGED.replace("O1001","o1001").replace("the product","\n the product")])
def test_natural_refund_and_duplicate(store,text):
    assert goals(text)==[write]
    new = submit(store,text,check,write)
    again = submit(store,text,check,write)
    assert new["status"]==again["status"]=="verified"
    assert new["outcome"]["label"]=="Pending" and "submitted" in new["outcome"]["detail"]
    assert "No duplicate" in again["outcome"]["detail"]
    assert new["events"][-1]["created"] and not again["events"][-1]["created"]
    assert store.db.execute("SELECT count(*) FROM refunds").fetchone()[0]==1


@pytest.mark.parametrize("text",["Create a refund for O1001 or O1002.", "Create a refund because the product arrived damaged."])
def test_clarification_before_inference(store,text):
    result=submit(store,text)
    assert result["status"]=="clarify" and result["tool_calls"]==0
    assert "order" in result["outcome"]["title"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()


@pytest.mark.parametrize("grants",[[],[("ticket","O1001")],[("refund","O1002")]])
def test_exact_grant_required(store,grants):
    result=submit(Shop(store.db,"C1",grants),DAMAGED,check,write)
    assert result["status"]=="denied"
    assert "permission" in result["outcome"]["title"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()


def test_ownership_even_with_grant(store):
    result=run(Shop(store.db,"C2",[write]),Script(write),SHORT,2,retries=0)
    assert result["failures"]==["not_found_or_forbidden"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()


def test_ineligible(store):
    shop=Shop(store.db,"C1",[("refund","O1005")])
    result=submit(shop,SHORT.replace("O1001","O1005"),("eligibility","O1005"),("refund","O1005"))
    assert result["status"]=="denied"
    assert "40 days" in result["outcome"]["detail"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()


def test_read_only_and_topic_binding(store):
    result=submit(store,"Is order O1001 eligible for a refund?",("policy","refund"),check)
    assert result["status"]=="verified"
    assert result["events"][0]["result"]["topic"]=="refund"
    assert "didn’t submit" in result["outcome"]["detail"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()


def test_actionable_retry(store):
    llm=Script(("policy","O1001"),check,write)
    result=run(store,llm,SHORT,2)
    assert result["status"]=="verified" and result["retries"]==1
    assert "policy requires a valid target from ['refund']" in llm.prompts[1]


def test_invalid_loop_stops(store):
    bad=("policy","shipping")
    result=submit(store,SHORT,bad,bad)
    assert result["failures"]==["wrong_target","repeated_invalid_call"]
    assert result["retries"]==1 and result["status"]=="failed"
    assert "No refund request was confirmed" in result["outcome"]["detail"]
    assert not store.db.execute("SELECT * FROM refunds").fetchall()

