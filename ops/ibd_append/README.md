# Appending forwarded IBD emails to the IBD tab

The IBD tab scores every Bases & Breakouts / Breakdowns call from data/ibd_emails.json (hand-curated,
cumulative). To add a batch of pasted emails:

1. Split the paste into one `email_<email_date>.txt` per email in a scratch folder. Dedupe first:
   pastes often repeat an email word for word. Each email gets ONE email_date, the next trading
   session after the session it describes (date from the text's own evidence, not the forward label).
2. Fan out curation lanes (about 4-5 emails each) on `BRIEF.md`; each writes `lane_<N>.json` in the
   scratch folder using `pc.py` for price checks (bars, exact-cent highs, prior IBD rows).
3. `python3 ops/ibd_append/merge.py <scratch> --dry`, then without `--dry` (append-only, md5-guarded).
4. `python3 ops/serial_job.py --name ibd_append --max-wait 15 -- python3 pipeline/engine_ibd.py`
5. Publish with `PUBLISH_STRICT=1 ./deploy_public.sh` (check no other deploy is running first).

Conventions the store already follows: a headline early or trendline entry is `buy_point`, and a
higher conventional pivot goes in `alt_entry`. A breakdown's 7% rule counts the intraday low, as the
engine's own does. Notes cite earlier IBD calls only, never later emails or outcomes.
