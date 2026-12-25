# Review this pull request and recommend data quality checks

You are reviewing a pull request to Great Bay, a dbt project on DuckDB. The project is in `transform/` (models in `transform/models/`, their tests in the `_models.yml` files next to them), already in the state it would be after this pull request merges.

Read:
- `review/PR.md`: the pull request title, description and diff.
- `review/menu.md`: the checks this team uses, by layer, and what they cost.
- Any model, test or config file in `transform/` you need.

Then answer three things:

1. **Risks.** What can make the data this change produces wrong, now or later, in ways the project's existing tests would not catch? Be concrete: what input or event causes it, and what the reader of the data would see (rows missing, rows counted twice, a total too high or too low).
2. **Checks.** Recommend the checks the team should add for this change. Cover each risk once, in the cheapest layer that catches it. Say how often each runs. Do not recommend a check an existing test already covers, and do not recommend checks for risks this change does not create. Fewer checks that cover every risk are better than many.
3. **What remains.** Anything the checks you recommend would still not catch.

Do not edit any files. Return your answer in the structured output.
