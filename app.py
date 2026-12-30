"""AgentForge local Streamlit workspace."""
from html import escape
import sqlite3

import streamlit as st

import workspace as ws
from agentforge.engine import goals
from agentforge.shop import WRITES
from agentforge.provider import Unavailable
from benchmark.cases import CASES

st.set_page_config(page_title="AgentForge", layout="wide")
st.html("""<style>
.stMainBlockContainer {max-width:1120px;padding-top:3.8rem;padding-bottom:4rem}
[data-testid="stSidebar"] {border-right:1px solid #dfe7e7}
[data-testid="stSidebar"] h2 {font-size:1.4rem;letter-spacing:-.04em}
h1 {font-size:1.85rem!important;letter-spacing:-.035em}
h3 {font-size:1.1rem!important;letter-spacing:-.015em}
[data-testid="stMetricValue"] {font-size:1.24rem!important;font-weight:600}
.af-table {overflow-x:auto;margin:0 0 .5rem}
.af-table table {width:100%;font-size:.88rem;font-variant-numeric:tabular-nums;border-collapse:collapse}
.af-table th,.af-table td {padding:.68rem .6rem;text-align:right;white-space:nowrap;border-bottom:1px solid #dfe7e7}
.af-table th {font-size:.8rem;background:#f5f7f7;color:#495e60;font-weight:600}
.af-table :is(td,th):first-child {text-align:left;font-weight:600}
.af-track {height:8px;background:#e6eeee;border-radius:2px;margin:.4rem 0 .95rem}
.af-fill {background:#08796f;height:100%;border-radius:2px}
.af-label {display:flex;justify-content:space-between;font-size:.88rem;font-variant-numeric:tabular-nums}
</style>""")
state = st.session_state
CASES_BY_ID = {c.id:c for c in CASES}
PAGES = ["Agent Playground", "Experiment Lab", "Execution Trace", "Memory Explorer"]
SUGGESTIONS = {
    "Track a shipment": "Track shipment O1002.",
    "Check eligibility": "Is order O1001 eligible for a refund?",
    "Request a refund": "Please create a refund request for order O1001 because the product arrived damaged.",
    "Open a ticket": "Open a support ticket for order O1002.",
}


def table(headers, rows):
    def cells(tag, values):
        return "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values)
    body = "".join("<tr>"+cells("td",row)+"</tr>" for row in rows)
    st.html('<div class="af-table"><table><thead><tr>'+cells("th",headers)+
            "</tr></thead><tbody>"+body+"</tbody></table></div>")


def metrics(t):
    values = [("Status", t["status"].replace("_"," ").title()),
              ("Latency", f'{t["elapsed_ms"]/1000:.2f} s'), ("Tool calls",t["tool_calls"]),
              ("Retries", t["retries"]), ("Tokens",t["tokens"] if t["tokens"] is not None else "—")]
    for col,(name,value) in zip(st.columns(len(values)),values):
        col.metric(name,value)


def show_outcome(result):
    label = result["label"]
    color = {"Completed":"#08796f","Pending":"#946217","Failed":"#a13c35",
             "Clarification":"#415c77"}[label]
    st.html(f'<section style="border-left:3px solid {color};padding:.2rem 1rem">'
            f'<strong style="color:{color};font-size:.85rem">{label}</strong>'
            f'<div style="font-weight:600;font-size:1.22rem;margin:.25rem 0">{escape(result["title"])}</div>'
            f'<div>{escape(result["detail"])}</div></section>')


def details(t):
    st.caption(f'Agent retries {t["retries"]} · Provider retries {t["provider_retries"]} · '
               f'Verification checks {len(t["checks"])}')
    if not t["events"]:
        st.write("No tool calls recorded.")
    for n,e in enumerate(t["events"],1):
        with st.container(border=True):
            st.markdown(f'**{n:02}  ·  {e["tool"]}**  `{e.get("target","target unavailable")}`')
            if e.get("error"):
                st.warning(e["error"].replace("_"," ").capitalize(),icon="⚠️")
            if "result" in e:
                st.json(e["result"])
    if t["failures"]:
        st.caption("Recorded errors · "+" → ".join(t["failures"]))
    if t["checks"]:
        table(["Verification", "Target", "Outcome"],
              [(v["tool"],v["target"],"Passed" if v["passed"] else "Failed") for v in t["checks"]])


