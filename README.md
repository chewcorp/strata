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
The order and size limit of `strata recall` are also listed; they go in
`strata.toml`, described under [Print current memory](#print-current-memory).
Every run lists what is still unset.

## Layout

The intended project layout is `fixtures/okf-core.toml`. Episodic and empirical are separate directories. `strata correct` writes `{key}/{source-id}.md` in the episodic directory. Each occurrence is its own file, with the title, description, statement and verifier it was recorded with. The count for a key is the number of those files. A second call with the same key and a new source adds a file. `strata correct` and the MCP adapter still report one correction per key, with that count and every source. A leftover `{key}.md` from the previous layout is still read, and the next new source for that key splits it into occurrence files. A source id of `index` or `log`, in any case, is refused before anything is written. When files for one key differ, the reported text and verifier are those of the occurrence with the earliest `generated.at`, then the smallest source id. An unreadable file fails the read and names the path. `--trigger explicit` and `--trigger hook` write. `--trigger writable` writes nothing and prints a refusal. Other layouts are not supported.

The project decides whether a correction needs a named person as verifier. List `verified` under `[profiles.episodic]` in `okf-core.toml`: in `required_frontmatter` if it is needed, or in `optional_frontmatter` if it isn't. `okf validate` reads the same lists. There is no default: if `verified` is in neither, `strata correct` stops and writes nothing. A verifier that is given is always recorded, and a correction without one has no `verified` field.

```sh
pip install -e .
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/rc1-repeat.jsonl
strata correct --config fixtures/okf-core.toml --replay fixtures/transcripts/m3-issue-body.jsonl
```

### Record evidence with a correction

Keep the caller's interpretation in `--statement`. The same occurrence file
stores the evidence under its source in the YAML frontmatter. Choose one form.

* Use `--evidence-excerpt` for up to 4,096 characters of source text, including
  line breaks. Strata rejects longer excerpts without truncating them.
* Supply both `--evidence-ref` and `--evidence-version` for a durable reference,
  such as an archive path and a revision. The caller supplies a stable location
  and version. Strata never fetches them.
* Omit both forms for `kind: caller-account`. Older sources without an evidence
  field count as caller accounts on retry.

Use `--invoked-by` for the submitting seat, `--source-by` for the person or
system behind the evidence and `--verified-by` for the verifier. Each is
recorded only when supplied. Replay records use the same names with underscores.

For the same key and source ID, Strata compares the source resource, source
author, evidence kind and exact excerpt or reference and version. A difference
reports `correct: conflict` on stderr and exits 1. A match reports
`correct: present`. Both leave the original untouched, even if the caller's
wording, submitter, verifier or timestamp changed. A conflict stops replay
at that record. Earlier writes stand.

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

## Propose replacing an empirical note

When a newer note replaces an older one, name both in that order. Use paths
relative to the empirical bundle, without `.md`. Both notes must be current.

```sh
strata curate --config okf-core.toml --out proposal --supersede old-name new-name
```

This writes only `proposal/old-name.md`, with `status: deprecated` and
`superseded_by: [new-name]`. The same output directory rules apply as for
copies. Review the proposal and copy it over the old file in the empirical
bundle to apply it. Both files remain, and recall skips the old note.
Strata never chooses a replacement.

## Print current memory

`strata recall` prints the project's current memory as one pack, for an agent to
read, and writes nothing:

```sh
strata recall --config okf-core.toml
strata recall --config okf-core.toml --key stacked-pr-merge-base --key org-namespace
strata recall --config okf-core.toml --query "merge base"
```

It reads every note in the empirical bundle, and in the gold bundle if there is
one, and every correction in the episodic bundle if there is one. It leaves out
notes that are deprecated or superseded. Each item has its path, title, layer,
bundle, sources and verifiers, then its text, and a correction also has its count.
A correction that a current empirical note cites is printed once, as the note.
If a correction has occurrences the citing notes do not list, the covering
note shows their count under `new since note` and lists each key and source ID.

Without a selection, all current items are eligible. Choose one way to narrow
the pack:

- Repeat `--key` for exact correction keys or note paths relative to their
  bundle without `.md`. A key shared by layers selects each match.
- Use `--query` for okf-core's lexical search across the configured layers.
  Install the pinned wheel above in the same Python environment as strata.
  Search builds a temporary index and leaves any project cache alone.

A hit on any occurrence selects its correction, or the current note covering
it. If several notes cover a correction, an occurrence hit selects the first
note by path citing that source, falling back to the first covering note.
Each covering note shows occurrences missing from all of them.
Multiple hits on one item print it once. With no matches the command
prints `recall: no matches` and exits 0. If even that line exceeds the limit,
it goes to standard error.

The project sets the order and the size limit in `strata.toml`, in the same
folder as `okf-core.toml`. They have a file of their own because okf refuses a
config with settings it doesn't know. Neither has a default: if one is missing,
the command stops and names it.

```toml
[recall]
order = ["empirical", "gold", "episodic", "verified", "count"]
limit_characters = 8000
```

`order` takes any of these names. Each puts what it matches first, and earlier
names win:

| Name | Comes first |
| --- | --- |
| `empirical`, `gold`, `episodic` | Items from that layer |
| `verified` | Items a person verified, recorded as `human:<id>` |
| `count` | Corrections with the highest count. Notes have no count, so they come last |

Items that are equal on every name are sorted by path. In some gold bundles no
note carries a `verified` field, so a project that orders by verification alone
puts gold last.

The order and limit apply only to selected items. A nonmatch is never counted
as left out. Standard output never exceeds `limit_characters`. At the first item that doesn't
fit, the pack stops and ends with a line saying how many items were left out.
Their paths go to standard error, in order.

A note without readable frontmatter stops the command and is named. So does a
correction whose `status` or `superseded_by` was edited by hand, because strata
keeps no withdrawn corrections.

## Corrections MCP (local synthetic fixture)

With Go 1.25+, install Strata and the `okf` CLI in an active Python environment.
Start a local Streamable HTTP server against the checked-in synthetic fixture:

```sh
cd mcp
go run . -store ../fixtures/okf-core.toml -config testdata/policy.json
```

Connect an MCP client to `http://127.0.0.1:8080/mcp` with an
`Authorization: Bearer …` header using a fixture token from the policy.
The two original seats can call `corrections_list` (no arguments) and `corrections_get`
(`key`). Only a writer can call `corrections_record` (`key`, `source_id`).
The server policy binds each approved source to its correction text, resource,
and human verifier if it has one; the authenticated seat is recorded separately as invocation
audit in the optional episodic `invocations` field. Retrying the same key and
source changes nothing. A distinct source adds a file and increments the count
without replacing the original text. List and get still return one correction
per key.

A seat without `scopes` keeps only those original operations. For a scoped
seat, all three require `episodic`. An empty list grants nothing. The new
tools use explicit grants in the same policy file.

* `strata_correct` requires a writer with `episodic` (`fixture-submit-token`).
  Send the fields of `strata correct` with underscores, including `trigger`,
  `key`, `source_id`, `source_resource`, `title`, `description`, `statement`
  and any required `verified_by`. Supply `evidence_excerpt` or both
  `evidence_ref` and `evidence_version`, plus `source_by` if known. Without
  evidence the source is a caller account. Only the token sets `invoked_by`.
  A conflict or writable trigger returns a tool error with `written: false`.
* `strata_recall` takes a nonempty `scopes` list and optionally `keys` or
  `query`. Either role can request any subset of its layers. A denied layer
  refuses the whole request before search. For example, `fixture-recall-token`
  can send `{"scopes":["empirical","gold","episodic"],"query":"dispatch"}`.
  `fixture-gold-token` can ask only for `gold`.
  `text` matches CLI output for those layers and `left_out` names omissions.
  For included episodic items, `occurrences` separates `statement` from
  `sources[].evidence` and names the seat in `invocations[source_id].by`.
  This separate list gets the same character budget as the text. If it
  stops early, the response sets `provenance_truncated`.

Use a copy of `fixtures/` if you don't want writes in the checkout. Run
`go test ./...` from `mcp/` with `python3`, `strata`, and `okf` on `PATH`.
Use one server and no other writers to the store. This setup is for synthetic
fixtures only; review hosted integration separately before using real data.
