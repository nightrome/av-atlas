# Independent reproductions (idea, not planned work)

reproducedpapers.org collects reproductions of machine learning papers, mostly written by students.
Each reproduction says which aspects it covers (re-implemented from scratch, existing code evaluated,
other hyperparameters, new data, an ablation) and whether it succeeded, partly succeeded or failed.
Nobody reviews them; the label is whatever the author reports. At the time of the original paper it took
a course group several weeks per paper.

A leaderboard row could carry a reproduction status next to the reported score, for example none,
author-claimed, independently reproduced, failed. If we ever run reproductions ourselves with a language
model agent on our own token budget, this is what it would mean:

## What it adds

- A second number on the validation split under a written protocol, with the run log and configuration as
  evidence.
- An early flag when a published number does not reproduce.
- A reason to trust or distrust a row that is better than "two sites agree", because the sites usually
  copy the same paper.

## What it costs

- Compute is the expensive part, not tokens. AV models need GPUs for days, plus datasets that are
  licence-gated (nuScenes, Waymo, KITTI). The iv-slurm cluster is the natural place to run them.
- Each paper needs its own environment, often with broken or missing code. Many attempts will fail for
  reasons that say nothing about the paper.
- The test set is only reachable through the organisers' server and its submission limits, so reproductions
  would be on validation.

## Risks

- An agent that knows the published number can drift towards it. The protocol has to fix the number of
  runs, the seeds and what may be tuned before the run starts.
- Silent deviations (frames, pretraining, external data) would look like reproductions. The comparability
  fields on the leaderboard should be filled from the run, not from the paper.
- A failed run must not read as "the paper is wrong". Status wording should say what was tried.
- Checkpoints and data may not be redistributable. Publish configs, logs and metrics, not weights.

## Where it would sit

Another source next to the official leaderboard and the paper tables, with its own badge and the same
disagreement flag. It should never replace official server results.