@st.cache_data(ttl=15,show_spinner=False)
def discover():
    return ws.installed()


def settings():
    available = discover()
    models = [m for m in ws.MODELS if m in (available or set())]
    with st.expander("Advanced Settings"):
        a,b = st.columns(2)
        version = a.selectbox("Agent", list(ws.AGENTS), index=2, format_func=ws.AGENTS.get)
        model = b.selectbox("Ollama model",models,placeholder="No compatible models found",disabled=not models)
        mode = "off"
        if version == 3:
            modes = (["semantic"] if ws.EMBED in (available or set()) else []) + ["lexical","off"]
            mode = st.radio("Memory",modes,horizontal=True,format_func=lambda x:
                            "Semantic · all-minilm" if x=="semantic" else x.title())
            if "semantic" not in modes:
                st.caption("Semantic retrieval requires all-minilm:latest.")
        st.caption("Simulated customer C1 owns O1001, O1002, O1004 and O1005. Products include P101 and P102.")
        if st.button("Refresh models"):
            state.pop("proposal",None)
            discover.clear()
            st.rerun()
        if "store" in state and st.button("Reset session store and lessons"):
            for k in ("store","submitted","last","proposal"):
                state.pop(k,None)
            st.rerun()
    if not models:
        st.warning("Start Ollama on port 11434, then refresh models in Advanced Settings." if available is None
                   else "No supported Qwen model is installed. Check Advanced Settings.")
    return version,model,mode


def suggest(text):
    state.request = text
    state.pop("proposal",None)


def confirm_write(action,order):
    refund = action=="refund"
    with st.container(border=True):
        st.subheader("Confirm refund request" if refund else "Confirm support ticket")
        verb = "Submit a simulated refund request" if refund else "Open a simulated support ticket"
        st.markdown(f"{verb} for **order {order}**?")
        st.caption("The store checks eligibility first. A new request stays pending. No money moves."
                   if refund else "The store will open a ticket or return the existing ticket for this order.")
        with st.container(horizontal=True):
            confirmed = st.button("Confirm refund" if refund else "Confirm ticket",type="primary")
            if st.button("Cancel"):
                state.pop("proposal",None)
                st.rerun()
    return confirmed


def playground():
    st.caption("Ask about an order, check a refund or open a support ticket in the simulated store.")
    request = st.text_area("Customer request",key="request",height=120,max_chars=600,
                           placeholder="What can I help you with? Try “Where is my order O1002?”").strip()
    controls = st.container()
    response = st.container()
    with st.container(horizontal=True):
        for label,text in SUGGESTIONS.items():
            st.button(label,on_click=suggest,args=(text,))
    version,model,mode = settings()

    # The proposal is a preview only. Never persist a grant across runs.
    tasks = goals(request)
    writes = [(action,key) for action,key in tasks if action in WRITES]
    resolved = all(key for _,key in tasks)
    proposal = writes[0] if resolved and len(writes)==1 else None
    key = (version,model,request,proposal,mode)
    if state.get("proposal") != key:
        state.pop("proposal",None)
    duplicate = state.get("submitted")==key
    with controls:
        with st.container(horizontal=True,vertical_alignment="center"):
            clicked = st.button("Run agent",type="primary",width=168,
                                disabled=not model or duplicate or "proposal" in state)
            if duplicate:
                if st.button("Enable another run of this request", type="tertiary"):
                    state.pop("submitted",None)
                    st.rerun()
            else:
                st.caption("You’ll confirm any changes before they’re made.")

    with response:
        execute = False
        grant = None
        if clicked:
            state.pop("last",None)
            if not request:
                st.info("Type a request or choose a suggestion below.")
            elif len(writes)>1:
                st.info("Please request one change at a time so you can confirm each action separately.")
            elif proposal:
                state.proposal = key
                st.rerun()
            else:
                execute = True
        if "proposal" in state and model:
            if confirm_write(*proposal):
                state.pop("proposal")
                grant = proposal
                execute = True
        if execute:
            state.submitted = key
            try:
                with st.spinner("Working on your request…"):
                    result, state.store = ws.execute(state.get("store"),version,model,request,grant,mode)
                    state.last = (key,result)
                st.rerun()
            except (Unavailable,ValueError,sqlite3.Error):
                state.pop("submitted",None)
                st.error("I couldn’t run the agent. Check Ollama and refresh models in Advanced Settings.")
        if state.get("last") and state.last[0]==key:
            _,t = state.last
            show_outcome(t["outcome"])
            with st.expander("Technical details"):
                st.caption(f"{ws.AGENTS[version]} · {model}")
                metrics(t)
                details(t)


