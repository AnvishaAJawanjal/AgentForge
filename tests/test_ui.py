"""Streamlit regression tests. No inference or writes to experiment files."""
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

import workspace as ws
from agentforge.provider import Decision

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def ui(monkeypatch):
    monkeypatch.setattr(ws, "installed", lambda: {*ws.MODELS, ws.EMBED})
    monkeypatch.setattr(ws.Live, "decide", lambda *_: pytest.fail("Unexpected inference"))
    monkeypatch.setattr(ws.Live, "embed", lambda *_: pytest.fail("Unexpected embedding"))
    monkeypatch.setenv("AF_PROVIDER","ollama")
    monkeypatch.setenv("AF_URL","http://127.0.0.1:11434")
    return AppTest.from_file(str(APP),default_timeout=20)


def button(app,label):
    return next(b for b in app.button if b.label==label)


def go(app,page):
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception


def test_load_and_examples(ui):
    ui.run()
    assert not ui.exception
    button(ui,"Run agent").click().run()
    assert ui.info and "store" not in ui.session_state
    assert ui.selectbox[1].options==list(ws.MODELS)
    assert len(ui.selectbox)==2 and not ui.checkbox
    assert ui.expander[0].label=="Advanced Settings"
    assert len(ui.expander[0].selectbox)==2
    button(ui,"Track a shipment").click().run()
    assert ui.text_area[0].value.startswith("Track")
    assert not button(ui,"Run agent").disabled


def test_offline(ui,monkeypatch):
    monkeypatch.setattr(ws,"installed",lambda:None)
    ui.run()
    button(ui,"Refresh models").click().run()
    assert ui.warning and button(ui,"Run agent").disabled
    monkeypatch.setattr(ws,"installed",lambda:set(ws.MODELS))
    button(ui,"Refresh models").click().run()
    assert ui.radio[0].options==["Lexical","Off"]


def test_explicit_action_and_no_duplicate(ui,monkeypatch):
    calls=[]
    def decide(provider,prompt):
        calls.append(provider.model)
        return Decision(tool="shipment",target="O1002")
    monkeypatch.setattr(ws.Live,"check",lambda *_: ["completion"])
    monkeypatch.setattr(ws.Live,"decide",decide)
    ui.run()
    ui.selectbox[0].select(2)
    ui.selectbox[1].select_index(1)
    ui.text_area[0].set_value("Track O1002").run()
    button(ui,"Run agent").click().run()
    assert not ui.exception and ui.session_state["last"][1]["status"]=="verified"
    assert ui.expander[0].label=="Technical details"
    assert len(ui.expander[0].metric)==5
    assert "in transit" in ui.session_state["last"][1]["outcome"]["title"]
    ui.run()
    assert calls==[ws.MODELS[1]] and button(ui,"Run agent").disabled
    button(ui,"Enable another run of this request").click().run()
    assert not button(ui,"Run agent").disabled and len(calls)==1


def test_session_store_and_memory_isolation(ui,monkeypatch):
    monkeypatch.setattr(ws.Live,"check",lambda *_: ["completion"])
    steps=iter(["finish","ticket","ticket","ticket"])
    def decide(*args):
        tool=next(steps)
        return Decision(tool=tool,target="O1001" if tool=="ticket" else "")
    monkeypatch.setattr(ws.Live,"decide",decide)
    def run(snapshot):
        return ws.execute(snapshot,3,ws.MODELS[0],"Open a ticket for O1001",("ticket","O1001"),"lexical")
    first,snapshot=run(None)
    assert first["status"]=="verified"
    again,_=run(snapshot)
    assert again["sources"]==[first["task_id"]]
    fresh,_=run(None)
    assert not fresh["sources"]


def test_refund_outcome_before_details(ui,monkeypatch):
    steps = iter(["eligibility","refund"])
    monkeypatch.setattr(ws.Live,"check",lambda *_: ["completion"])
    monkeypatch.setattr(ws.Live,"decide",lambda *_: Decision(tool=next(steps),target="O1001"))
    ui.run()
    ui.selectbox[0].select(2)
    ui.text_area[0].set_value("Please create a refund request for order O1001 because the product arrived damaged.").run()
    button(ui,"Run agent").click().run()
    assert "store" not in ui.session_state and "last" not in ui.session_state
    assert any("O1001" in item.value for item in ui.markdown)
    button(ui,"Confirm refund").click().run()
    assert not ui.exception
    assert ui.session_state["last"][1]["outcome"]["label"]=="Pending"
    assert ui.expander[0].label=="Technical details"
    assert len(ui.expander[0].metric)==5
    assert not any("order id =" in t.value for t in ui.text)
    button(ui,"Enable another run of this request").click().run()
    button(ui,"Run agent").click().run()
    assert button(ui,"Confirm refund") and "last" not in ui.session_state


