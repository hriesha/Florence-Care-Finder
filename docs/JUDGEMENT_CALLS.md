# Judgement calls

Every place where the brief didn't give an answer and one had to be picked. Kept as a running list during the build, grouped here. Each is a default that could reasonably be different; the ones under "Changed after trying it" are where the first answer was wrong.

## Changed after trying it

These came from using the app by hand or from the evals, not from planning.

| What happened | What it does now |
|---|---|
| The first reply explained the ranking weights. Too much for a tired parent. | Suggestions first, one short question after. Weights and scores only if she asks, or behind a dropdown on the options page. |
| A hard requirement only counted if she used strong words. | Any firm wording is a must ("only ones taking new patients"). Soft wording ("closer would be nice") just counts for more. |
| "Change it" got the same draft and the same question again. | Florence makes one shorter version on its own. If that's still wrong it asks "what would you change?". |
| The welcome said "text me whenever". | Florence looks up the old doctor and asks what to start with: find a specialist like them, or make a starter checklist. |
| "Take appointment" with options on screen got "What are you looking for?". | Florence lists the options again and asks which one. Any unclear text while options are showing points back at them. |
| Texts were wordy and crowded. | Numbered lists, a blank line between blocks, three options with two short lines each, every line under 60 characters. A bare number is a valid reply. |
| Small talk while a draft waited got "Anytime" and the draft was forgotten (found by the evals). | Anything that isn't a yes or an edit gets "the draft is still waiting". |
| Texts that changed two things at once lost one of them (found with the real model). | The model returns one change per phrase and the code merges them into what she'd already said. |
| A misspelled plan name was "corrected" by guesswork. | The model is shown the plan names in the directory. If hers isn't clearly one of them, her spelling is kept. |
| "zip is 9815" got a generic reply. | A value that can't be right isn't stored or repaired. Florence asks for it again. |
| The office said "by Friday" and Florence planned to check in on Monday. | The check-in moves to that afternoon, and Florence names the next best office Dana can call meanwhile. |
| "Send it as though I wrote it" got a shorter version still signed by the assistant. | The model rewords the draft in her voice, first person, signed with her name, not shorter unless asked. Kept only if every fact survived and no new number appeared. |

## Matching

- Weights out of 100: condition 30, insurance 30, taking new patients 15, wait 10, distance 10, parent notes 5.
- Bands inside a criterion: wait of 14 / 30 / 60 / 90 days, distance of 3 / 8 / 15 / 30 miles.
- Unknown earns 0.4 of a criterion's points. It is never treated as a yes or a no.
- Stale means last verified over 365 days ago. A stale yes earns about two thirds; a stale no earns a little.
- An office that lists no plans is unknown, not a no.
- A provider that doesn't take the plan is ranked low, not removed, unless insurance is a must.
- "Matters more" doubles a weight, "less" halves it, "doesn't matter" zeroes it, then everything is rescaled to 100.
- A must removes a provider only on a fresh no. Unknown or stale stays, marked "can't confirm".
- A must on wait with no number, or on distance or parent notes, is downgraded to "counts more".
- Waits are whole days, so "within 24 hours" means 1 day.
- Ties go to the provider we know more about.
- Condition fit is a plain text match between a provider's listed focus and the diagnosis.
- Distance is straight-line miles from a fixed table of zip centres.
- Anything over 60 miles from the family's zip is never offered, even if she says distance doesn't matter.
- Overlap with the old doctor is shown ("Same focus as Emberwillow: 1, 2, 3.") but does not change the order.

## Conversation

- Texts sent within 4 seconds of each other are read as one turn and get one reply.
- If the family has one child, a request is assumed to be about that child.
- With no specialty named and no old doctor on file, Florence asks one question. With an old doctor on file, it starts with that specialty and says so.
- A new fact during a search (new zip, new plan) re-ranks the list without being asked.
- "Is that a must?" is only asked when ranking is all she wrote. A new search never waits on it.
- A different specialty while a search is open starts a new request.
- A number is read against Florence's last numbered list. After an options list, it always means that option.
- "Yes" after a request has already gone out is an acknowledgement. It sends nothing.

## Reading her texts (model)

- One model call per turn, Claude Opus 5.5 at low effort, with a fallback model if a safety filter declines.
- The model classifies and extracts. It never writes what Florence says. It rewords an office draft only when Dana says how it should read, and the result is checked against the draft it came from.
- Every extracted fact must quote her words. If the quote isn't in the text, the fact is dropped.
- "Takes our insurance" is a must. So is "someone who actually knows CP kids", which is a strong reading of a casual phrase.
- "Ideally", "would be good", "would be nice" count for more, not as musts.
- "Looks good 👍" is a yes to send.

## Drafts and follow-ups

- The request to an office is a fixed template built from facts on file. A missing fact is left out, not guessed.
- An edit is her own words added as "Note from Dana". Florence doesn't rewrite the draft.
- By default Florence signs as an assistant writing on Dana's behalf. If Dana asks, the email goes in her own voice and name; a follow-up is signed the same way the request was.
- An instruction about how a draft reads (voice, tone, length) is a rewrite; words to add are still added as her own note. A rewording that fails the check is discarded rather than retried.
- The old doctor is named only in a request to the same kind of specialist.
- Check-in with Dana is 3 days after sending at 10:00 her time. Weekends roll to Monday.
- No check-in between 21:00 and 08:00. It moves to when quiet hours end.
- If Dana says when the office promised to get back, the check-in moves to 4pm on that day (a weekend day rolls to Monday; a time already gone becomes the next working morning), replacing the three-day one. Florence also names the next best option on its list with a phone number, and contacts nobody. No day given gets one question. After the one follow-up has gone, a promised day changes nothing.
- One follow-up email per request, ever. After that Florence only reports what the office says.
- "Not now" sets the request aside and cancels pending check-ins.
- An office "no" puts the request back to the options and offers the next one.
- A follow-up that was claimed but never sent is retried after 5 minutes.

## Research and checklist

- "Research" on the old doctor is a lookup in the provider directory. No web search, no model call. If they aren't found, Florence says so.
- The checklist is built only when she asks for it.
- Other specialties on the checklist come from a small fixed table (cerebral palsy: neurology, physical therapy, orthotics) and are labelled "common with this diagnosis, not something you told me".
- The checklist is a page with live progress, not a file to download.
- "Ask the old office for records" is listed with their contact details. Florence can't send that request yet and says so.

## Seed and evals

- Dana's profile comes from two seeded sign-up texts, so every fact has a source like any other.
- The seed is fixed to one date (2026-12-10) so "stale" means the same thing on every run.
- Over half the providers have "taking new patients" unknown. That's how the random seed fell; it was left in because it makes the unknown handling visible.
- Evals use the real model and check hard outcomes only: request state, what's in the outbox, facts on file, phrases in the reply. Nothing is graded by a model.
- A full eval run is 24 scenarios, about 62 model calls and $1.22. The last run passed 24 of 24.

## Demo

- Office replies and the passing of days are buttons in a "Demo controls" panel, labelled as not part of the product.
- "Start over" wipes the thread back to sign-up and needs a second click, so a stray click can't wipe a demo.
- The walkthrough video is a screen recording of the live app, with slower stretches sped up.