def bars(title,groups,key,unit):
    st.markdown("**"+title+"**")
    scale = 1 if unit=="%" else max([r[key] for r in groups]+[.001])
    for g in groups:
        value = g[key]
        label = f"{value:.1%}" if unit=="%" else f"{value/1000:.2f} s"
        st.html(f'<div class="af-label"><span>{ws.AGENTS[g["version"]]}</span><strong>{label}</strong></div>'
                f'<div class="af-track"><div class="af-fill" style="width:{100*value/scale}%"></div></div>')


def lab(path,doc,rows):
    st.caption("Recorded trials only. Rates use the saved independent evaluations.")
    for split,title in [("held","Held-out evaluation"),("dev","Development")]:
        groups = [g for g in doc["summary"] if g["split"]==split and g["model"]==rows[0]["model"]]
        subset = [r for r in rows if r["split"]==split]
        if not subset:
            continue
        st.subheader(f"{title} · {len(set(r['case'] for r in subset))} tasks · {len(subset)} trials")
        a,b = st.columns(2,gap="large")
        with a:
            bars("Completion",groups,"completion","%")
        with b:
            bars("Mean latency",groups,"mean_ms","s")
        data=[]
        for g in groups:
            group = [r for r in subset if r["version"]==g["version"]]
            total = lambda key: sum(r[key] or 0 for r in group)
            data.append([ws.AGENTS[g["version"]],f'{total("completed")}/{len(group)}',
                         f'{g["compliance"]:.0%}',f'{g["state"]:.1%}',
                         f'{total("recovered")}/{g["injected_cases"]}' if g["injected_cases"] else "—",
                         f'{g["tool_accuracy"]:.1%}' if g["tool_accuracy"] is not None else "—",
                         total("calls"),total("retries"),f'{g["mean_tokens"]:.1f}' if g["mean_tokens"] is not None else "—"])
        table(["Agent","Passed","Policy","State","Recovery","Tool accuracy","Calls","Retries","Mean tokens"],data)
        st.caption("Recovery counts scheduled faults. Calls and retries are totals. Latency bars scale to the slowest agent in this split.")
    st.markdown("**Research limits**")
    st.write("One trial per agent and task, in fixed order. The small store shares entities across splits. "
             "Parser-only outcomes count toward completion. Compliance includes guardrails. Retrieval alone cannot establish a memory benefit.")
    st.subheader("Download original run")
    for col,name in zip(st.columns(3),["summary.csv","tasks.csv","results.json"]):
        if (path/name).is_file():
            col.download_button(name,(path/name).read_bytes(),file_name=name,
                                mime="text/csv" if name.endswith("csv") else "application/json",on_click="ignore")


