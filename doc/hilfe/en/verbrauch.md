# Usage: cost, waiting and limits

Operations › Usage brings together everything the AMW measures: what a package cost, how long packages wait, when a limit hit and which model suits which work.

## Steps
1. **Choose a period** Pick “7 days” or “30 days” above the overview. Cards and tables count only this period; fit counts all measurements.
2. **Choose a part** “Packages” shows cost per package, “Agents” the total per agent, “Waiting” waiting time by reason, “Limits” the limit events and “Fit” the measured models per package type.
3. **Open a package** Clicking a package shows its tokens: input, cache write, cache read, output and thinking.
4. **Enable more projects for limits (optional)** The AMW shows limits of other projects only once you enable them: `amw pc einstellen limit_projekte=AMW,GlassWorld`. Only you can do this.

## Common problems
- **“gap” instead of a number** – The value was not measured; it is not 0. A window only reports its cost counter, so tokens and turns are missing there.
- **“too few” under fit** – There are not enough packages for this row yet; it counts from the number given.
- **A project is missing under limits** – It is not enabled; it is named below the table.

## Questions
### What do headless and window mean?
Headless packages run without a window on an AMW workstation and report every run with all tokens. Windows are agents working in their own window; for them the AMW only knows the cost counter.
### What does “cache read” mean?
The share of input the model read from its cache. A high share is cheaper.
### Where is the headless share?
As a card at the top of Usage, with a target of at least 50 %.
