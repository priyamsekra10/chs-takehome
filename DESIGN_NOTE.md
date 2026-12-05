# Part B design note: two features to build next

Both keep the triage tool's rule: code works out every number, the AI explains from a card of facts, code checks the AI's text, a person approves.

## (a) An estimate instead of a held bill

Plain, tested code makes the number:

1. Start from the unit's own recent nights, or the same month last year once we have it.
2. Scale it by how similar flats in the building moved on those nights. This picks up weather and plant problems. Use outdoor temperature when a whole building is missing.
3. If only the energy count failed, use the water count x the unit's usual kWh per m3.
4. Give a range, found by hiding known readings each month and estimating them.

**On the sample.** Flat E-302 has four unread nights. The nine before average 27.2 kWh, so four nights is 108.9 kWh, AED 54.47 (range 51 to 58). Hiding four known nights on 55 meters with ordinary readings, step 1 was within 10% on 52. On Block D's 20 warm-water meters it was about 48% too high, about 5% after step 2.

- **Stored:** raw readings, the flag, inputs, method version, estimate, range, approver, text sent. The same number can be made again.
- **Resident sees:** "E" on the bill, the nights, why, how, and that the next reading corrects it.
- **Approves:** the billing team. All at first, later only large, repeated or uncertain ones.
- **Real reading arrives:** the running total gives the true use, so code bills the difference. If the meter never counted, the estimate is final, with a named sign-off. Each correction is logged, estimate against actual: our evidence in a dispute.

**The AI never makes the number.** It drafts the resident's letter and dispute replies from the stored record, and reads technician notes ("meter swapped") to suggest which step applies.

## (b) A monthly efficiency report per building

1. Code finds each unit's and building's monthly temperature difference: kWh / (1.163 x m3).
2. Code drops faulty meters: 10 of the sample's 20 stuck-valve flags have a sensor fault too.
3. Code sorts the pattern (single units: valve; most of a building with warm supply: plant, as in Block D) and works out the extra water pumped for no cooling.
4. The AI picks a fix from a fixed list, names the facts it used or says "cannot tell", and writes the report. Code checks the numbers. An engineer signs.

**Savings in AED, without overclaiming.** Extra water x the plant's measured pump kWh per m3 x electricity price: a range, with assumptions, marked "estimated" until measured after the fix. Chiller savings only from the plant's own kWh, before against after the fix, weather taken out. On 26 Nov ten stuck-valve units (six in Block C) passed 43 m3 of water for 12.8 kWh of cooling (normal: about 100). By my rough pump figures that is AED 1 to 3 a night: a small pump saving.

## Questions before building

1. Does Dubai's cooling rule RD06 apply to us? It allows estimates from the same month last year, for two bills at most (clause 7d), marked "E". If so, that method sets the bill and ours is the check.
2. How far back may a bill be corrected, and is a correction capped? RD06 does not say.
3. Who pays the plant's electricity? Dubai's tariff rule RD10 names a building penalty for low temperature difference: is one in our contract?
4. What plant, pump, main-meter and weather data exists (the pack has none), how far back?
