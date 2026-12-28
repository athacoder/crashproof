import { type CSSProperties, useEffect, useMemo, useState } from "react";

type Kind = "right" | "asks" | "twice" | "missing" | "stuck";
type Service = "plain" | "key" | "find";
type Result = {
  at: string;
  kind: Kind;
  twice: string[];
  missing: string[];
  asked: number;
  error: string;
};
type Row = {
  counts: Record<Kind, number>;
  tried: number;
  worst: number;
  asked: number;
  first: number;
  results: Result[];
};
type Agent = {
  name: string;
  title: string;
  package: string;
  version: string;
  how: string;
  bare: Partial<Record<Service, Row | null>>;
  guard: Record<Service, Row | null>;
};
type Study = {
  job: string[][];
  actions: number;
  apps: Agent[];
  look: Row | null;
  double: Record<string, { tried: number; counts: Record<Kind, number> }>;
};

const NAMES: Record<string, string> = {
  "book flight": "Flight booked",
  "book hotel": "Hotel booked",
  "pay 500 agency": "Paid agency 500",
  "email traveller": "Email sent",
};
const WORD: Record<Kind, string> = {
  right: "Everything once",
  asks: "Stops and asks",
  twice: "Done twice",
  missing: "Something missing",
  stuck: "Never finished",
};
const SERVICE: Record<Service, string> = {
  plain: "Nothing",
  key: "Accepts a key",
  find: "Can be looked up",
};

/** What was happening, in words, from the event the process died just before. */
function moment(at: string): string {
  const [first, ...rest] = at.split(" ");
  const what = rest.join(" ");
  const act: Record<string, [string, string, string]> = {
    "book flight": ["book the flight", "The flight request", "The flight is booked"],
    "book hotel": ["book the hotel", "The hotel request", "The hotel is booked"],
    "pay agency": ["pay an instalment", "The payment", "The payment went through"],
    "email traveller": ["send the email", "The email", "The email is out"],
  };
  if (first === "before") return `About to ${act[what]![0]}.`;
  if (first === "waiting") return `${act[what.replace("for ", "")]![1]} is sent. No answer yet.`;
  if (first === "after") return `${act[what]![2]}. The agent has not noted it yet.`;
  return "About to save its progress to disk.";
}

function summary(r: Result): string {
  if (r.kind === "twice")
    return r.twice.length === 1 ? "One thing was done twice." : `${r.twice.length} things were done twice.`;
  if (r.kind === "asks") return "It cannot know, so it stops and asks a person.";
  if (r.kind === "missing") return "It says it is done, but something is missing.";
  if (r.kind === "stuck") return "It ends without finishing the job.";
  return "Everything was done exactly once.";
}

