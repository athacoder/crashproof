# Crashproof

An AI agent books, pays and emails. Its process dies halfway and starts again. What did it do twice, and what not at all?

Crashproof kills an agent at every point that matters, restarts it the way its framework's documentation says, and compares the job with a ledger kept by the outside world. It comes with a guard that makes tools safe to repeat.

## Results

The job: book a flight and a hotel at once, pay two equal instalments, send one email. "Worst" is how many of the 5 actions a single crash repeated.

| Agent | Worst | Bad crashes, service offers nothing | Bad crashes, service accepts a key |
|---|---|---|---|
| LangGraph, sync | 2 of 5 | 30 of 78 | 0 of 78 |
| LangGraph, async | 3 of 5 | 47 of 78 | 16 of 78 |
| LangGraph, exit | 5 of 5 | 28 of 36 | 28 of 36 |
| LangGraph, trusting next | 2 of 5 | 48 of 78 | not run |
| Pydantic AI on DBOS | 2 of 5 | 16 of 31 | 0 of 31 |
| Pydantic AI on DBOS, tools unmarked | 5 of 5 | 19 of 26 | 0 of 26 |
| OpenAI Agents SDK on DBOS | 2 of 5 | 16 of 31 | 0 of 31 |
| OpenAI Agents SDK, session only | 2 of 5 | 15 of 24 | 15 of 24 |
| DBOS, loop by hand | 1 of 5 | 15 of 31 | 0 of 31 |
| Burr | 1 of 5 | 15 of 28 | 0 of 28 |
| LlamaIndex Workflows | 5 of 5 | 21 of 33 | 13 of 33 |

- **Every framework repeats the action that was under way.** Most of their documentation says so. No framework can fix it alone.
- **A key only helps if it stays the same.** The tool call id looks like a good one. If the framework lost the model's last answer, the model is asked again and the id is new, so the service sees a new payment.
- **LangGraph's `next` can be empty before the work is done.** Its documentation says empty means complete. After a crash between saving a result and saving the checkpoint it is empty with work left. `invoke(None)` handles this correctly.
- **LlamaIndex's first checkpoint loop also saves the finished state.** A crash right after that restarts the whole job. The second loop on the same page avoids it.
- **The OpenAI Agents SDK turns a tool's exception into a message for the model** unless told not to. "I do not know if this was paid" then gets lost. Set `failure_error_function=None`.

With the guard: 0 wrong in 1,713 crashes over all these frameworks, and 0 wrong in 383 runs, in five setups, that were killed again while recovering. When the service offers no help, it stopped to ask in 291 of 571 crashes. Looking something up only once, which seems enough, still repeated an action in 5 of 39.

## The guard

```python
from crashproof.guard import Guard, Service

guard = Guard("effects.db", run_id, Service(takes_key=True))
guard.once(call_id, "pay", args, do=lambda key: bank.pay(**args, idempotency_key=key),
           remembered=call_ids_in_history)
```

It writes the intention down before acting, and the result after. A restart that finds an intention without a result has three choices:

| The service | What the guard does |
|---|---|
| accepts a key | sends it again with the first key |
| can be asked | looks, waits as long as a request can be late, looks again |
| neither | raises `Unsure`; a person looks and calls `settle` |

`remembered` tells it whether an equal call is a lost one or a new one. Without that, the second instalment would be dropped as a copy of the first. This happened twice while building it, and the tester found it both times, so an incomplete list is now an error.

## Try it

```
pip install -e ".[frameworks,dev]"
crashproof test langgraph.async          # nothing from the service
crashproof test langgraph.async-guard --service key
crashproof test path/to/your_agent.py    # needs main(run, folder, setting); use crashproof.task for model and tools
crashproof measure && crashproof study   # everything, about an hour
cd web && npm install && npm run build && cd .. && crashproof serve
```

## How it works

After a crash only two things are left: what was committed to disk, and what the outside world received. Every crash between two such events leaves the same state. So the process is ended just before each one, with no cleanup. SQLite commits are seen by a trace on every connection, whichever library opened it. The outside world runs in its own process and can deliver a request after its sender has died.

`src/crashproof/kill.py` ends the process, `world.py` is the service, `sweep.py` runs and grades, `apps/` has one agent per framework, `guard.py` and `runtime.py` are the fix.

## Limits

- The model is a script that makes no mistakes, so that failures belong to the framework. A real model may phrase a lost call differently, and the guard then does not recognise it. Save each answer before acting on it, as `runtime.py` does.
- LangGraph works on several threads, so events come in varying order. It ran twice per point, which does not cover every order.
- Ending a process is not a power cut. One computer, SQLite, no Temporal or Restate, which need a server.
- One job. Do not compare the share of bad crashes between frameworks: they save at different times. Compare which actions repeat.

## Earlier work

[Where does exactly-once live?](https://arxiv.org/abs/2609.29095) puts the faults in the service and compares models. [Idempotency is not recovery](https://arxiv.org/abs/2611.23353) tests one runtime of its own. [Agent recovery gone wrong](https://arxiv.org/abs/2611.31554) reads recorded runs. This one compares released frameworks at every crash point.

Versions: burr 0.42.0, dbos 3.9.0, langgraph 1.3.6, llama-index-workflows 2.26.1, openai-agents 0.30.0, pydantic-ai-slim 2.84.0.