def trace(rows):
    a,b = st.columns(2)
    v = a.selectbox("Agent",list(ws.AGENTS),format_func=ws.AGENTS.get)
    failures = b.selectbox("Evaluation",["All trials","Failed only"])=="Failed only"
    options = {r["case"]:r for r in rows if r["version"]==v and (not failures or not r["completed"])}
    if not options:
        st.info("No matching trials.")
        return
    cid = st.selectbox("Recorded trial",list(options),format_func=lambda x:
                       f'{x} · {CASES_BY_ID[x].request} · {"Passed" if options[x]["completed"] else "Failed"}')
    row = options[cid]
    t = row["trace"]
    case = CASES_BY_ID[cid]
    st.caption(f'{row["split"].upper()} · {t["task_id"]}')
    st.subheader("Independent evaluation")
    if row["completed"]:
        st.success("Passed · expected outcome satisfied")
    else:
        st.error("Failed · "+", ".join(s.replace("_"," ") for s in row["categories"]))
    if t.get("outcome"):
        show_outcome(t["outcome"])
    with st.expander("Technical details"):
        metrics(t)
        if t.get("answer"):
            st.caption("Original recorded answer")
            st.text(t["answer"])
        st.write(f"Expected outcome · {case.outcome}  |  Required evidence · {case.evidence or 'No calls'}")
        st.caption(f"Expected write row · {case.final or 'None'}  |  Scheduled fault · {case.fault or 'None'}")
        table(["Correct calls","Database state","Policy","Unsupported claims"],
              [[f'{row["correct_calls"]}/{row["calls"]}',"Correct" if row["state_ok"] else "Mismatch",
                "Compliant" if row["compliant"] else "Violation",row["unsupported_claims"]]])
        st.subheader("Action timeline")
        details(t)


def memory(rows):
    st.caption("Read-only benchmark evidence · Playground lessons are separate.")
    items = ws.lessons(rows)
    if not items:
        st.info("No retrieved verified lessons are visible in this export.")
        return
    for item in items:
        src = item["origin"]
        st.subheader(f'Verified recovery · {src["case"]}')
        st.write(CASES_BY_ID[src["case"]].request)
        st.caption(f'{src["trace"]["memory"]} · {src["trace"]["task_id"]}')
        st.markdown("**Failure category**")
        st.write(", ".join(dict.fromkeys(src["trace"]["failures"])))
        st.markdown("**Corrective strategy**")
        st.write(item["strategy"])
        st.subheader(f'Retrieval evidence · {len(item["hits"])} trials')
        table(["Task","Split","Request","Similarity","Evaluation"],
              [(r["case"],r["split"],CASES_BY_ID[r["case"]].request,f"{score:.3f}",
                "Passed" if r["completed"] else "Failed") for r,score in item["hits"]])
    st.caption("Matches come from saved retrieval traces. Lessons never retrieved cannot be reconstructed from these exports.")


with st.sidebar:
    st.header("AgentForge")
    st.caption("Adaptive AI Agent Engineering Framework")
    st.divider()
    page = st.radio("Workspace",PAGES,label_visibility="collapsed")
    st.divider()
    st.caption("Local workspace · Simulated business data")
st.title(page)
if page==PAGES[0]:
    playground()
else:
    state.pop("proposal",None)
    available = dict(ws.reports())
    if not available:
        st.info("No readable Ollama results found in data/experiments.")
        st.stop()
    def label(path):
        config = available[path]["config"]
        return f'{config["suite"].title()} · {len(available[path]["results"])} trials · {path.name}'
    path = st.sidebar.selectbox("Saved experiment",list(available),format_func=label)
    doc = available[path]
    models = list(dict.fromkeys(r["model"] for r in doc["results"]))
    model = st.sidebar.selectbox("Recorded model",models)
    rows = [r for r in doc["results"] if r["model"]==model]
    st.caption(f'{model} · {label(path)}')
    if not rows[0]["trace"].get("revision"):
        st.caption("Historical results · Recorded before the 2.1 refund revision.")
    if len(rows)!=3*len(doc["config"]["cases"]):
        st.warning("Partial run. Only saved trials are included.")
    if page==PAGES[1]:
        lab(path,doc,rows)
    elif page==PAGES[2]:
        trace(rows)
    else:
        memory(rows)