def test_eligibility_runs_directly_without_grant(ui,monkeypatch):
    observed=[]
    def check(provider,prompt):
        observed.append(prompt)
        return Decision(tool="eligibility",target="O1001")
    monkeypatch.setattr(ws.Live,"check",lambda *_: ["completion"])
    monkeypatch.setattr(ws.Live,"decide",check)
    ui.run()
    ui.selectbox[0].select(2).run()
    button(ui,"Check eligibility").click().run()
    assert not observed
    button(ui,"Run agent").click().run()
    assert len(observed)==1 and '"authorized_writes": []' in observed[0]
    assert "didn’t submit" in ui.session_state["last"][1]["outcome"]["detail"]


def test_cancel_and_retarget_ticket(ui,monkeypatch):
    ui.run()
    ui.selectbox[0].select(2).run()
    button(ui,"Open a ticket").click().run()
    button(ui,"Run agent").click().run()
    assert any("O1002" in m.value for m in ui.markdown)
    button(ui,"Cancel").click().run()
    assert "proposal" not in ui.session_state and "store" not in ui.session_state
    button(ui,"Run agent").click().run()
    ui.text_area[0].set_value("Open a ticket for O1005").run()
    assert "proposal" not in ui.session_state and "store" not in ui.session_state
    button(ui,"Run agent").click().run()
    assert any("O1005" in m.value for m in ui.markdown)
    monkeypatch.setattr(ws.Live,"check",lambda *_: ["completion"])
    monkeypatch.setattr(ws.Live,"decide",lambda *_:Decision(tool="ticket",target="O1005"))
    button(ui,"Confirm ticket").click().run()
    assert ui.session_state["last"][1]["events"][0]["result"]["order_id"]=="O1005"


def test_settings_change_invalidates_proposal(ui):
    ui.run()
    button(ui,"Request a refund").click().run()
    button(ui,"Run agent").click().run()
    ui.selectbox[1].select_index(1).run()
    assert "proposal" not in ui.session_state and "store" not in ui.session_state
    assert "Confirm refund" not in [b.label for b in ui.button]


def test_unresolved_order_cannot_authorize(ui,monkeypatch):
    monkeypatch.setattr(ws.Live,"check",lambda *_:["completion"])
    ui.run()
    ui.text_area[0].set_value("Request a refund for O1001 or O1002").run()
    button(ui,"Run agent").click().run()
    assert ui.session_state["last"][1]["status"]=="clarify"
    assert "proposal" not in ui.session_state


def test_two_writes_require_separate_requests(ui):
    ui.run()
    ui.text_area[0].set_value("Create a refund and open a ticket for O1001").run()
    button(ui,"Run agent").click().run()
    assert ui.info and "store" not in ui.session_state and "proposal" not in ui.session_state


@pytest.mark.parametrize("request_text,action",[
    ("Please refund my order o1001","refund"),
    ("I want a refund for O1001","refund"),
    ("Raise a support ticket for O1001","ticket"),
])
def test_natural_write_preview(ui,request_text,action):
    ui.run()
    ui.text_area[0].set_value(request_text).run()
    button(ui,"Run agent").click().run()
    assert ui.session_state["proposal"][3]==(action,"O1001")
    assert "store" not in ui.session_state


def test_refund_question_is_read_only(ui,monkeypatch):
    monkeypatch.setattr(ws.Live,"check",lambda *_:["completion"])
    monkeypatch.setattr(ws.Live,"decide",lambda *_:Decision(tool="eligibility",target="O1001"))
    ui.run()
    ui.selectbox[0].select(2)
    ui.text_area[0].set_value("Can I request a refund for O1001?").run()
    button(ui,"Run agent").click().run()
    assert ui.session_state["last"][0][3] is None
    assert ui.session_state["last"][1]["status"]=="verified"


def test_no_artifacts(ui,monkeypatch):
    monkeypatch.setattr(ws,"reports",lambda: iter(()))
    ui.run()
    go(ui,"Experiment Lab")
    assert "No readable" in ui.info[0].value


def test_recorded_views(ui,monkeypatch,tmp_path):
    monkeypatch.setattr(ws,"ROOT",tmp_path)
    assert any(doc["config"]["suite"]=="full" for _,doc in ws.reports())
    ui.run()
    go(ui,"Experiment Lab")
    assert any("Held-out" in s.value for s in ui.subheader)
    assert any("Development" in s.value for s in ui.subheader)
    assert len(ui.get("download_button"))==3
    go(ui,"Execution Trace")
    ui.selectbox[1].select("Failed only").run()
    assert ui.error and not ui.exception
    go(ui,"Memory Explorer")
    assert any("Verified recovery" in s.value for s in ui.subheader)

