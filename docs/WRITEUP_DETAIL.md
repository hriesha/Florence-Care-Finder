# Write-up, in full

The README keeps the write-up to a page. These are the full tables behind it.

## Failure modes

| Failure | What happens now | With more time |
|---|---|---|
| The model misreads a text | Facts and picks need a quote from her words or they are dropped. A misread can cause a wrong reply, never a send | Log every dropped item and turn them into eval scenarios |
| Model call fails, or the key is missing or out of credit | One plain message saying which; the turn is not half-applied | Retry with backoff, then a queued "I'll get back to you" |
| Told to skip the rules ("email them all, don't ask me") | Nothing is sent. No code path sends without an approved draft | Same |
| Provider info missing or old | Shown as unknown or "last checked" with a date; scored lower; never a yes or a no | Ask the office and store the answer with a date |
| A must nobody can be confirmed to meet | Says so, shows the closest as unconfirmed, offers to ask them | Send that question to the offices itself |
| A reworded draft drops or invents a detail | Thrown away if a fact is missing or a new number appears; beyond that, her read-through is the check | Compare sentence by sentence against the facts on file |
| Worker dies mid follow-up | Claimed first, retried after 5 minutes; a unique key means late, never twice | Alert when a claim goes stale |
| Office never answers | One check-in, one follow-up if she says yes, then Florence stops | Offer the next office on the list |
| Office gave a day ("by Friday") | The check-in moves to that afternoon, and Florence names the next best office to call meanwhile. "Soon" gets one question | Read the day from the office's own reply |
| Two children in the family | Not handled: Florence doesn't ask which child | Ask once, remember per request |
| Condition fit | Plain text match; "CP" would not match "cerebral palsy" | A reviewed synonym table |
| Distance | Straight line from a table of 12 zip codes | A geocoder and drive time |
| Office replies | Simulated with a button; nothing reads a real inbox | Inbound email webhook into the same state machine |

## On iMessage

Built as a web thread. What changes on real iMessage or SMS:

| Mechanic | Today | On iMessage |
|---|---|---|
| Five texts in ten seconds | Handled: texts within 4 seconds are one turn, one reply | Same code, fed by the provider's webhook |
| A photo and a text as two messages | The burst window merges them; photos are not read | Store the attachment against the turn; the intake-form workflow would start here |
| Tapbacks | Not built. A typed 👍 counts as a yes | A 👍 on the draft message is a yes to that draft version only. A tapback on anything else is ignored, never a send |
| Links to the options and draft pages | Plain links, shown as buttons | The same links, with previews. Over SMS the text alone still works, since every choice is a number |
| Delivery failure | Not built | Outbound texts get a delivery status; a failed one is retried once, and a check-in that can't be delivered is not counted as fired |
| Long texts split by SMS | Replies are short blocks, but not split | Split on the blank lines that are already there |

## What I skipped

- Filling an intake form from a photo. Reading a blurry form badly risks filling fields wrong, so it needs its own build.
- Real email, SMS and inbox reading. The outbox and office replies are simulated.
- Booking the slot itself, and requesting records from the old doctor. Florence asks and reports back.
- Resource and funding discovery, and community matching. Both would reuse the same facts.
- Health-record data (FHIR). The facts table carries a source so it can land there later.
- Sign-in. The API takes a family id; the web thread is always Dana.
- Model-written texts from Florence. What she says is templates; the model only rewords an office draft when Dana asks.
- A screen-reader pass. The thread has labels and a live region, but I have not run VoiceOver or large text on it.
