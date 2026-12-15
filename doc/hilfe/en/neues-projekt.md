# New project – step by step

A project stands on its own: its own agents, rules, tasks and documents. The only thing you create by hand is the project folder – AMW does the rest.

## You need
- Projects can only be created at the PC (Workbench on the computer running AMW). Here you can read the steps.

## Steps
1. **Create the project folder** In Explorer, e.g. F:\webshop. The agents work in it (usually the repository). A folder belongs to exactly one project.
2. **Open “+ New project”** Workbench at the PC › project switcher at the top of the navigation › “+ New project” (also under Settings › Project). ![Open “+ New project”](np-auswahl)
3. **Fill in and create** Name, project folder, lead (empty if you lead yourself), agents, permissions, rule set (the shipped base rule set – tick and adjust single rules –, a copy of another project, or none) and colour. “Create” sets up the folder (hooks, project id, amw command without confirmation), creates lead and agents with a profile and start prompt and writes a start script of its own. ![Fill in and create](np-dialog) ![Fill in and create](np-fertig)
4. **Before the first start: mission and first task** “Go to project” › Settings › Project › Mission: goal, non-goals, principles. Then a first task (Work) or a milestone (Planning) – otherwise the agent finds nothing to do. Project knowledge (tech, build, style) goes into a CLAUDE.md in the project folder; AMW does not create one. ![Before the first start: mission and first task](np-leitbild)
5. **Start an agent** Control room › agent tile › “Start”. A tab “CC1 · project name” opens. On the very first start in a new folder Claude Code asks once whether you trust the folder – confirm with “Yes, proceed” in the tab; nothing runs before that. Then the window says “AMW: als CC1 angemeldet”. ![Start an agent](np-start)
6. **First message** The agent reads rules and messages, fetches its work and reports. You see its messages on Home, in History and on its tile (Conversation). ![First message](np-nachricht)

## Questions
### How does the first agent know everything?
Start prompt – the first sentence of every new session, in the agent's profile (tile › Profile, editable there): who it is, how it calls AMW and what to start with (lead: plan and distribute, agent: fetch work). Start information – on every start, resume and compaction the start hook gives it: command and short guide, goal, non-goals and principles from the mission, active milestones, the concept to read (the entry topic, `amw projekt einstellen konzept_einstieg=TH1`, and only the topic of its running package – no concept documents), its task list, open messages and rules. Project knowledge – Claude Code reads your CLAUDE.md in the project folder by itself.

### Does a new project need MCP?
No. Agents work through the hooks and the amw command; “Create” sets up both in the project folder. Only a lead without direct access (e.g. in Cowork or a VM) uses the file exchange: Settings › This PC › file exchange on; commands in eingang-<project>\befehle in the AMW folder, read copy daten\lesen-<project>.db – the AMW folder must be connected in the desktop app.

### Do I have to copy the service?
No. One service per PC notifies the agents of each project separately. Do not create a second AMW installation.

### What do I create by hand?
Only the project folder (and, if you like, a CLAUDE.md in it). AMW creates project, agents, profiles, hooks and start script.

### How do I pick the project folder?
With “Choose folder …” next to the field: the AMW opens the normal Windows “Select folder” window on this PC – click into it once, pick the folder. Cancel changes nothing; you can also type the path.

### Do I need a Git repository?
Not for AMW. Recommended for code: an agent closes tasks with evidence – a commit, file:line or a follow-up task.

### My existing files are in another folder – what now?
If you choose “From existing material”, the AMW suggests the project folder next to them (F:\Game-Work becomes F:\Game). If it is empty, the right side shows “Take over the existing files?”: one click on “Yes, take over” copies the files (the originals stay as they are), creates a Git repository, sets name and email for this repository only (from your Git profile, otherwise you enter them in the box), adds .gitattributes for line endings, makes the first commit and creates the empty working folder for the agents. A project folder that already contains something is never filled: if it differs from the existing files, the wizard asks whether it already is the project or whether you pick another one.

### What is the agents' working folder?
A separate empty folder next to the project folder (suggestion: “<project folder>-Arbeit”). The AMW creates the agents' workspaces in it. It is never inside the existing files, never inside the project folder and never on the system drive.

### What happens to the topics from the review?
The topics the agent confirmed with you while reviewing the files are created as a draft in the project, with text and the places where they were found. You release them under Project path › Topics.

### Full test run command, version file and changelog file?
Without these three every delivery stops. If you choose “From existing material”, AMW suggests them on the right under “Delivery” – recognised from your files (e.g. Godot from tools/, Python tests with unittest, VERSION or project.godot, CHANGELOG.md) –; “Accept” makes the suggestion count. If VERSION or CHANGELOG.md does not exist yet, “Yes, take over” creates it with the first commit. If a project with packages later lacks one of them, a question appears under “For you”: answer A enters the suggestion.

### Why do the agents never ask in their own window?
A choice question in the terminal stops the session, and AMW does not see it. So Claude Code's question tool is blocked in every folder AMW sets up (also in folders set up earlier – on the agent's next start). Questions to you always come through “For you”.

### Release route and health check?
Under “Release route” you set who releases (as today the lead – or AMW itself) and when AMW publishes (at the milestone or on every release). Optionally add a release command that goes live after the tag, e.g. uploads a site; empty means live is main with a tag. Also optional is “View”: how you view the live version at acceptance – an address (https://…) or a command AMW starts in the project folder (e.g. the game); empty means no “View” button. You can change it later under Settings › Project. “After release” holds the health check – a command that shows whether the project works (e.g. “Does the game start?”) – and whether AMW reverts a package at once when the check fails (default: no, the agent decides first, with a deadline). AMW suggests the values from your files; “Accept” makes a suggestion count. “Test run” runs the health check once in the project folder (never in the existing material) – as a run with screen access, so it starts only when the screen is free; the result is shown at the field.

### Large images in the existing files?
The agent looks at images over 1.5 MB in a reduced size. For that the service uses the Pillow library (source: PyPI, licence MIT-CMU/HPND) if it is installed in the service's Python. Without it, such images stay “listed only”.

### Where are the Claude Code sessions?
The agents work in the project folder. Claude Code keeps the history in your user folder under .claude\projects, per folder. In the Workbench: tile › Conversation.

### May the agents have the same names as in the other project?
Yes, CC1 may exist in every project. The tab is then called “CC1 · project name”; each session registers only in its own project.

### Move a project to another computer?
amw sichern --projekt <name> writes the project as a database of its own including documents (guide “Several projects” in the docs).
