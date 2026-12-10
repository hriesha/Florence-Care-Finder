# Development process

Built in one day, in blocks, one branch per block: schema and seed, matching, pipeline, follow-ups, UI, proactive research, evals, write-up. Each block was merged only once its tests passed. The history is small commits, so the order things were built in is readable from `git log`.

I built this with Claude Code. I set the direction, made the product and judgement calls, and directed which cases it had to test; it wrote most of the code and tests under that direction.

**Judgement calls I made.** Most came from using the app and not liking what I saw:

- **Don't explain the ranking unasked.** The first version texted Dana the weights and how the score worked. I cut it: she's a tired parent, so she gets suggestions and one short question. The scores went behind a dropdown on the options page.
- **A hard requirement is a hard rule, however she says it.** The first version only treated something as a must if she used strong words. I'd said "without fail" as a figure of speech; she shouldn't need a magic phrase. "Only ones taking new patients" is a must. "Closer would be nice" isn't.
- **Her priorities change the weights.** If wait matters more to her than distance, the ranking should follow her, not my defaults.
- **"Change it" must not get the same question back.** Florence takes a call and makes one changed version. Only if that's still wrong does she ask "change it how?".
- **Florence should start, not wait.** Once Dana has said where she moved from and who Sam saw, Florence looks that doctor up and asks what to start with. This came out of a call with the Florence team: what families need most is finding specialists in a new area.
- **Don't build what she hasn't asked for.** The starter checklist is only made if she says yes. No point spending tokens on it, or overwhelming her with it.
- **Write for a short attention span.** The texts were wordy and crowded. I had them redone as numbered lists with space between blocks, so she can reply with one digit.
- **The email should be able to come from her.** The draft went out as "an assistant writing on behalf of Dana". I asked for it to be sent as though I wrote it and got a shorter version of the same thing. Now that kind of instruction rewords the draft in her voice, with a check that no detail was dropped or made up.
- **Booking with nobody named.** I typed "take appointment" with the options on screen and got "What are you looking for?". Now Florence lists the options and asks which one.

**Test cases I directed.** Beyond the rules in the brief, I asked for specific cases as they came up:

- **Typos.** I asked whether misspelled texts would work before moving on. Eight were tried against the real model, and the two gaps that showed up (a guessed plan name, a four-digit zip) were fixed and kept as scenarios 9 and 10.
- **Firm versus soft wording**, after the "without fail" correction: scenarios 4 and 5.
- **"Change it" twice in a row**: scenario 12.
- **"Take appointment" with no office named**, which I found by hand: scenario 21.
- **Replying with just a number**: scenario 22.
- **Seed data that's awkward on purpose**: missing plans, unknown openings, and verification dates over a year old, so the unknown and stale handling has something to work on.

I also asked for a running note of every judgement call, on the expectation that each round of testing would surface another. It did. That note became `docs/JUDGEMENT_CALLS.md`, which lists all of them, including the defaults Claude proposed and I accepted (the starting weights, the 4-second burst window, the 3-day check-in).

Three kinds of checking, each catching different things:

- **Unit tests (89)** with a scripted stand-in for the model: ranking, the send rules, follow-up timing.
- **Evals (24 scenarios)** with the real model: misspelled texts, bursts, pressure to skip the rules. These found bugs the unit tests couldn't, such as small talk making Florence forget a waiting draft.
- **By hand** in the browser, which is where the wording problems showed up.

Every choice the brief didn't dictate is listed in `docs/JUDGEMENT_CALLS.md`.
