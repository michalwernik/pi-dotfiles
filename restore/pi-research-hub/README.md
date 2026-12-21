# Pi Research Hub (preview)

Try without installing: from this directory run `pi -e "$PWD"`, then ask:

```
/skill:research-hub Compare Pi session search tools using only GitHub and Reddit.
/skill:research-hub Find discussions about Pi extensions on Discord only.
```

Pi chooses sources from natural language. The Python helper accepts an explicit selection, searches GitHub's public API (repositories or `--issues`), and emits scoped search tasks for Pi to execute. The helper is not a standalone web crawler. Filtering and evidence review by the model are instructions, not network access controls.

Requires Python 3.10+ and Pi with bash. For web, Reddit and Discord, provide a `web_search` tool accepting `query`, `count` and optional `site`. `web_fetch` is optional for verifying links. Queries go to the corresponding public service or your configured search provider, which may charge for use. No social login or new keys are handled here. Only public indexed discussions are discoverable; threads and dates may be incomplete.

Run offline tests: `python3 -B -m unittest -v`.
