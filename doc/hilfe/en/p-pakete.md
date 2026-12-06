# Writing p packages (for the lead)

A p package is a small, clearly checkable task that a fresh `claude -p` worker does alongside the agents in windows. The lead plans it so that AMW can start it, check it and present it for approval without asking: with an acceptance command, narrow areas and the details of what to work with.

## You need
- A task that can be finished on its own – small, without visual design and without decisions a person has to see.
- A command that is red today and turns green once the task is done.
- The lead role (or the person): only whoever plans sets package details.

## Steps
1. **Pick candidates** Good fits: a bug with a clear test, a small extension in a few files, text or docs with a checkable result. Not a fit: anything needing the screen, a GPU, a lot of memory, visual design or open questions – that stays with an interactive agent.
2. **Write the acceptance command** A command AMW runs itself, e.g. `python -m unittest tests.test_calculator`. It must be red **before** the work – otherwise it checks nothing, and AMW does not start the package. A dedicated new test is usually the best acceptance command.
3. **Keep the areas narrow** Only the files or patterns the package may really change, e.g. `amw/calculator.py,tests/test_calculator.py`. Anything outside counts as a deviation after the run. Two packages with overlapping areas do not run at the same time.
4. **Create or switch the package** `amw aufgabe neu --titel … --paket p --pruefbefehl "python -m unittest tests.test_calculator" --dateien amw/calculator.py,tests/test_calculator.py --bogen <no>` – or switch an existing task with `amw aufgabe aendern <no> --paket p …`. If something is missing, AMW says so right away as “Achtung”.
5. **Check and release** `amw paket zeigen <no>` shows all details, defaults included. When everything is right, `amw paket zustand <no> startklar` releases the package for starting.

## Values to enter
| Field in AMW | Where it comes from |
|---|---|
| `--paket` | `p` for a `claude -p` worker; `agent` (default) for an existing agent in a window; `sitzung` for a new session |
| `--pruefbefehl` | the acceptance command – required for `p`, red before the work |
| `--dateien` | the areas – required for `p`, as narrow as possible |
| `--modell`, `--effort` | like `claude --model` / `--effort`; default claude-opus-5-5 and high, medium is often enough for simple packages |
| `--gewicht`, `--ressourcen` | leicht (light, default) / schwer (heavy); gpu, bildschirm (screen) – AMW does not start a p package that is heavy or needs resources |
| `--nach` | only after these tasks (as before) |
| `--nie-gleichzeitig` | never at the same time as these tasks, e.g. `A12,A13` |
| `--gleiche-ressource` | a name; packages with the same name run one after the other |
| `--pakettyp` | `normal` (default); `test-schreiben`: a test for a change (red against the old state); `test-ergaenzen`: only tests for existing code (green, test files only) |
| `--rang` | lower = earlier (as before) |

## Common problems
- **“Achtung: Art p ohne Abnahme-Befehl” / “ohne Bereiche”** – AMW does not start the package like this. Add `--pruefbefehl` or `--dateien`.
- **“Achtung: Art p mit Gewicht schwer oder Ressourcen”** – A p package only runs light and without GPU or screen. Either cut it smaller or give it to an interactive agent with `--paket agent`.
- **“… → … geht nicht” with `amw paket zustand`** – The change is not allowed; the message lists which states are possible from here.
- **“Paketfelder setzt der Lead”** – Another agent tried to set package details. The lead plans those.

