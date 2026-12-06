# Keep an eye on the service

The AMW service works in several parts side by side: the main loop (notifications, supervision, queue), the file exchange, the sync with the online storage and the AI worker. Each part reports after every round. A watchdog checks that they all report.

## Steps
1. **Look** Operations › Service shows for each part whether it is running, when its last round was, how long it took, how often it was restarted and its last error.
2. **Watch the colour** Green: all fine. Yellow: the last round had an error, the part has been silent longer than allowed, or it was restarted in the last hour. Red: the part is stalled – then the control room shows a banner too.
3. **Nothing to do** If a part stays silent longer than allowed, AMW restarts it by itself and sends you one message. The other parts keep running.
4. **Only step in for the main loop** The main loop cannot replace itself. If it stalls you get a message; then restart the service: `amw dienst neustart`.
5. **Daily backup** Once a day from 03:00 the service backs up the database and the document store into the folder *tagessicherungen* next to the database – not while a heavy run or a full test run is going (then afterwards). Everything from the last 7 days is kept; of the older ones, the newest of each calendar week goes to the archive folder (Settings › This PC) and stays there for 2 months, the rest is deleted. The same rule applies to the backups made before changes next to the database. If the archive folder is missing or too full, nothing is moved or deleted and you and the lead get a message. Operations › Backups shows “last … · next … · 7 days kept”.
6. **Clean-up** Once a day the service removes temporary data that the AMW or an agent created: working copies of finished packages, old detached attempts, old base and batch copies, run outputs older than 7 days, old maps and the Claude folders of finished sessions. Anything in use is never touched: the branch of an open package, a folder with a run in the last 24 hours, an agent's working folder. On a PC this only starts after approval; until then the lead gets the list. View: `amw rechner aufraeumen`; approve (lead or you): `amw rechner aufraeumen --freigeben`.
7. **Report leftovers** Open entries of the AMW whose cause was settled more than 24 hours ago – review requests, wait reasons and wake-ups for finished or discarded packages – are reported to the lead in one message with kind, package and age, each only once. Once all of them are closed, the service closes the message itself.

## Values to enter
| Part | Allowed silence |
|---|---|
| Main loop | 3 minutes |
| File exchange | 5 minutes |
| Sync | 15 minutes |
| AI worker | 30 minutes (it runs jobs within its round) |

## Common problems
- **Everything red, "The service has stopped reporting"** – The service is not running or hangs completely. `amw dienst status` shows whether it runs; `amw dienst neustart` restarts it.
- **A part stays yellow** – Its last round had an error, for example no network for the sync. The error is shown in the table; often the next round clears it.
- **"off"** – The part is not switched on in this service, for example the sync without online storage.
