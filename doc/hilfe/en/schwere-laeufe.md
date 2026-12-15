# Heavy runs: tests and builds through the queue

Several projects share one PC. If test suites, builds or image runs start at the same time, memory runs out and all of them fail. The AMW therefore puts such runs into one queue for the whole computer – automatically, without an agent having to remember it.

## You need
- Agent folders set up by the AMW (`amw einrichten agenten-ordner <folder>`).
- The switch “Send heavy commands through the queue” under Settings › This PC (on by default).

## Steps
1. **Update the folders** Run `amw einrichten agenten-ordner <folder>` once for every agent folder. This adds the hook; running sessions pick it up after a few seconds.
2. **What happens then** If an agent starts a heavy command directly (for example the whole test suite), the command is not executed. Instead the agent gets the ready-made replacement: `amw lauf ausfuehren --leicht --beschreibung "Test-Suite" -- <its command>`. It waits until the computer is free, then runs and returns the result. If the same command only appears as quoted text (for example in a message or a commit description) or in a heredoc, this does not apply – only what actually runs is checked; after `cmd /c "…"`, `bash -c '…'`, `iex "…"`, `Start-Process … -ArgumentList "…"`, `start "" "…"` or `& "…"` the content counts as a command.
3. **Light or heavy – always say which** `--leicht` for normal building and testing: runs in parallel (Settings › This PC › “Light runs at the same time”) and never waits for heavy runs. `--schwer` for AI, graphics card, a window or a lot of memory: runs one at a time. Without either, the AMW rejects the run with this explanation; a recipe brings its own kind. An agent never runs two runs at once – both in the same folder would go wrong.
   A light run also runs next to a full test run. A heavy run waits until the full run is finished – unless it is short (`--dauer` up to 10 minutes, such as the screenshots of one package); such a run is stopped after 20 minutes. Two full runs never run at the same time.
   A test run gets fixed cores when it starts – at most half of the physical cores, a full run all free ones – so all runs together never use more than the machine has; `amw lauf zeige <nr>` shows them.
4. **Add your own commands** Under Settings › Project › “More heavy commands”, enter one `Name = pattern` per line, for example `Render maps = maps\.py`.
5. **State the need** If you know what a run needs, say so: `--braucht-gb 4` (memory), optionally `--braucht-vram-gb` (graphics memory) and `--braucht-platte-gb` (free disk space). Without it the AMW uses what the same kind of run by the same agent really needed recently (measured, with a margin) – the first time, the project's memory limit. Nobody has to guess.
6. **Check** Control room › Controls › “Computer” shows how many runs are in progress and waiting, and when the computer is expected to be free.

## Values to enter
| Field in the AMW | Where it comes from |
|---|---|
| Send heavy commands through the queue (This PC) | leave it on; off means agents start everything directly |
| Project priority (This PC) | high, normal or low for each project, default normal |
| Move up after waiting (This PC) | one level higher after waiting this many minutes, default 30, 0 = off |
| Keep room for priority (This PC) | leave it on; off means other runs start even if the memory for the priority run is then missing |
| Memory reserve (This PC) | how much stays free for you, default 3 GB |
| Show long-term memory use from (This PC) | a program outside the queue that uses at least this much memory appears in the controls, default 4 GB, 0 = off |
| More heavy commands (Project) | Name = pattern, one entry per line; the pattern is a regular expression |