## Next
- **Follow it in the Workbench:** Work › Packages shows every package with type, state, cost and – if it does not start – the reason in words (e.g. “Does not start: all headless agents in use”). For “waiting for lead/you” it says whose turn it is. On the PC you can move a package up or defer it, pause all new starts, watch a running worker with “Follow along” and end it with its sub-processes using “Emergency stop” – every intervention is in the planning log. Online and on the phone you only see the list; control happens on the PC. “What do the states mean?” below the list shows which state counts as done, running, waiting or blocked.
- AMW takes every p package through its states: draft → ready to start → running → handed in → in acceptance → ready to merge → merged → done. Alongside: blocked (question open), unclear (no final line), waiting for lead, aborted, deferred. In Planning and the overview a p package shows like any task as running, waiting, blocked or done.
- Tasks with `--paket agent` (the default) have none of these states – the task status applies to them as before.
- **Approve what is ready to merge:** Below the list, “Ready to merge” shows every fully checked package: which files it changes (`diff --stat`) and the changes themselves to expand. On the PC, “Approve all” approves them all at once; in the terminal use `amw paket freigeben --alle` (package reviewer, lead or you). AMW then fetches exactly each package's state as branch `paket-A<number>` into the project and records “Prüfung C (AMW) + approval” and the merge OK; delivery runs through the chain as always. Afterwards the package is “merged” and “done”, and its workspace is free again.
- **Bundle and deliver:** `amw paket buendeln --alle` (lead or you) puts the approved packages one after another on top of the current state – in a separate working folder, never in the live folder. AMW raises the version number (MINOR if a package brings something new, otherwise PATCH), writes the release notes from the packages' notes and runs the full test run through the run queue. If it is green, you get “Bündel X.Y.Z bereit” with the changed files, the release notes and the two commands to approve and deliver – only you or the lead approve the release. If a package does not fit on top of the others (conflict), it stays out and waits for you; packages that come “after” it stay out as well. What a project needs for this is in the project settings `version_datei`, `changelog_datei`, `gesamtlauf_befehl` and optionally `buendel_schritt` (follow-up step, e.g. building the web page). If a bundle's full test run stops before it ran, `amw paket buendeln --gesamtlauf buendel-X.Y.Z` starts it again for the same bundle. If a bundle is not delivered, its packages stay approved: the next `amw paket buendeln --alle` takes them along again without you approving them again. Without an agent: `amw paket ausliefern-buendel` – AMW takes all accepted packages, leaves one with a conflict out and splits a red bundle until the faulty package is known. It only delivers once you set `buendel_ausliefern = an`; until then it ends at “Bundle X.Y.Z ready”. The only agent woken is the one who built a package with a conflict or the faulty package – exactly them, with exactly this finding; a headless package goes to the package reviewer. With the same state the package stays out, with a new one it comes along again. With `buendel_ausliefern = an` a GREEN no longer wakes the agent: their package quietly waits for the bundle and they are free for the next one.

## Questions
### Is p the default?
Yes. Packages of size S – and M of type mechanical – that are not user interface work, need no locked area and neither the screen nor the graphics card run as p. The planner cuts them that way (with an acceptance command, narrow areas and, if needed, package type `test-schreiben`); it then takes model and effort from the project's recommendation. Such a package stays interactive only with a reason (look and feel, exploration, locked area, your eye) – the reason is in the task (“Interaktiv, Grund: …”). If it is missing, the yes to the plan reports “Achtung”, and `amw aufgabe neu` says “p possible – or a reason” for S or M-mechanical without `--paket`. If the planner proposes a p package with locked paths, the AMW switches it to interactive itself (“Interaktiv, Grund: gesperrter Bereich: …”) instead of rejecting the plan. How many packages really run as p is shown by `amw messung --p` (per day, with cost and waiting times p versus interactive) and Operations › “Share headless”; if the share of the last seven days is below 50 %, the lead gets one notice a day (only in projects with work places).

### What makes a good acceptance command?
One that checks exactly what the package should deliver, runs fast and is red today. A whole test run is too broad; a single new test or a small test class is ideal. If you put the test in place beforehand as `tests/abnahme_<topic>.py` (the worker may not change `tests/`), AMW renames it to `tests/test_abnahme_<topic>.py` when bundling – from then on it runs in every full test run.

### What does “≈ 1.20 $” in the cost column mean?
Not measured yet – that is what packages of the same size and kind with the same model usually cost so far (P50). Point at it or tap it to see the range up to almost always (P85) and the expected time. The range appears once five packages have been measured; `amw paket zeigen <no>` shows it too.

### When `--nach`, when `--nie-gleichzeitig`, when `--gleiche-ressource`?
`--nach`: the package needs the result of the other task. `--nie-gleichzeitig`: the two get in each other's way, in either order. `--gleiche-ressource`: many packages share something (e.g. the same test database) – they get the same name and run one after the other. While one of them is working, the other waits – also a package in an agent's window. The reason is in the watcher's log ("rule 16 … never at the same time as A12 …"). The detailed planner can set both fields itself.

### A package waits for me after the check – but it is fine. How does it get into the merge list?
Some packages always go to you or the lead after the check first, for example the package type “test-schreiben” or a hint about outside access that turns out to be harmless when you read it. AMW keeps the checked state. Once you have read it and it is fine: `amw paket annehmen <no> --grund "what you read"` (lead or you). The package then appears under “Ready to merge” and is approved and delivered like any other.

### A p package is stuck – how do I hand it to an agent in a window?
If it is “waiting for lead”, “blocked”, “unclear” or “aborted”: `amw aufgabe aendern <no> --paket agent --agent <id>`. From then on the normal task status applies again; the states up to then stay in the planning log.

### What does the package type “test-schreiben” do?
For packages that write a test for a change. Their acceptance command is naturally not red before the work; instead the new test must be red against the old state and green against the new one. If that holds and nothing is risky, AMW accepts the package itself; otherwise the lead reads it.

