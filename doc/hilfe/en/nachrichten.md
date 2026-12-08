# Messages: for you, read along, sent

Everything you write to agents and everything they write to you is in one place – from all projects on this PC together. Every line shows its project with a colour mark; at the top you pick “All projects” or a single one. Notices from the Workbench itself show “System” as the sender. For each recipient you see how far a message has got – and as long as nobody has read it, you can withdraw it.

## You need
- The Workbench at the PC or the online site. Knowledge › Messages.

## Steps
1. **Write** Messages › “+ Write” – pick a recipient (one agent or everyone), type, text. From an agent (“Message”) the recipient is already filled in.
2. **Write from anywhere** Wherever you look at something – topic, milestone, decision, run, review – there is “✉ Message about this”: the reference is filled in and a recipient suggested (you can change it). Topics and milestones show “Messages about this” below as a small conversation. For tasks and documents you keep writing in their own field – that carries the reference too.
3. **Follow the status** “Sent” tab: per recipient sent › notified › read › done. Hover over a step to see the time.
4. **Read the thread** Clicking a message shows the whole thread on the right, as in a mail program: everything with the same reference (or in the same reply chain), including what agents wrote to each other about it – oldest at the top, the chosen message outlined. The list shows “· n in thread”. Long threads show the last 30 first (“Show older”). On a phone it opens as its own view (“‹ For you” returns).
5. **Work through “For you”** The “For you” tab first shows only unread messages (“unread only” is on); at the top “n to do for you” counts all projects. Unread is bold. Tapping opens it and marks it as read – it stays in the list until you leave the page, but no longer counts. “Reply” writes back, the reference comes along; “Done” marks the one shown, “All done” all open ones – like `amw erledigt`, also online and on the phone.
6. **Withdraw** Sent › pick a message › “Withdraw” – as long as **no** recipient has read or done it. It disappears for every recipient and stays with you as “withdrawn”.

## Common problems
- **A message stays at “sent” for a long time** – The agent is not running, or it is a chat lead that only reads on its own rhythm. The start page shows whether it is running.
- **“Withdraw” is greyed out** – A recipient has already read it. Send a new message (“please ignore”).
- **The reference is missing** – Messages via “+ Write” in the menu are general; write via “✉ Message about this” on the item and it comes along.

## Next
- Questions to you are only under the “Questions” menu item – with follow-up questions, additions and your answer. Messages only shows a note at the top saying how many are open.
- Only the lead (and the co-developer) asks you. If another agent asks, the question goes to the lead: the lead settles it or asks you – then as the lead's own question, reworked first or bundled with others; who asked originally is shown in the history. Tasks and questions sent to you as messages also go to the lead first; info (e.g. “live”) still comes straight to you.
- Every line shows its kind: ✉ message from an agent, ⚙ notice from the Workbench. To mark several open ones as done at once: tick them (or “select all unread”), then “Done”.
- What agents and lead write to each other is under “Read along” – from all projects, read only, it never counts.
- The control room shows only a card with the newest messages for you – one click takes you to “For you”. The number in the menu is for the chosen project, “n to do for you” on the page for all.
- On the PC the list and the message scroll separately, as in a mail program: you can read on the right without losing the list.

## Questions
### What do the steps mean?
**sent** – the message is in AMW. **notified** – the service has woken the agent (chat leads read on their next round). **read** – the agent has fetched it with `amw lesen`. **done** – it has dealt with it. **being sent …** – online only, until the PC has taken it over.

### What counts as a message to you?
Only what you need to act on: questions, review requests and tasks for you, answers to your messages, and AMW messages that need something from you (for example “ready for acceptance” or “drive is getting full”). Infos and reports stay readable but do not count. “Ready for acceptance” disappears by itself once the milestone no longer is. The lead learns that a priority run has been waiting long or a package is stuck.

### When does the AMW notify an agent?
For orders, questions, answers, refusals, approvals, review requests and reports – for an info only if it answers an order the recipient gave (the AMW also recognises that by the reference); otherwise an info only sits in the inbox and is seen at the next read. If the agent is working right now, the AMW waits until its next stop and then sends everything together as one notification. That saves cost. Immediately, even in the middle of work, only stop, corrections and everything you write yourself get through.

### And if the lead does not react?
If the lead got a notification but has not read the message after 10 minutes and has written nothing since, the AMW wakes them once more – at most once per message. If an agent asks the lead for something (merge OK, review, approval, decision), it has to send it as a question; as an info the AMW refuses it, because an info does not wake.

### What if the recipient is not allowed to carry out an order?
If an order names an amw command with a number or an agent – such as `paket zustand 12 startklar`, `freigabe merge A12` or `agent starten CC1` –, the AMW first checks whether the recipient may do it. If not, it does not accept the order and tells you right away who may. If only the human may, the matching question with a button comes with it. Free text without a command is not checked.

### What happens when an agent refuses an order?
“I am not allowed to” is not an info but a warning. A refusal has the type “abgelehnt” and always wakes whoever gave the order. If an agent writes it as an info or answer (“darf ich nicht”, “geht von mir nicht”, “nur Lead/Mensch”), it counts the same. It stays under warnings in the control room until the case is solved. The AMW asks the agent in one sentence what went wrong and passes the order on by itself: to the lead or, if only you may do it, as a question with a button under “For you”.

### Who learns that a state can be approved?
If a full test run ends green on exactly the state the reviewer marked green, the AMW tells the reviewer “freigabereif” by itself, with the ready command for the merge OK. If the full run is red, reviewer and builder are told.

### How does a reply end up in the right conversation?
When an agent writes only to you, its reply attaches itself to your last unanswered message to it (up to 2 days old) and inherits its reference.
