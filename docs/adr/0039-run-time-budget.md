# 0039: A weekly run has a time budget, carries unfinished work over and never loses what it did

- Status: accepted
- Date: 2026-12-21

## Context

The first real Hugging Face Job ran for more than four hours on one week of news. Two things made that risky:

- The job pushed to the datasets only after the whole pipeline had finished. A job stopped at its timeout (6 h)
  or failing in a late step lost everything, the downloads and model answers included.
- The slow steps wait on the language model, not the CPU: triage sent its title batches one at a time, and each
  article's extraction can wait up to three times 180 s when the model router is slow or rate-limited. Nothing
  was logged while they ran.

## Decision

1. **A deadline.** `scripts/hf-job.sh` sets `CYBERKG_DEADLINE` to 20 minutes before the job's timeout
   (`CYBERKG_TIMEOUT_MIN`, default 360). Fetching and extraction stop starting new work 90 minutes before the
   deadline (config `reserve_minutes`), so loading, rules, checks, publishing and logos still fit; logo lookups stop
   10 minutes before it.
2. **Carry-over.** Candidates not fetched and articles not extracted are written to `raw/pending/`, kept in the
   private dataset, and taken over by the next run, which removes them from the dataset when it pushes.
3. **Nothing lost on failure.** If the pipeline fails, the job still pushes the work folder to the private
   dataset (nothing to the public one, and the Space is not restarted), so a rerun starts from the cached
   downloads and the extractions already made.
4. **Faster and visible.** Triage sends 8 batches at a time. Fetch, triage and extraction log their progress with
   an estimate of the time left.

## Consequences

- A week with more articles than the budget allows is finished over the following runs; the run report says how
  many were left (`left for the next run`) and how many came from earlier runs.
- A run that hits the hard timeout anyway (the deadline should prevent it) still loses its work; set
  `CYBERKG_TIMEOUT_MIN` to match `--timeout`.