### And “test-ergaenzen”?
For packages that only write tests for existing, unchanged code. Such tests are honestly green against today's code – so AMW does not check “red against old” here, but: the package changes test files only, the tests run green, and at least one test really ran (skipped ones do not count). If that holds and nothing is risky, AMW accepts the package itself; otherwise the lead reads the tests and accepts it (`amw paket annehmen`).

### Claude Code updated itself – do workers keep starting?
Yes, after a short probe. With a new Claude Code version AMW first starts no worker (reason in the list: “new Claude Code version not yet checked”) and checks the version itself: a worker with the smallest model tries to reach outside its workspace, and every attempt must be denied. It costs a few cents and takes about a minute. If the version passes, AMW files the report as a document, tells the lead, and workers start as usual. If it fails or the result is unclear, AMW turns on maintenance mode and asks the lead and you, with the report. Approval is then manual only: `amw claude freigeben <version> --grund …` (lead or you, not from an agent session). `amw claude status` shows the state. A version change never counts as a failure.

### What is the engine of a p package?
What the worker runs with: `cli` is `claude -p` (default), `sdk` is the Claude Agent SDK. Everything else stays the same – slot, permissions, reporting, check C and the decisions. The SDK engine additionally blocks writes to control files per call, saves the transcript before every compaction and writes the context fill level to the log. Per package: `amw aufgabe aendern <nr> --motor sdk`; for all p packages without their own setting: `amw projekt einstellen p_motor=sdk`. For this AMW needs the Python of an SDK venv once: `amw projekt einstellen sdk_python=<path to python.exe> --von Entwickler` (only you). Without it an SDK package does not start – it is set aside, and the lead gets a message.

### A new SDK version is out – how do I switch?
Create a new venv next to the old one (`python -m venv …` and `pip install claude-agent-sdk==<version>`), then `amw sdk probe <path to python.exe of the new venv> --von Entwickler`. AMW runs the same probe as for a new Claude Code version, only through the SDK: every access outside must be refused (Haiku, a few cents, 1–3 minutes). If it passes, SDK packages run with the new venv from now on, the report is stored as a document. If not, the previous venv stays, and the lead and you get a question with the report. `amw sdk status` shows venv, version and probes.

### A worker dropped out – login expired, no network or limit reached. What now?
That is not the package's fault, so AMW leaves everything as it is: the package stays “running”, its workspace with the work so far stays taken, nothing is reset, and the run does not count as a failure. No new workers start (reason in the list: “a headless run dropped out”, rule 17), and you get a message with the reason. Fix the cause: for the login, start `claude` once on the PC and run `/login`; for the network, check the connection; for the limit, wait until it resets. Then allow starts again: `amw waechter weiter` (you or the lead). The waiting package then starts again in its workspace, with what is already there.

### A worker hangs, a start fails or the disk is full – do I have to step in?
Usually not. If a worker goes silent, AMW reports it after the silence limit (default 20 min) and ends the run after twice that time; this does not count as a failure, and the package's reviewer is told. If a start fails three times, AMW sets the package back and tells whoever cut it. After two failures in a row it pauses for an hour and then starts again by itself. If the drive is almost full (red), no new package starts until there is space again. After the weekly reset, an old measurement of the weekly limit no longer counts – workers start again, even before a new measurement. If a package is to run with a provider you have not approved yet, AMW asks you and starts nothing until then.

### Why do I have to look at some packages before I approve them?
If a package changes code that runs online on the server (`web/*.php`), it shows “review first” in the list. “Approve all” skips it; you approve it on its own with “Reviewed – approve” (in the terminal `amw paket freigeben <number> --blick`). Check: new endpoints and their sign-in, outbound calls, shell calls, file and database access, and which data is output. Under Settings › Project only you decide whether a review is needed for server code only, for every package or never, and whether outbound calls stop a package or only show as a note. If a delivery changes server code, the release notes say “Server-Code geändert” (server code changed).

### Which packages does the lead still read?
Only risky ones. If check C is green, AMW accepts a package itself – a p package as well as one from an agent's window. The lead reads it if at least one applies: calls to the outside, server code (`web/*.php`), protected files, rights or security, a suspected secret, schema or database, deleting, costs or outside effect (this also goes to you), a change to the check itself, a module that starts `claude -p`, weakened tests, a visible change, an earlier anomaly – or the package is marked “Lead liest” (lead reads, `amw paket lead-liest <nr>`). AMW's green is recorded with reviewer “AMW” and the evidence the lead can re-check. The lead still gives the merge OK via the “ready to merge” list. Once a week the lead gets how many packages AMW accepted itself and how many were taken back afterwards.
