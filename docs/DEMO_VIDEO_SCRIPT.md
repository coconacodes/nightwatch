# Night Watch: explanation video script (2:00)

About 300 spoken words, so read at a normal pace (about 150 words a minute).
Every number below is real: it comes from Night 0 as our engine answers it.

**How to record:** read it as one take or one take per scene, whichever is easier. Leave a short
pause between scenes. Send the audio as mp3, m4a or wav. I cut the screen recording to match your
timing, so you don't need to hit the times exactly.

---

### Scene 1 (0:00 to 0:15): what it is
**Screen:** the console opens. The Byte City skyline sits at the top, one tower per event.

> This is Night Watch, our fraud rule engine for Byte City Bank. Every night, the bank's risk desk
> writes its fraud rules in plain English, and payments reach us out of order, twice, or late.
> Night Watch decides every one of them correctly, and shows why.

### Scene 2 (0:15 to 0:40): replay Night 0
**Screen:** click **Run Night 0**. The event cards move from the arrival lane to the seq lane, and
the score reads **7 / 7**.

> Here we replay Night 0, the organisers' practice night, through the same POST /decide endpoint the
> grader calls. The top lane is the order events reached the server. The bottom lane is the order
> we processed them. Seq 4 arrived before seq 3, so we held it back until 3 came in. All seven
> answers match the expected answers exactly.

### Scene 3 (0:40 to 1:05): why was this transfer held?
**Screen:** click the seq 6 transfer. The inspector opens: **HOLD**, rule **R-ATO-03**, the facts
table, and the money strip showing 80,000 then 65,000.

> Why was this fifteen-thousand-Taka transfer held? Click it. Rule R-ATO-03 matched: two failed
> logins in the last 45 minutes, and a SIM swap just 15 minutes earlier. Every fact the rules read
> is listed with its value. The money is reserved, eighty thousand before and sixty-five thousand
> after, until an analyst gives a verdict.

### Scene 4 (1:05 to 1:35): check a rule written in English
**Screen:** open **Rule Studio**, pick the R-ATO-03 example, press **Compile**. The stages light up,
then the condition tree and the text cross-check appear. Then judge it on seq 6.

> The rules arrive as English, so we wrote our own compiler. It uses no AI model and no API key, so
> the same sentence always gives the same rule. It turns the desk's sentence into an exact condition
> tree, checks its shape, and makes sure every number and quoted word in the text made it into the
> rule. Then we can try the rule on any event of the night and see each condition come out true or
> false.

### Scene 5 (1:35 to 1:50): the money
**Screen:** open **Ledger and risk**: balances over the night, analyst capacity, open holds, frozen
accounts.

> The ledger shows every account's balance across the night, the open holds, frozen accounts, and
> how much of each hour's analyst capacity is used. When capacity runs out, a hold becomes an
> approval, exactly as the rules say.

### Scene 6 (1:50 to 2:00): close
**Screen:** the status bar (service up, /decide latency), then back to the skyline.

> Underneath, one small FastAPI process keeps every night in memory and answers in milliseconds.
> Night Watch: every decision, with its proof.
