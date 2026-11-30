# Delete a project
Removes a project and everything that belongs to it from the AMW – other projects stay complete.

## You need
- The workbench on the PC or your own terminal. It does not work online or from an agent session.
- At least one other project. The project **AMW** cannot be deleted.

## Steps
1. **Open the card** Settings › Project › "Delete project" – in the terminal: `amw projekt loeschen <name> --von Entwickler`.
2. **Read the preview** The AMW shows how many entries go away and what stays on disk.
3. **Type the name** To confirm, type the exact project name; only then does the red button unlock.
4. **Delete** First the AMW backs up the whole database; the path of the backup is in the message.
5. **Continue** The workbench reloads and shows another project.

## Common problems
- **"Das Projekt AMW lässt sich nicht löschen"** – Intended: the AMW itself always stays.
- **"Das einzige Projekt lässt sich nicht löschen"** (the only project) – Create another project first.
- **"… angemeldet oder laufend"** – A run of the project is queued or running; try again afterwards.
- **"Löschen abgebrochen, nichts geändert"** – The final check found something orphaned; the database is unchanged. Pass the message to the lead.
- **The button stays grey** – The typed name differs (case matters).

## Next
- The only way back is the backup named in the message.
- Everything of the project in the database is gone: topics, milestones, packages, messages, runs, questions, decisions, document references, settings, appointments, plan history – including what only hung on it via a task, a run or a topic. Nothing is left orphaned.
- Lead-round entries addressed only to this project go too.
- If something in another project pointed at the deleted one (e.g. a session at one of its tasks), the entry stays and only loses the reference.
- Everything on disk stays: project folder and document storage. Only the project's MCP key is removed.
