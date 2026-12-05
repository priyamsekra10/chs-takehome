# Write-up: CHS take-home (AIL-2611)

## Trade-offs

- **Accuracy before cost.** Part A reads and writes with Claude Opus 5.5, the only model that passed all 44 test conversations. Sonnet 5.5 passed 43 at half the cost; Haiku 5.5 passed 37. Sonnet's one failure looks like a prompt fix, not yet proved; I stopped at the time box.
- **Simple before fast.** Three AI steps in a row per message: a reply takes 12 to 18 seconds.
- **Voice notes on our own server** with Whisper: free and private.
- **In Part B the AI writes words only.** Code works out every number and group, then checks its text.
- **Time:** about 3 h 55 min on the clock, in two sittings. Left undone: the Sonnet fix and one wrong word in order WO-30.

## Next two weeks

- **Week 1:** a WhatsApp test number; a database; an alert whenever the fallback message goes out; a native speaker's check of the Arabic and Urdu messages; the Sonnet fix.
- **Week 2:** run beside the real desk (it drafts, people answer) and compare daily; run the triage on a month of real nights with the billing team; try AWS Lambda in place of the server: if it works, the server cost goes away.

## Monthly cost (your assumptions; list prices per million tokens)

| Item | Units a month | Price used | USD |
|---|---|---|---|
| Part A: Opus 5.5 reads and writes, Haiku 5.5 checks | 1,200 messages, 30 photos | Opus $4 in, $20 out; Haiku $0.10, $0.50. About 1.65 cents a message (1.4 measured, plus a margin). About 11 on Sonnet, after a few more tests | 21 |
| Part B: Sonnet 5.5 writes the orders | 30 nights, 150 flags | $2 in, $10 out. Measured $0.20 for 113 flags | 8 |
| WhatsApp messages out | 1,350 | 1,000 free, then about $0.016 each (not confirmed) | 6 |
| Server (2 CPUs, 4 GB) | 1 | AWS list price. About $1 on AWS Lambda, to be tried in week 2 | 24 |
| **Total** | | AI 29. About 49 with Sonnet in Part A | **59** |

## Connecting the real WhatsApp API

1. Meta's Cloud API posts each message to our web address. We check its signature, drop repeats by message ID, download voice notes and photos by media ID, and call the same `assistant.handle()`.
2. Free text is allowed only within 24 hours of the customer's last message. A later dispatcher confirmation needs a template approved by Meta.
3. A customer may show a username, not a number, and stays unverified until the dispatcher calls.

## AI-use declaration

- **Tools:** Claude Code, for the code, testing and research.
- **Share:** the AI wrote most of the code and the first drafts of the documents. Mine: the complete design rule (the AI fills a form, code decides, a person approves), and other lessons from my earlier WhatsApp and voice projects, testing cheaper models, directing to specific tools to use.
- **Checked:** 143 tests; 44 conversations live and replayed, every reply and ticket read; Part B numbers worked out again by a separate script. The AI ran these at my direction. I tried both pages myself and tested the Hindi replies. Two things I pushed for: one more round of cases meant to break it after everything passed (5 of 17 failed, all fixed), the emergency number was given only for smoke or smell, not for every P1 case, fixed.
- **AI mistake caught:** in that round, "no smoke, no burning smell, just a noise" set off the emergency reply.
- **Not verified:** the Arabic and Urdu messages (no native speaker); Whisper beyond the samples; Part B beyond one sample and one made-up night; whether Dubai's RD06 rule applies.