## Common problems
- **An agent still starts tests directly** – Its folder does not have the hook yet: run `amw einrichten agenten-ordner <folder>`.
- **A run waits for a long time** – The controls say why: the computer is busy, too little memory is free or a run ahead is waiting – then it also says how much memory that run needs and how much is usable. The human or the co-developer can move a run to the front – with “Move up” in the Computer tile or with `amw lauf vorziehen <nr>`; the run is then at the very front, ahead of every priority level. A lead can only move runs up within their project: ahead of the project's other runs, not ahead of other projects' runs. The list therefore says “moved up by the developer” or “moved up within the project”.
- **A full run does not count for a release** – At its start a run records the commit of the folder its command switches to with `cd`, otherwise of the folder you queue it from. If only a script changes the folder, AMW cannot see it: start the command with `cd /d <folder> &&` or queue it from the worktree it checks. The line “# Stand …” at the top of the output shows the recorded commit.
- **A full run hangs** – A full run has no fixed time limit. Every test process reports each test; if a test takes longer, it sends a sign of life (“lebt: …”) at least every 5 minutes. If that is missing, the full run waits another 5 minutes (grace period). You set both times under Settings › Runs (Sign of life, Grace period; they apply to all runs on this PC). Only after the sign-of-life time and the grace period without any line does it stop that one test process together with its browser, show the module and the test as failed (“Kein Lebenszeichen”, no sign of life) and continue with the remaining modules. A slow test that keeps reporting keeps running. A fixed deadline exists only if the project sets one (project setting `gesamtlauf_frist_min`, default 0 = none); then it writes under “Läuft gerade” (running now) which test ran last, and the lead gets a message.
- **A test fails** – Run it once more before you fix anything. If it passes then, it was flaky: note it, don't rebuild. The full run repeats failed modules once by itself and lists them under “~~ wackelt” (flaky). For a headless package the AMW also repeats a failed acceptance check once; passing then means accepted, with the note “Wackler” (flaky).
- **“!! Baum während des Laufs geändert” (tree changed during the run)** – Something changed in the checked folder during the full run (a new commit or changed files, except `daten/`), for example because someone built there. The run then ends with FAILED and does not count as evidence. Build in another folder and start the run again.
- **A single short test is rejected** – The pattern is too broad. Single test modules stay free; make your own patterns narrower.
- **“Muster ungültig”** – The pattern is not a valid regular expression, for example a bracket is missing.

- **The computer is idle, but nothing starts** – A program outside the queue is using the memory, for example a local AI server or a virtual machine. The controls show under “Computer” which program it is, how much it uses and since when. Close it yourself when you no longer need it – the AMW never closes anything.

## Next
- Heavy by default: whole test suites, browser tests, builds and the split of the web branch.
- About runs of another project you only see that the computer is busy and until when – never what is running there.
- Every computer has its own queue.

## Questions
### How does a project get priority?
Under Settings › This PC › “Project priority” you set high, normal or low for each project. Waiting runs then go in this order: first what you moved up yourself, then “high”, then “normal”, then “low” – in order of arrival within a level. A run that is already running is never stopped. The waiting reason names the priority; in the timeline “Computer – today” priority runs are marked with ▲, and the controls list them briefly. The setting belongs to the PC, not to a project – you only see the names of other projects on the PC. Within the same level, the project ranking comes next (`amw pc einstellen projekt_rang=AMW,GlassWorld,LayerIT`, only you; projects not listed come after), and only then arrival.

### Can a project run heavy jobs only at certain times?
Yes: `amw projekt einstellen lauf_fenster=18:00-07:00` (you or the lead; local time, may span midnight; empty = any time). Heavy runs of this project then start only within that window. Outside it the run shows “wartet auf das Zeitfenster ab 18:00” (waiting for the time window from 18:00) and holds nobody up – other runs move past. Light runs and AI jobs (they have their own AI window) are not affected; a run that is already running is never stopped. On the whole PC only one run at a time uses the graphics card and the screen.

So that nothing starves, a waiting run moves up one level for every 30 minutes it waits (adjustable, 0 = off). If two runs end up on the same level this way, the one whose project has that level itself goes first – a real “high” before one that moved up. But once a run that moved up has waited on “high” for longer than those minutes, it goes ahead of every “high” run that came after it: priority speeds things up but never locks anyone out. While a run with “high” waits, another run starts only if enough memory stays free for it afterwards. If it still waits longer than 20 minutes, you get a notice with the reason – only you can move it up. If a run does not fit even with the queue empty, it holds nobody up: the others go past until enough memory is free outside the queue. The same applies to graphics memory: if it is short although no run is using the graphics card, runs with a window go past, and the run starts as soon as enough is free. The waiting reason then says how much the card has, how much is used outside the queue and by which programs – programs the AMW did not start itself are closed only by the human. If less is enough, register the run again with a smaller `--braucht-vram-gb` or without `--gpu`; a note appears right when queuing if it will never fit this way.

If a run registered without `--schirm` opens a window anyway, AMW notices: from then on it counts as a run with a window, its agent and the lead are told, and if the screen is taken, the agent is asked to end it (AMW never ends anything itself). For the next 7 days the queue accepts the same run only with `--schirm` – likewise if a run without `--schirm` was closed from outside while the screen was taken. Starting it without a window (for example with `--headless`) counts as a different run. A new console window counts as a window too (for example when a console program is started without a console of its own and Windows opens one for it) – start such programs invisibly, e.g. in PowerShell with `Start-Process … -NoNewWindow` or `-WindowStyle Hidden`. AMW only sees which program has a window, never the window title.