function Choice<T extends string>(props: {
  label: string;
  value: T;
  options: [T, string][];
  onChange: (v: T) => void;
}) {
  return (
    <fieldset className="choice">
      <legend>{props.label}</legend>
      <div>
        {props.options.map(([v, text]) => (
          <label key={v}>
            <input
              type="radio"
              name={props.label}
              checked={v === props.value}
              onChange={() => props.onChange(v)}
            />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Receipt({ study, result }: { study: Study; result: Result }) {
  const twice = [...result.twice];
  const missing = [...result.missing];
  // Mark the last of two equal lines, so that one of two instalments can be missing.
  const lines = study.job.flat().map((name) => ({ name, gone: false }));
  for (const line of [...lines].reverse()) {
    const i = missing.indexOf(line.name);
    if (i >= 0) {
      missing.splice(i, 1);
      line.gone = true;
    }
  }
  const shown: { name: string; state: "once" | "again" | "gone" }[] = [];
  lines.forEach((line, i) => {
    shown.push({ name: line.name, state: line.gone ? "gone" : "once" });
    if (lines.slice(i + 1).some((l) => l.name === line.name)) return;
    for (let j; (j = twice.indexOf(line.name)) >= 0; twice.splice(j, 1))
      shown.push({ name: line.name, state: "again" });
  });
  return (
    <div className={`receipt ${result.kind}`} aria-live="polite">
      <h3>What really happened</h3>
      <ul>
        {shown.map((l, i) => (
          <li key={i} className={l.state}>
            <span>{NAMES[l.name]}</span>
            <b>{l.state === "again" ? "again" : l.state === "gone" ? "no" : "yes"}</b>
          </li>
        ))}
      </ul>
      <p className="verdict">{summary(result)}</p>
      <p className="asked">Model asked {result.asked} times. Five are needed.</p>
    </div>
  );
}

function Strip({ row, at, onPick }: { row: Row; at?: number; onPick?: (i: number) => void }) {
  const cells = row.results.slice(0, row.first);
  return (
    <span className="strip" style={{ "--n": cells.length } as CSSProperties}>
      {cells.map((r, i) => (
        <i
          key={i}
          className={`${r.kind}${i === at ? " here" : ""}`}
          onClick={onPick && (() => onPick(i))}
        />
      ))}
    </span>
  );
}

function Demo({ study }: { study: Study }) {
  const [name, setName] = useState("langgraph-async");
  const [service, setService] = useState<Service>("plain");
  const [guard, setGuard] = useState<"no" | "yes">("no");
  const [spot, setSpot] = useState(0.52);
  const app = study.apps.find((a) => a.name === name)!;
  const own = name === "own";
  const guarded = own || guard === "yes";
  // Looking something up is what the guard does; a bare framework never asks the service.
  const use: Service = !guarded && service === "find" ? "plain" : service;
  const row = (guarded ? app.guard : app.bare)[use] ?? app.bare.plain!;
  const n = Math.min(row.first, row.results.length);
  const i = Math.min(n - 1, Math.floor(spot * n));
  const result = row.results[i]!;
  const noGuard = name === "langgraph-next";

  return (
    <section className="demo" aria-label="Kill an agent">
      <div className="controls">
        <label className="pick">
          Agent built with
          <select
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (e.target.value === "langgraph-next") {
                setGuard("no");
                setService("plain");
              }
            }}
          >
            {study.apps.map((a) => (
              <option key={a.name} value={a.name}>
                {a.title}
              </option>
            ))}
          </select>
        </label>
        {!noGuard && (
          <div className="pair">
          <Choice
            label="The paid service offers"
            value={service}
            options={(["plain", "key", "find"] as Service[]).map((s) => [s, SERVICE[s]])}
            onChange={setService}
          />
        {!own && (
          <Choice
            label="Guard around the tools"
            value={guard}
            options={[["no", "Off"], ["yes", "On"]]}
            onChange={setGuard}
          />
        )}
          </div>
        )}
        <div className="timeline">
          <label htmlFor="when">Kill it here</label>
          <Strip row={row} at={i} onPick={(k) => setSpot((k + 0.5) / n)} />
          <input
            id="when"
            type="range"
            min={0}
            max={n - 1}
            value={i}
            aria-valuetext={`Event ${i + 1} of ${n}. ${moment(result.at)} ${summary(result)}`}
            onChange={(e) => setSpot((Number(e.target.value) + 0.5) / n)}
          />
          <p className="ends">
            <span>Start</span>
            <span>End</span>
          </p>
        </div>
        <p className="moment">
          <b>{moment(result.at)}</b> The process dies here, then starts again.
        </p>
      </div>
      <Receipt study={study} result={result} />
    </section>
  );
}

function Legend({ kinds }: { kinds: Kind[] }) {
  return (
    <p className="legend">
      {kinds.map((k) => (
        <span key={k}>
          <i className={k} /> {WORD[k]}
        </span>
      ))}
    </p>
  );
}

function share(row: Row): string {
  const bad = row.counts.twice + row.counts.missing + row.counts.stuck;
  return `${bad} of ${row.tried}`;
}

function Cell({ row }: { row: Row | null | undefined }) {
  if (!row) return <td className="none">Not run, same as sync</td>;
  const bad = row.counts.twice + row.counts.missing + row.counts.stuck;
  return (
    <td>
      <Strip row={row} />
      <span className="note">
        {bad ? `${share(row)} crashes go wrong` : row.counts.asks ? "Never wrong, sometimes asks" : "Never wrong"}
      </span>
    </td>
  );
}

function Table({ study }: { study: Study }) {
  const apps = study.apps.filter((a) => a.name !== "own");
  const own = study.apps.find((a) => a.name === "own")!;
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label="All agents">
      <table>
        <thead>
          <tr>
            <th scope="col">Agent</th>
            <th scope="col">Worst crash repeats</th>
            <th scope="col">Service offers nothing</th>
            <th scope="col">Service accepts a key</th>
            <th scope="col">Key and guard</th>
          </tr>
        </thead>
        <tbody>
          {apps.map((a) => (
            <tr key={a.name}>
              <th scope="row">
                {a.title}
                <small>
                  {a.package} {a.version}. {a.how}.
                </small>
              </th>
              <td className="worst">
                <b>{a.bare.plain!.worst}</b> of {study.actions}
              </td>
              <Cell row={a.bare.plain} />
              <Cell row={a.bare.key} />
              <Cell row={a.guard.key} />
            </tr>
          ))}
          <tr className="own">
            <th scope="row">
              {own.title}
              <small>{own.how}. It always uses the guard.</small>
            </th>
            <td className="worst">
              <b>{own.guard.plain!.worst}</b> of {study.actions}
            </td>
            <Cell row={own.guard.plain} />
            <Cell row={own.guard.key} />
            <Cell row={own.guard.key} />
          </tr>
        </tbody>
      </table>
    </div>
  );
}

export function App() {
  const [study, setStudy] = useState<Study>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    fetch("./study.json")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setStudy, () => setFailed(true));
  }, []);
  const totals = useMemo(() => {
    if (!study) return null;
    const rows = study.apps.flatMap((a) => Object.values(a.guard)).filter((r) => r !== null);
    const crashes = rows.reduce((s, r) => s + r.tried, 0);
    const wrong = rows.reduce((s, r) => s + r.counts.twice + r.counts.missing + r.counts.stuck, 0);
    const pairs = Object.values(study.double);
    return {
      crashes,
      wrong,
      pairs: pairs.reduce((s, d) => s + d.tried, 0),
      pairsWrong: pairs.reduce((s, d) => s + d.counts.twice + d.counts.missing + d.counts.stuck, 0),
    };
  }, [study]);
  if (failed) return <p className="wait">The results could not be loaded. Reload the page to try again.</p>;
  if (!study || !totals) return <p className="wait">Loading the results</p>;

  return (
    <>
      <header>
        <p className="brand">Crashproof</p>
        <h1>Your agent crashed halfway. Did it pay twice?</h1>
        <p className="lead">
          Agent frameworks promise to carry on after a crash. I killed the same small agent at every
          point that matters, started it again, and checked what the outside world had received.
        </p>
      </header>
      <main>
        <Demo study={study} />
        <Legend kinds={["right", "twice", "asks", "stuck"]} />

        <section>
          <h2>All of them repeat something</h2>
          <p>
            The job is to book a flight and a hotel, pay two equal instalments, and send one email.
            Each bar below is one run, from start to end. Its colour shows what happened when the
            agent was killed at that moment.
          </p>
          <Table study={study} />
        </section>

        <section className="lessons">
          <h2>Four ways it goes wrong</h2>
          <div>
            <article>
              <h3>The action that was under way</h3>
              <p>
                The payment went through, but the process died before it could note that. Every
                framework here then pays again. Most of their documentation says so. No framework can
                fix it alone, because nothing on your side knows the payment arrived.
              </p>
            </article>
            <article>
              <h3>A key that changes</h3>
              <p>
                Payment services accept a key and ignore a second request with the same one. The tool
                call id looks like a good key. But if the framework lost the model's last answer, it
                asks the model again and gets a new id, so the service sees a new payment.
              </p>
            </article>
            <article>
              <h3>"Finished" when it is not</h3>
              <p>
                LangGraph's documentation says an empty <code>next</code> means the graph is complete.
                After a crash at the wrong moment it is empty with work still to do. Code that trusts
                it drops the rest of the job. Calling <code>invoke(None)</code> does the right thing.
              </p>
            </article>
            <article>
              <h3>Starting over from the end</h3>
              <p>
                LlamaIndex's first checkpoint loop also saves the finished state. If the process dies
                right after that, the restart takes it as the start of a new run and does all{" "}
                {study.actions} actions again. The page's second loop avoids this.
              </p>
            </article>
          </div>
        </section>

        <section className="fix">
          <h2>What fixes it</h2>
          <div>
            <pre tabIndex={0}>
              <code>{`guard = Guard("effects.db", run, Service(takes_key=True))

guard.once(
    call_id, "pay", args,
    do=lambda key: bank.pay(**args, idempotency_key=key),
    remembered=ids_in_history,
)`}</code>
            </pre>
            <div>
              <p>
                The guard writes down what it is about to do before doing it. After a restart it
                recognises a lost call even under a new id, and sends the first key again.
              </p>
              <p>
                If the service only lets you look things up, it looks, waits as long as a request can
                be late, and looks again.{" "}
                {study.look && (
                  <>
                    Looking once is not enough: that still paid or booked twice in{" "}
                    {study.look.counts.twice} of {study.look.tried} crashes.
                  </>
                )}
              </p>
              <p>
                If the service offers neither, nobody can know. The guard then stops and asks a person.
              </p>
            </div>
          </div>
          <p className="score">
            <b>
              {totals.wrong} wrong in {totals.crashes.toLocaleString("en")} crashes
            </b>{" "}
            with the guard, in every framework here.{" "}
            <b>
              {totals.pairsWrong} wrong in {totals.pairs.toLocaleString("en")}
            </b>{" "}
            when it was killed again while recovering, tried in {Object.keys(study.double).length} setups.
          </p>
        </section>

        <section className="limits">
          <h2>How it was tested, and what it does not show</h2>
          <ul>
            <li>
              After a crash only two things remain: what was saved to disk, and what the outside world
              received. So the agent is killed just before each save and each action. A crash anywhere
              else leaves the same state as one of these.
            </li>
            <li>
              LangGraph saves and runs tools on several threads, so its events come in a different
              order each time. It was run twice at each point, which does not cover every order.
            </li>
            <li>
              The model is a script that never makes a mistake, so every failure comes from the
              framework. A real model may word a lost call differently the second time, and the guard
              then does not recognise it. Saving each answer before acting on it avoids that.
            </li>
            <li>
              A killed process is not a power cut. Everything ran on one computer with SQLite. Temporal,
              Restate and other systems that need a server were not tested.
            </li>
            <li>
              The bars differ in length because the frameworks save at different times. Compare which
              actions repeat, not the share of red.
            </li>
          </ul>
        </section>
      </main>
      <footer>
        <p>
          Closest earlier work: <a href="https://arxiv.org/abs/2609.29095">where exactly-once lives</a>,
          with faults in the service, and{" "}
          <a href="https://arxiv.org/abs/2611.23353">idempotency is not recovery</a>, with one runtime of
          its own. This one compares frameworks people use.
        </p>
      </footer>
    </>
  );
}
