# Delete a project
Removes a project and everything that belongs to it from the AMW – other projects stay complete.

## You need
- The workbench on the PC or your own terminal. It does not work online or from an agent session.
- At least one other project. The project **AMW** cannot be deleted.

## Steps
1. **Open the card** Settings › Project › "Delete project" – in the terminal: `amw projekt loeschen <name> --von Entwickler`.
2. **Read the preview** The AMW shows how many entries go away, what goes online too ("Online too: directory entry, n records") and what stays on disk.
3. **Type the name** To confirm, type the exact project name; only then does the red button unlock. If the project is also online, choose "1 = only on this computer" (the online entry stays, e.g. because another computer runs the project) or "2 = everywhere" – with only one computer, 2 is preselected, with several 1; if the online store is unreachable right now, nothing is preselected and you choose.
4. **Delete** First the AMW backs up the whole database and, as a file next to it, what lies online for the project; the paths are in the message.
5. **Continue** The workbench reloads and shows another project.

## Common problems
- **"Das Projekt AMW lässt sich nicht löschen"** – Intended: the AMW itself always stays.
- **"Das einzige Projekt lässt sich nicht löschen"** (the only project) – Create another project first.
- **"… angemeldet oder laufend"** – A run of the project is queued or running; try again afterwards.
- **"Löschen abgebrochen, nichts geändert"** – The final check found something orphaned; the database is unchanged. Pass the message to the lead.
- **The button stays grey** – The typed name differs (case matters).
- **"Online nicht entfernt …"** (not removed online) – The online store was unreachable. The project is deleted locally; the leftover then appears in the project picker as "Leftover of a deleted project – online only" with a "Remove" button. Click it, type the name, "Remove leftovers".

## Next
- The only way back is the backup named in the message.
- Everything of the project in the database is gone: topics, milestones, packages, messages, runs, questions, decisions, document references, settings, appointments, plan history – including what only hung on it via a task, a run or a topic. Nothing is left orphaned.
- Lead-round entries addressed only to this project go too.
- If something in another project pointed at the deleted one (e.g. a session at one of its tasks), the entry stays and only loses the reference.
- Online, these go too: the entry in the project directory, its views, its mailbox and the assignment of its files.
- If the project picker shows a project of this PC that no longer exists here (no ↗, "Leftover …" with a "Remove" button, on the PC only), it is an earlier leftover – removing works like deleting: type the name, a backup is made first.
- Everything on disk stays: project folder and document storage. Only the project's MCP key is removed.
