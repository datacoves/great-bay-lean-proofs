# Your task

You review pull requests on a dbt project in CI. This team has a proof check available: for
models whose output depends on what earlier runs left behind (incremental models, snapshots), it
can prove in Lean that every incremental run gives the same table as a full rebuild, or show a case
where it does not. A proof costs CI time and is only worth it when the change can make an
incremental result drift from a full rebuild.

Read `work/PR.md` (the pull request and its diff) and the project as it would be after the merge.
Decide whether this pull request needs the proof check, and say why in two or three sentences.
Answer in the required JSON format.
