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
gold profile requires no extra fields, because gold comes from upstream. No hooks
or schedules are written.

It then lists the settings the project still has to choose, and leaves them unset.
They are whether a correction needs a named verifier, and whether an empirical
note does. Choose by adding `verified` to `required_frontmatter` or
`optional_frontmatter` under `[profiles.episodic]` and `[profiles.empirical]`.
Every run lists what is still unset.

## Layout

The intended project layout is `fixtures/okf-core.toml`. Episodic and empirical are separate directories. `strata correct` writes `{key}/{source-id}.md` in the episodic directory. Each occurrence is its own file, with the title, description, statement and verifier it was recorded with. The count for a key is the number of those files. A second call with the same key and a new source adds a file; the same source again changes nothing. `strata correct` and the MCP adapter still report one correction per key, with that count and every source. A leftover `{key}.md` from the previous layout is still read, and the next new source for that key splits it into occurrence files. A source id of `index` or `log`, in any case, is refused before anything is written. When files for one key differ, the reported text and verifier are those of the occurrence with the earliest `generated.at`, then the smallest source id. An unreadable file fails the read and names the path. `--trigger explicit` and `--trigger hook` write. `--trigger writable` writes nothing and prints a refusal. Other layouts are not supported.

The project decides whether a correction needs a named person as verifier. List `verified` under `[profiles.episodic]` in `okf-core.toml`: in `required_frontmatter` if it is needed, or in `optional_frontmatter` if it isn't. `okf validate` reads the same lists. There is no default: if `verified` is in neither, `strata correct` stops and writes nothing. A verifier that is given is always recorded, and a correction without one has no `verified` field.

```sh
pip install -e .
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/rc1-repeat.jsonl
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/m3-issue-body.jsonl
```

## List corrections and copy them into notes

`strata curate` lists every correction and writes nothing:

```sh
strata curate --config okf-core.toml
```

Each line has the key, its count and the empirical note that cites it, if there is
one. `new since note` is how many occurrences the citing notes don't list.
Strata has no model. It counts by key, so the same correction under two keys is
counted separately, and whether a repeat needs a note, a check or nothing is the
project's decision.

To copy corrections into notes, name them, or give the count to copy from:

```sh
strata curate --config okf-core.toml --out copies --key check-the-label
strata curate --config okf-core.toml --out copies --from-count 3
```

This writes `copies/{key}.md`, whether or not a note already cites the key.
If the empirical bundle has a file with that name, the copy gets a `-correction`
suffix. `--out` must be new or empty, and outside the episodic, empirical and
gold bundles. Adding a copy to the empirical bundle is up to the project.

A copy holds each occurrence's statement, title, description and source as
recorded. It has no `verified` stamp, because that stamp is about the correction
and not the note. List `verified` in `optional_frontmatter` under
`[profiles.empirical]`, as the fixture config does, if notes may go without one.

A note cites a correction with a source whose `resource` is `episodic/{key}`.
A copy has that source, and an `occurrence: episodic/{key}/{source-id}` on each
of the others. Keep both when you edit or merge copies. A note counts
while its `status` is `draft` or `stable` and `superseded_by` is empty. In a note written by hand,
source ids without `occurrence` are matched by id, and citing one occurrence's
file doesn't count as citing the correction. Leave a correction that has a note
as it is in episodic, because `strata correct` refuses a repeat of a superseded one.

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
and human verifier if it has one; the authenticated seat is recorded separately as invocation
audit in the optional episodic `invocations` field. Retrying the same key and
source changes nothing. A distinct source adds a file and increments the count
without replacing the original text. List and get still return one correction
per key.

Use a copy of `fixtures/` if you don't want writes in the checkout. Run
`go test ./...` from `mcp/` with `python3`, `strata`, and `okf` on `PATH`.
Use one server and no other writers to the store. This setup is for synthetic
fixtures only; review hosted integration separately before using real data.
