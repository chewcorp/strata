# strata
strata: layered agent memory on okf-core (library and CLI, harness-agnostic)

Episodic and empirical profiles are `[profiles.episodic]` and `[profiles.empirical]` in `fixtures/okf-core.toml`. `okf` is the [chewcorp/okf-core](https://github.com/chewcorp/okf-core) 0.6.0 CLI. Install that release wheel by URL so the artifact is the chewcorp build. Dependencies still come from PyPI; PyPI is not asked for a package named `okf-core`:

```sh
pip install "https://github.com/chewcorp/okf-core/releases/download/v0.6.0/okf_core-0.6.0-py3-none-any.whl#sha256=e219360611d143f3aae7efaeff7713f1fb95ce1f4e462e5689959758dc411fde"
```

Validate each fixture bundle:

```sh
okf validate --config fixtures/okf-core.toml --bundle episodic
okf validate --config fixtures/okf-core.toml --bundle empirical
```

The intended project layout is `fixtures/okf-core.toml`. Episodic and empirical are separate directories. `strata correct` writes `{key}.md` in the episodic directory. A second call with the same key raises `count` and appends a source. `--trigger explicit` and `--trigger hook` write. `--trigger writable` writes nothing and prints a refusal. Other layouts are not supported.

```sh
pip install -e .
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/rc1-repeat.jsonl
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/m3-issue-body.jsonl
```

Run `analyze` on a finished, trusted Claude Code JSONL transcript (usually
`~/.claude/projects/<project>/<session>.jsonl`):

```sh
strata analyze /path/to/session.jsonl --config okf-core.toml --verified-by human:you
```

Start any prompt line with `remember:` or `remember that` and put the correction
on that same line. The pass records the person's marked corrections in episodic
only, adds a source for each occurrence, and leaves existing sources unchanged
on rerun. Marked tool output reports a refusal without writing. The Python
`strata.analyze` function accepts reader-supplied `TranscriptText` records;
the bundled reader supports Claude Code only.
