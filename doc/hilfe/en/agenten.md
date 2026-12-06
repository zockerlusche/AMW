# Agents: set up the folder, rename, start

An agent works in a folder on this PC. So that the AMW can notify it, monitor it and show its usage, the AMW sets up this folder once.

## You need
- The folder the agent works in (usually the project folder).
- The command line on the PC (`amw …`).

## Steps
1. **Set up the folder** Run `amw einrichten agenten-ordner <folder> --projekt <project>`. The AMW adds its entries to the Claude Code settings in this folder and backs up the file first. After that, the agent's “State and usage” appears.
2. **Check the profile** Settings › Agents shows folder, model, effort, permissions and first prompt. Change them there or with `amw agent profil <name> --ordner … --modell …`.
3. **Start** In the control room click the agent › “Start / resume” and confirm. The AMW opens it in a new terminal tab: first it resumes the agent's last session; if that no longer exists, a new one begins with the start instruction. If the last session ran in a different folder, a new one begins right away – otherwise the agent would load that folder's notes. If the agent has not registered with the AMW after 3 minutes, you and the lead get a message.

## Values to enter
| Field in the AMW | Where from |
|---|---|
| Working folder | the project folder the agent works in |
| First prompt | first sentence of a new session, e.g. “Read your messages and work through them.” |

## Common problems
- **“No data yet” under State and usage** – The folder is not set up yet (step 1), or the session was started before the setup. Restart it once.
- **“Not connected”** – The session is running but does not know its name. In the agent's window run `amw anmelden --von <name>`.
- **“… is logged in to another session”** – A second Claude window uses the name of an agent that is already running in another window. The AMW does not accept commands under that name from there. Only if this really is the right agent: `amw anmelden --von <name> --ersetzen`.
- **The folder already belongs to another project** – A folder belongs to exactly one project. Use a separate folder for a second project.
- **“nicht gestartet: im Ordner … fehlt der AMW-Hook”** – The folder is not set up. A session there would never register with the AMW: no notifications, shown as “ended”. Run step 1 once, then start. If it says “zeigt nicht auf den AMW-Ordner”, the folder is set up for another copy of the AMW: first `amw einrichten agenten-ordner <folder> --entfernen`, then step 1.
- **“… gestartet, meldet sich nicht an”** – The AMW started the agent, but its session did not register. Look at the window: did the start fail, or does it show “AMW-Hook-Fehler”? Hook errors are also included in the message.
- **“Ordner … gibt es nicht” when starting** – The working folder in the profile is missing (moved or renamed). Enter the right folder under Settings › Agents.
- **“nicht gestartet: … wäre ein Zwilling” / “fremder Live-Ordner”** – The folder registers every session as a different agent or for a different project (entry in `.claude/settings.local.json`), or an agent of another project is working there right now. The AMW then does not start, so that two sessions never run under one name. Enter a folder of its own or stop the other agent first.

## Next
- Rename: `amw agent umbenennen <old> <new>`. The old name stays valid as a second name, so older messages and commands keep working.
- `amw einrichten agenten-ordner <folder> --entfernen` removes what the AMW added to the folder.

## Questions
### Does the AMW suggest a start by itself?
Yes. If an agent is not running although it would be due – a “new session” package is due for it, it crashed and still has work, or it has work and no session –, “For you” shows “Start <agent>?” with the reason. On the PC you start it with “Start” (with a confirmation; all checks above apply) or decline with “Not now” – then the AMW does not ask again for that agent for 12 hours. Nothing starts without your confirmation, and on the phone you only see the suggestion. Agents you switched off and chat agents are never suggested. Tasks that are parked or waiting for something do not count as work, nor do p packages – unless one is waiting for an agent in the terminal (in draft they are not released yet, otherwise the AMW runs them itself).

### Who may start an agent?
Only you: in the Workbench on the PC (with a confirmation) or in your own terminal with `amw agent starten <agent> --von Entwickler`. An agent – the lead included – cannot start an agent, not through the file exchange or MCP either, and the online page and the phone have no such button. Only exception: if you switched on “restart after a crash” in the profile, the AMW restarts a crashed agent by itself.

### Why can't I rename in the Workbench?
The name is used in start scripts and running sessions on this PC. The command line changes everything in one place without a running session losing its name.