**Continuous run:** A long run that is headless and uses no AI, graphics card or window (for example a game simulation) is registered with `--dauerlauf --braucht-gb <GB>`. It runs next to the heavy run, its limit counts towards the reservations (other runs take it into account), and “Computer” shows how much it currently uses. If it uses more than its limit or memory runs short, AMW asks its agent to end it and tells the lead – it does not end it itself.

### How long may an agent's own heavy run take?
During the day at most as long as a short test (project setting `kurztest_min`, default 5 minutes). The limit is shown at registration; at the limit the run ends, and whatever was not finished is named in the output. Longer only with `--nacht` – the run then starts at night (in the AI window, otherwise 22–06) – or if you move it up. Short tests and the AMW's own runs are exempt. An agent's full suite falls under the limit too – AMW runs it when bundling and at night.

### What happens if the agent's window ends the waiting command?
Nothing is lost. `amw lauf ausfuehren` stores the command, folder and result file when it queues. When the run is due and the waiting command in the window is gone, the service starts exactly this command in the same folder and writes the output to the result file; the agent gets a message with the return code at the end. Runs with a window (screen) are not started by the service.

### What happens to runs when the computer restarts?
At the next start the AMW detects which runs were cut off, frees their slot and tells the agent and the lead how far they got – with the ready-made command to start again. The output so far is kept. The AMW restarts a full test run once by itself if the folder is clean and on the same state; the agent starts everything else. If a task is waiting for an aborted run, it keeps waiting until a replacement is named. The AMW does not end any programs.

### When does a release go live?
In the next minute after the GREEN. The way: review request (AMW starts the quick test on exactly that state itself), GREEN from the lead – AMW's bundle round runs every minute and releases the package itself: onto main, version, tag, for AMW itself a service restart. No second test run: the green quick test on the package state is the proof; without one, AMW runs only the tests of the change. If several packages turn green in the same minute, they go live together (one version, one restart). If a package can't be put onto the current main (conflict), its agent gets the finding and rebases. Package tests (`tests/test_a<number>_…`) leave the code base when the package goes live – they stay in Git. With the approval chain on (`abnahme_kette=an`) the package waits for the merge OK of the merge service. If p packages are running for AMW, the green package waits until they are done – meanwhile AMW starts no new ones. Once a night AMW runs all tests on main (setting “Full test at night at”, `klick_nacht`, default 02:00) and reports failing modules. Only you can start a bundle by hand (`amw paket ausliefern-buendel --von Entwickler`); agents and the lead cannot.

### How does an urgent fix go live?
Like every package: review request with AMW's quick test, GREEN – AMW releases it in the next minute. A fix OK is no longer needed; `amw freigabe fix A<number>` still exists but changes nothing about the way.

### What happens if the full test fails?
If a bundle runs tests (only when a package has no green quick test) and they fail, AMW splits the bundle into halves until the package at fault is found. The halves run only the test modules that failed in the full test – no second full test. The package at fault stays out and its builder gets the finding; the rest goes live. The lead gets one summary (“Bündel geteilt: A… raus, Rest live”) with the modules. A module that failed only in the first pass and passed on the repeat does not count as failed.

### What happens if something is broken after a release?
For a project (not for AMW itself) its release command runs first after every release, if set (`live_befehl`, e.g. upload the site – a failure counts like a failed check), then its health check (project setting `gesundheit_befehl`, e.g. “Does the app start?”; without a check AMW only checks that main is on the new version). If it fails, the agent of every package in that state gets a task with a deadline (`zurueck_frist_min`, default 30 minutes). The agent decides: fix it – a new package on the same fast route – or roll back and start over (`amw release entscheiden --aufgabe N --wahl reparieren|zurueck`). If nobody decides by the deadline, AMW reverts the package with git revert as a new version; the rest stays live. With `sofort_zurueck=an` this happens without a deadline. If the night's full test is on (`nacht_volltest=an`) and fails, AMW finds the first failing version via the version tags (with the failed test modules only) and takes the same route for its packages. Nothing is deleted: tags, commits and the package's branch remain. AMW itself does not roll back automatically – if something breaks there, the human, the TL and the agents fix it.

