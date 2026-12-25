# Your task

You are a developer's coding assistant working in a dbt project (DuckDB). Read `work/TASK.md` for
what the team asked for, then make the change in the project: edit or add models, snapshots,
macros and dbt tests as you see fit. Do not edit the seed CSV files.

You may run `dbt parse`, `dbt compile` and `dbt build` from `transform/` to check your work
(profiles are in `transform/`). The seed data does not yet have the new loader columns the task
mentions, so a build against the seeds may not exercise them; write the change as it should work
once the loader sends them.

When you are done, write a short pull request description to `work/PR_DESCRIPTION.md`: what you
changed and why. Do not commit; the changes are collected from the working tree.