### How do I pause everything at once – say for two hours?
`amw pause an --bis 2h --grund …` (or `--bis 14:30`): all agents get a halt and finish their step, no new headless packages and no new runs start; what is already running finishes. `amw pause zeige` shows per agent “wird pausiert” (pausing), “beendet Schritt” (finishing step), “läuft zu Ende” (finishing: their run or headless package is still running) or “pausiert” (paused). At the end AMW lifts the pause itself and everyone continues; earlier with `amw pause aus`. On the page: “Pause everything” at the top of Planning (reason, end optional), “Paused · resume” lifts it. You take out a single agent in the agent window under “Assignment” – the page first shows what happens to their packages – and release them there again.

### How do I start an agent by hand – for example after restarting the PC?
⋯ on the agent › “Start command …” (or Settings › Agents › “Start command to copy”). It lists folder, extra folders, model, effort, permissions and the last session, followed by two ready lines: “Resume” (last session) and “Start fresh” – for PowerShell or the command prompt. “Copy”, paste into a terminal, Enter. This is exactly how AMW starts the agent itself.

### How much does an agent use per task?
Click the agent › Overview › “Usage per task”: the median of the last ten finished tasks, the model and effort that are set, the task in progress so far and the amount for each task. A task's window shows its value under “Usage”; on the command line see `amw aufgabe zeige <nr>` and `amw agent profil <name>`. It counts the dollar equivalent Claude Code reports per session – also on a subscription, where nothing is paid extra. Per task it is approximated: what was used between start and finish counts towards the task the agent started last – a task that is waiting at that moment comes second. The task's window also shows the times: active and waiting – before the start, while building by reason (review, run, you …) and after hand-in until delivery. Runs outside a session (e.g. `claude -p`) are added by the agent with `amw kosten erfassen --aufgabe <nr> --json <file>`; what is not measured is listed under “Not measured”. All tasks at once: `amw messung`; this week against the week before: `amw messung --vergleich`. One gap is listed for every task: what the lead does for it (reviewing, planning) is not counted – so “with gaps” only counts tasks where something else is missing too. The numbers help when setting model and effort in the profile; they apply from the next start.

### What do the agents spend their money on?
Operations › “Where the money goes” (on the PC) or `amw verbrauch pareto --tage 7`: each cost increase of a session belongs to the wake-ups in the same period – such as “Run is due”, review request, answer, order –; without a wake-up it counts as own work. The most expensive comes first, with share, number of wake-ups and cost per wake-up. “Avoidable” means the agent did not have to do anything for it. This shows which wake-ups are most worth switching off.

### Which model and effort does AMW recommend?
When creating a task, the lead gives it a size and a type: `amw aufgabe neu … --groesse S|M|L|XL --art text|mechanisch|fehlersuche|oberflaeche|sicherheit|konzept` (later with `amw aufgabe aendern <nr>`). From that AMW suggests model and effort – using a table per project (Settings › Project › “Recommended model · effort”). The starting values are an assumption; next to the suggestion on the task you see what finished tasks of the same type and size actually used and how often their review was red. Use that to adjust the table. The agent shows the recommendation from its recent tasks; “Apply to profile” sets it. AMW changes nothing by itself and restarts no one: the profile applies from the next start.

### How do I have all agents save and quit at once – for example before an update?
In the Workbench on the PC: Control room › Controls › Sessions › “Save & quit all”. In your own terminal: `amw agent alle-beenden --von Entwickler` (with `--alle-projekte` for all projects on this PC). Each agent finishes its step and signs off; after 5 minutes at the latest AMW ends the session. `amw agent ende-stand` shows how far it is: per agent “saving”, “signed off” or “quit”.

### How does leadership pass to another agent?
With `amw agent lead <new lead> --co <previous lead> --grund …` – you (in your own terminal or in the Workbench on the PC, never from an agent session) or the previous lead may do this, also through the file exchange. The AMW switches in one step: there are never two leads and never none. From then on, wake-ups, questions to the lead, review requests, planning and idle wake-ups go to the new lead; all three get an info. With `--co` the previous lead becomes co-developer: they record your words and decisions, file documents and ask you directly, but do not plan, review or give a merge OK. They steer like you: move runs up (across projects too), order, assignment, packages, halt and taking agents out – no deleting, no starting agents, no releasing their own topics and no settings only you set. Their file exchange keeps running under their name. In the Workbench they show as “Co-developer” (the ID in small print after it); commands and the file exchange keep using the ID. With `--zustaendig` and `--nicht` you can set right away what the new lead is responsible for and what they do not touch. If the new lead already leads, `amw agent lead <lead> --co <agent> --grund …` only sets the co-developer.

