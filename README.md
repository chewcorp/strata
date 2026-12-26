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

## Set up a project

Run this in the project folder:

```sh
strata init
```

It adds the episodic, empirical and gold bundles and their profiles to
`okf-core.toml`, creating the file if needed, and creates the missing bundle
folders. Settings already in the file are kept, and a second run changes
nothing. It stops without writing if an existing `episodic`, `empirical` or
`gold` bundle has a profile or folder strata can't use, or if another bundle
already uses a folder it would add. Use `--config` for a file elsewhere. The
gold profile requires no extra fields, because gold comes from upstream. No hook
configs are written.

## Layout

The intended project layout is `fixtures/okf-core.toml`. Episodic and empirical are separate directories. `strata correct` writes `{key}/{source-id}.md` in the episodic directory. Each occurrence is its own file. The count for a key is the number of those files. A second call with the same key and a new source adds a file; the same source again changes nothing. `strata correct`, `strata analyze` and the MCP adapter still report one correction per key, with that count and every source. A leftover `{key}.md` from the previous layout is still read, and the next new source for that key splits it into occurrence files. A source id of `index` or `log`, in any case, is refused before anything is written. When files for one key differ, the reported text is the occurrence with the earliest `generated.at`, then the smallest source id. An unreadable file fails the read and names the path. `--trigger explicit` and `--trigger hook` write. `--trigger writable` writes nothing and prints a refusal. Other layouts are not supported.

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

## Curate repeated corrections

`strata curate` copies each correction whose count is 2 or more, and that no
empirical note already cites, into a note for you to review:

```sh
strata curate --config okf-core.toml --out proposal
```

Strata has no model, so it writes no wording of its own: the note holds the text as
it was recorded, and any rewording is up to you or your agent. It counts repeats
by key, so the same correction under two keys is counted separately.

It writes `proposal/{key}.md` and never writes to the live bundles. Copy the
notes into the empirical bundle in a pull request; merging it is the approval.
If the empirical bundle already has a file with that name, the proposal gets a
`-correction` suffix. `--out` must be new or empty, and outside the
episodic, empirical and gold bundles.

Each note copies the reported text, sources and stamps. Each copied source also
gets `occurrence: episodic/{key}/{source-id}`, and one more source is added with
`resource: episodic/{key}`. Keep that source and every `occurrence` when you edit
or merge notes: the next run uses them to skip a promoted correction and to report
it as `repeated after promotion` once it has an occurrence the note doesn't list. Leave a promoted correction in episodic as it is, because `strata correct`
refuses a repeat of a superseded one. A proposal you turn down is proposed again
on the next run. Scheduling the run and opening the pull request are up to you.

## Corrections MCP (local synthetic fixture)

With Go 1.25+, install Strata and the `okf` CLI in an active Python environment.
Start a local Streamable HTTP server against the checked-in synthetic fixture:

```sh
cd mcp
go run . -store ../fixtures/okf-core.toml -config testdata/policy.json
```

Connect an MCP client to `http://127.0.0.1:8080/mcp` with an
`Authorization: Bearer …` header using a fixture token from the policy.
Both seats can call `corrections_list` (no arguments) and `corrections_get`
(`key`). Only a writer can call `corrections_record` (`key`, `source_id`).
The server policy binds each approved source to its correction text, resource,
and human verifier; the authenticated seat is recorded separately as invocation
audit in the optional episodic `invocations` field. Retrying the same key and
source changes nothing. A distinct source adds a file and increments the count
without replacing the original text. List and get still return one correction
per key.

Use a copy of `fixtures/` if you don't want writes in the checkout. Run
`go test ./...` from `mcp/` with `python3`, `strata`, and `okf` on `PATH`.
Use one server and no other writers to the store. This setup is for synthetic
fixtures only; review hosted integration separately before using real data.
