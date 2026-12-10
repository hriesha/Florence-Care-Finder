# Decisions

Short log. Newest at the bottom. Each entry: what, why, what it costs.

## 1. Texting + finding care
Hardest workflow on the simplest interface. Puts the difficulty in data, ranking and scheduling, where it can be tested, instead of audio plumbing.
Cost: lower interface credit than voice.

## 2. Reliance, not engagement
Florence earns reliance by closing loops (booked, answered), not by messaging more. Nudges only come from real events, one per event, never in quiet hours.
Cost: fewer touchpoints to show in a demo.

## 3. Unknown is a value
Provider fields are NULL when not known and shown as "unknown" with a last-verified date. The ranking lowers confidence instead of guessing.
Cost: rankings look less certain than a competitor that guesses.

## 4. The database enforces "never twice"
Unique key on follow-ups and on outbox drafts, claim-then-send worker. Code bugs can delay a send, not duplicate it.
Cost: a crash between claim and send needs a reclaim timeout.

## 5. Approval is tied to a draft version
A yes approves one exact draft. Any edit makes a new version that needs its own yes.
Cost: one extra tap after edits.

## 6. Facts carry a source
Facts carry a source so EHR data (FHIR) can land in the same table later, marked as EHR-sourced and ranked above what Dana typed. Not built.
Cost: every fact write has to name its source, even in the seed.

## 7. Dana can change the ranking
Suggestions come first, ranked with default weights, with one short question: does sooner or closer matter most, or is anything a must? If she says so, the weights shift. A must is a hard line: a fresh no drops the provider, but unknown or old info keeps it on the list marked "can't confirm" instead of guessing either way. The scores sit behind a dropdown on each suggestion; a tired parent never has to read them.
Cost: a strict must can come back with nobody confirmed, so Florence has to offer to ask the offices.

## 8. Florence starts, Dana steers
Once Dana has said where she moved from and who her child saw, Florence looks that doctor up and offers the next step instead of waiting to be asked. Bigger things (the checklist) are built only when she says yes.
Cost: the lookup only works for doctors in the directory, so Florence has to say when she found nothing.

## 9. Texts are lists she can answer with a number
Short numbered blocks with space between them, three options at most, details on a linked page. A bare "2" is a full reply.
Cost: less shown in the thread; the caveats past the first one are a tap away.

## 10. The model reads; it writes only when Dana asks, and is checked
One model call per turn to classify and extract, with every fact quoted from her words. What Florence says, and the first draft to an office, are templates built from stored facts. The one exception: if Dana says how the draft should read ("send it as though I wrote it"), the model rewords it. The new version is thrown away if any fact from the old one is missing or a new number appears, and it still needs her yes.
Cost: the check catches dropped facts and new numbers, not an invented sentence without one. Her reading it before saying yes is the last line.