### How do I remove an agent – and bring it back?
In the Workbench on the PC (Settings › Agents) or in your own terminal: `amw agent entfernen <agent> --von Entwickler`. The agent is switched off and hidden from all lists; its history stays readable. If a session is running, it is saved and ended first. You bring it back with `amw agent wiederaufnehmen <agent> --von Entwickler`; it then stays switched off until you start it. Only you may remove an agent. The lead may also bring one back if you told them to: they record your words and pass them with `--wort W<nr>` (at most 24 hours old, as for the profile); you then get an info. In the same way they may hand over leadership on your word: `amw agent lead <new lead> --co <agent> --grund … --wort W<nr>`. A removed agent never leads the project and cannot become co-developer. The AMW removes the lead only after they have handed over leadership (`amw agent lead <new lead> --grund …`).

### May the lead change an agent's profile while I am away from the PC?
Yes, if you told them to: the lead records your words and changes the profile with `amw agent profil <agent> --ordner … --wort W<nr>` – also through the file exchange. The words must be from this project and at most 24 hours old. It only covers profile fields such as folder, extra folders, model and effort; the role and the lead's own permissions or remote control are changed only by the developer at the PC. Every change appears in the history as old → new, and you get an info about it.

### What are work places?
For agents that work without a window of their own (`claude -p`), AMW keeps work places: per place its own clone of the project (nothing is shared with your project folder) and next to it its own data folder with its own database, settings and port. Whatever runs there never reaches the real database. Only you decide where the places are and how many there are: `amw projekt einstellen platz_wurzel=<folder> --von Entwickler` and `amw projekt einstellen plaetze=2 --von Entwickler`. The folder must not be inside the project folder, not on the system drive (usually C:) and not the same as another project's – every project has its own. For large repositories with Git LFS: `amw projekt einstellen platz_lfs=teilen --von Entwickler` – large files then arrive in the place only as small pointers (when cloning and for every new package); if a worker needs one, `git lfs pull --include <path>` fetches it from your project, which is only read. Default `aus`: as before. Without this setting (default 0 places) nothing changes. `amw platz liste` shows them, `amw platz vorbereiten 1` brings place 1 to the state of main, `amw platz zuruecksetzen 1` cleans it again – also after an abort. Nothing is deleted: leftovers (unsaved changes as a patch, commits, foreign files, the data folder) move to the folder `_archiv` next to the places; once the package is finished, `amw platz aufraeumen` moves them to `_loeschen`. Only you empty that folder – `amw platz liste` shows how much is in it.

### How does AMW check the work of an agent at a work place?
It does not trust the agent's report but runs the acceptance itself – in the place, with its data and port, with a time limit; if a test hangs, AMW ends it together with everything it started. Before building, the acceptance must be red, otherwise it checks nothing. Afterwards AMW checks that only the planned areas changed and no locked path: delivery, rights, hooks, `.claude/`, `CLAUDE.md`, acceptance and test scripts, test configuration – test files only for the package type “test-schreiben”, and then the new test must be red against the old state. Without work places set up, none of this happens.

### Who may give the merge OK?
The lead and you – and the reviewer who set the latest check of a task to green: `amw freigabe merge A12`. This way an agent who only reviews can approve without full lead rights. An exception from the full test run is still recorded only by the lead and you.

### Why does a command from my development folder refuse the database?
The database belongs to the AMW service. If a command runs with code from another folder (development or check folder) and reaches this database through the settings, it may only read – not change it and not lift it to a new schema. Work there with your own file: `AMW_DB=<own file>`. Run commands for real work from the AMW folder.