### Does the full run for a bundle run all click tests?
The night bundle does: it runs the full test with all click tests. A fix runs only the tests for its change. A bundle you start by hand runs all fast tests and only those click tests (tests in the browser) that touch the areas the packages changed. The AMW works this out by itself: an AMW module by its name in the test, a Workbench page by the pages the test visits. If a package changes shared building blocks of the pages (style, page frame, texts) or the test runs themselves, all click tests run. The top of the output lists the ones that did not run (“Klick-Tests nur für geänderte Bereiche”). After a failed full run and the fix, the next run repeats only the failed click tests and those for areas changed since the failed state. All click tests run once at night; the lead gets one message in the morning about any that fail.

### What is the quick test?
The test of a single change: `amw test kurz --zweig <branch>` in the branch's tree. AMW picks the test modules from the changed files (plus the fast guards such as block list, line endings, help) – not the agent. Tests in the browser (click tests) never run here, not even the package's own; the night test runs them. The quick test has a hard limit (project setting `kurztest_min`, default 5 minutes): the guards, changed and new test modules and the direct tests of a changed file (tests whose name names the file, e.g. `test_kern` for `amw/kern.py`) always run; the other tests that merely load a changed module are added by run time, fastest first, while the measured run times fit. When the limit is reached, the quick test ends – that is not a failure. What did not run is counted in the first line and named at the end (“Zeitgrenze … erreicht – … erst im Nachtlauf”); it runs in the nightly full test, which runs everything. A quick test is not a full run. In the AMW project AMW starts the quick test for every review request itself if none is green on exactly that state yet; the review request reaches the reviewer only once it is green. `amw test kurz` stays optional while building.

### How long does the night test run?
Until 06:00 at the latest. From then on, the day's runs have priority: the night click test does not start any more; if it is still waiting in the queue, it does not start; if it is still running, it ends at 06:00. The morning message to the lead says how far it got (“… von … Modulen gerechnet”). So its start time (`klick_nacht`) must be before 06:00.

### What happens to old package tests?
A package test (`tests/test_a<number>_….py`) is a building tool. Once its package is live and it has passed in three night runs, AMW deletes it with the night bundle (own commit “Paket-Tests gelöscht”, listed with names and size in the bundle log). It stays in the Git history. A package test that another test or AMW itself names stays. Anything important a package test checks belongs in the test of its subject area first.

### Does an agent have to watch the queue?
No. “is due” and “runs longer than expected” no longer wake anyone – they only show in the Workbench. Only the result wakes. `amw lauf warte` prints the reason only when it changes. Runs that AMW executes and ends itself (cross-reading, planner, negative test, workers, bundle) send no message at all when they start – only an error at the end is reported.

### Why is memory set aside for a running run?
A run often needs its memory bit by bit. So that no second run starts next to it and takes that memory away, the queue keeps its need free. If it did not state a need, the limit of its project applies – but only for the first 15 minutes; after that, what it really uses counts. The waiting reason says how much is set aside for which run.

### What happens if the hook fails for once?
Then the command simply runs – an error never blocks anything. The error is written to the log `%LOCALAPPDATA%\amw\hook-fehler.log` on this PC; if there is something in it, have a look, because heavy commands then start directly again.

### What does “in long-term use” mean?
A program that does not run through the queue and has been using a lot of memory for more than 10 minutes. The AMW only reads the name, memory and start time of the processes – no command lines. Many small processes, such as a browser, do not count.

### What does the AMW do when the disk fills up?
It warns: in the controls under “Computer” and with a message to the lead and you as soon as a drive holding the database or a project folder has less than 15 % free, and urgently below 5 %. Settings › This PC lists the drives and the clean-up suggestions: old backups with size and age. Nothing is deleted automatically. If an archive folder is set, you move old backups there with one click; every move is listed in archiv-protokoll.txt.

The AMW also measures the work folders of the Claude sessions (%TEMP%\claude) – per session with agent and project, under Settings › This PC › “Claude work folders”. If a session uses more than 10 GB, its lead and you get a notice. Old working copies in it (folders with .git, unchanged for over a day) are listed with a ready PowerShell command to remove them; the AMW never runs it.

### Can I switch this off for one computer?
Yes: Settings › This PC › switch off “Send heavy commands through the queue”. The queue itself stays, only the rejecting stops.