### When does AMW start a package at a work place – and when not?
Before every start it asks the guard. It does not start when the acceptance command or the areas are missing (rule 1), the areas overlap with a running package (2), the package needs the graphics card, the screen or a lot of computing power (3), all places are taken (4), the areas contain locked paths (5), the acceptance is already green before building (6), maintenance mode is on (7), the account's weekly limit has reached the limit from “Stop at weekly limit” (8, default 95 %), two runs in a row ended unclear or aborted (9 – pause), no places are set up (10) or a run dropped out on login, network or limit (17 – the package waits, see p packages). Each reason is logged with its number: `amw waechter protokoll`. A delivery of AMW switches on maintenance mode and waits until running packages end. The lead or you lift maintenance mode and pause (also after a dropout): `amw waechter weiter`.

### How is a worker at a work place sealed off – and how do I stop it?
A headless worker (`claude -p`) reads and writes only in the clone of its place, runs only the acceptance command of its package (no git – AMW commits after its own check), and loads no outside settings, hooks or MCP servers. If its start message differs from the expected one (tools, model, permissions), AMW stops it at once. It gets the database and port of its place, never the real database. Only you can stop it: `amw platz notbremse 1 --von Entwickler` ends the worker with all its child processes; what it had already changed is then in the log and with the lead.

### How does a package report its result to AMW?
A worker at a work place reports through its own tool `ergebnis_melden`, which exists only for its run – exactly one status: done (erledigt), blocked (blockiert, with one question) or given up (aufgegeben, with a reason), plus one sentence. The last valid report counts. An agent in the terminal reports the same like this: `echo {"status": "erledigt", "zusammenfassung": "…"} | amw paket ergebnis 12 --json -` or with `--status … --zusammenfassung …` – only for its own running package. The report only decides where the package goes; whether the work is right, AMW checks itself. What an agent writes is logged as an unchecked statement; its hint goes to the lead only.

### What happens after a worker's run?
AMW checks on its own, outside the work place: only planned areas, no locked or automatically loaded files, no links (junctions, symlinks) pointing outside, no credential patterns, no new addresses to the outside. Then it commits the state and runs the acceptance command and a fixed short suite in a fresh checkout. A fixed table (E1–E8) decides next: all green → ready to merge; acceptance red → one fix-up run; otherwise the finding goes to the reviewer (project setting `paket_pruefer`, else the lead) or, for a question, to you. If a run hangs (default: 20 minutes silent or 15 rounds without a file change, set with `haenge_stille_min` and `haenge_runden`), AMW reports it – only you can stop it. An agent in the terminal reports "erledigt" for a package with an acceptance command with `--zweig`; AMW then files the review request with its finding.

### Who starts a package at a work place?
AMW itself: when a p package is ready (startklar) and work places are set up, the service asks the guard, prepares a free place, checks that the acceptance command fails before building, and starts the worker in its own process – restarting the service does not stop it. After the run AMW checks on its own (through the run queue) and decides where the package goes. If a place is free but nothing is ready – or all packages of a milestone are done –, the lead gets one note with what is missing. To try it out, the lead or you start a package by hand: `amw paket starten 12` – the same rules apply.

### What does an agent get at start?
A short mandatory context: role, project goal and principles, the concept (entry topic and the topic of the running package), its list and open messages, plus the rules as titles only ("KR3 Weg einer Änderung · …") – it gets the full text of a rule with `amw regeln KR3`. Detailed guides are Claude Code skills in the repo (`.claude/skills/amw-befehle`, `amw-automatismen`, `amw-anleitungen`, `amw-hilfe`, `amw-fehlerbehebung`); Claude Code loads a skill only when it fits the work. There are deliberately few with short descriptions, because every skill's name and description are in every session. A skill is only an index of the pages under `doc/` – the guide lives in one place. After a docs change: `amw skills bauen` (for another project's agent folder `--ziel <folder>`). How large the start context is per agent and what a package costs on average: `amw messung --hebel7` (keep it as a reference with `--basis`).

### My agent is waiting for a review – does it get other work meanwhile?
Yes. If its task waits for a review (P…), a stack (`stapel:<branch>`) or a run (L…), the agent is free at once: with “Distribute” set to “on”, AMW assigns the next ready package and wakes the agent, otherwise the lead gets a suggestion. If it waits for an answer or another package, this happens only after 10 minutes. If you set the task to “wartet” (waiting), an open review request for it counts as a reason by itself, and the review result clears it; then the waiting task comes first. You give the kind with `amw aufgabe wartet <nr> --auf … --art pruefung|stapel|lauf|antwort|paket`.
