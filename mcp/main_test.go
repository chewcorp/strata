package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io/fs"
	"maps"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const (
	fixtureKey  = "fixture-correction"
	writerToken = "fixture-writer-token"
	readerToken = "fixture-reader-token"
)

func TestCorrectionsRegister(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	dir := t.TempDir()
	store := seedStore(t, dir)
	var config policy
	if err := json.Unmarshal(read(t, "testdata/policy.json"), &config); err != nil {
		t.Fatal(err)
	}
	start := func() *httptest.Server {
		s := httptest.NewServer(newHandler(store, "python3", config))
		t.Cleanup(s.Close)
		return s
	}
	s := start()
	writer := connect(t, ctx, s.URL, writerToken)
	list, err := writer.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	var names []string
	for _, tool := range list.Tools {
		names = append(names, tool.Name)
	}
	slices.Sort(names)
	if !slices.Equal(names, []string{"corrections_get", "corrections_list", "corrections_record", "strata_correct", "strata_recall"}) {
		t.Fatalf("discovered %v", names)
	}

	record := func(session *mcp.ClientSession, source string) (*mcp.CallToolResult, error) {
		return session.CallTool(ctx, &mcp.CallToolParams{
			Name: "corrections_record", Arguments: recordInput{Key: fixtureKey, SourceID: source},
		})
	}
	result, err := record(writer, "A")
	checkRecord(t, result, err, "written", 1)
	before := snapshot(t, dir)
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}

	writer = connect(t, ctx, s.URL, writerToken)
	// The first session called ListTools before recording. This session records
	// first, so the SDK sends a different JSON-RPC ID for the same source.
	result, err = record(writer, "A")
	checkRecord(t, result, err, "present", 1)
	if !maps.Equal(snapshot(t, dir), before) {
		t.Fatal("retry changed the store")
	}
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	s.Close()

	s = start()
	reader := connect(t, ctx, s.URL, readerToken)
	get := func(key string) entry {
		result, err := reader.CallTool(ctx, &mcp.CallToolParams{
			Name: "corrections_get", Arguments: getInput{Key: key},
		})
		return decode[entry](t, result, err)
	}
	first := get(fixtureKey)
	if first.Count != 1 || first.Statement != config.Sources["A"].Statement ||
		len(first.Verified) != 1 || first.Verified[0].By != config.Sources["A"].VerifiedBy {
		t.Fatalf("unexpected correction after restart: %+v", first)
	}
	if existing := get("stacked-pr-merge-base"); existing.Count != 2 {
		t.Fatalf("cannot read existing fixture: %+v", existing)
	}
	result, err = reader.CallTool(ctx, &mcp.CallToolParams{Name: "corrections_list"})
	if listed := decode[struct{ Corrections []entry }](t, result, err); len(listed.Corrections) != 2 {
		t.Fatalf("listed %+v", listed.Corrections)
	}
	checkCLIParity(t, ctx, first, config.Sources["A"], before["episodic/"+fixtureKey+"/A.md"])

	writer = connect(t, ctx, s.URL, writerToken)
	result, err = record(reader, "B")
	checkRefusal(t, result, err, "writer seat required")
	result, err = record(writer, "unconfirmed")
	checkRefusal(t, result, err, "source is not approved")
	result, err = writer.CallTool(ctx, &mcp.CallToolParams{
		Name: "corrections_record",
		Arguments: map[string]string{
			"key": fixtureKey, "source_id": "B", "verified_by": "human:forged",
			"store": "/tmp/forged", "bundle": "empirical", "trigger": "hook",
		},
	})
	checkRefusal(t, result, err, "additional")
	if !maps.Equal(snapshot(t, dir), before) {
		t.Fatal("a refused call changed the store")
	}

	other := connect(t, ctx, s.URL, writerToken)
	errs := make(chan error, 2)
	go func() { errs <- recordError(record(writer, "B")) }()
	go func() { errs <- recordError(record(other, "C")) }()
	for range 2 {
		if err := <-errs; err != nil {
			t.Fatal(err)
		}
	}
	merged := get(fixtureKey)
	var ids []string
	for _, source := range merged.Sources {
		ids = append(ids, source.ID)
	}
	slices.Sort(ids)
	if merged.Count != 3 || !slices.Equal(ids, []string{"A", "B", "C"}) ||
		merged.Statement != first.Statement || merged.Title != first.Title ||
		merged.Description != first.Description || !slices.Equal(merged.Verified, first.Verified) {
		t.Fatalf("concurrent calls changed text/provenance or lost a source: %+v", merged)
	}
	for _, id := range ids {
		file := string(read(t, filepath.Join(dir, "episodic", fixtureKey, id+".md")))
		if want := config.Sources[id]; !strings.Contains(file, want.Title) || !strings.Contains(file, want.Statement) ||
			!strings.Contains(file, "verified:\n  - by: \""+want.VerifiedBy+"\"") {
			t.Fatalf("source %s lost its own words or verifier:\n%s", id, file)
		}
		got := merged.Invocations[id]
		if got.By != config.Seats[writerToken].ID || got.VerifiedBy != config.Sources[id].VerifiedBy {
			t.Fatalf("source %s invocation: %+v", id, got)
		}
	}

	out, err := exec.CommandContext(ctx, "okf", "validate", "--config", store, "--bundle", "episodic").CombinedOutput()
	if err != nil || !bytes.Contains(out, []byte("0 errors, 0 warnings")) {
		t.Fatalf("okf validate: %v\n%s", err, out)
	}
	t.Log(strings.TrimSpace(string(out)))
}

func TestVerifierSetting(t *testing.T) {
	source := approvedSource{Key: fixtureKey, Title: "T", Description: "D", Statement: "S", SourceResource: "R"}
	config := policy{
		Seats:   map[string]seat{writerToken: {ID: "seat:fixture-writer", Role: "writer"}},
		Sources: map[string]approvedSource{"A": source},
	}
	for name, edit := range map[string]func(string) string{
		"required": func(text string) string { return text },
		"optional": func(text string) string {
			text = strings.Replace(text, "  \"verified\",\n", "", 1)
			return strings.Replace(text, `["invocations"]`, `["invocations", "verified"]`, 1)
		},
		"missing": func(text string) string { return strings.Replace(text, "  \"verified\",\n", "", 1) },
	} {
		t.Run(name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
			defer cancel()
			dir := t.TempDir()
			store := seedStore(t, dir)
			if err := os.WriteFile(store, []byte(edit(string(read(t, store)))), 0600); err != nil {
				t.Fatal(err)
			}
			before := snapshot(t, dir)
			s := httptest.NewServer(newHandler(store, "python3", config))
			t.Cleanup(s.Close)
			result, err := connect(t, ctx, s.URL, writerToken).CallTool(ctx, &mcp.CallToolParams{
				Name: "corrections_record", Arguments: recordInput{Key: fixtureKey, SourceID: "A"},
			})
			if name != "optional" {
				checkRefusal(t, result, err, "refused")
				if !maps.Equal(snapshot(t, dir), before) {
					t.Fatal("a refused call changed the store")
				}
				return
			}
			checkRecord(t, result, err, "written", 1)
			if file := read(t, filepath.Join(dir, "episodic", fixtureKey, "A.md")); bytes.Contains(file, []byte("verified")) {
				t.Fatalf("a correction without a verifier has a stamp:\n%s", file)
			}
			out, err := exec.CommandContext(ctx, "okf", "validate", "--config", store, "--bundle", "episodic").CombinedOutput()
			if err != nil || !bytes.Contains(out, []byte("0 errors, 0 warnings")) {
				t.Fatalf("okf validate: %v\n%s", err, out)
			}
		})
	}
}

type entry struct {
	Title, Description, Statement string
	Count                         int
	Sources                       []struct{ ID string }
	Verified                      []struct{ By, At string }
	Invocations                   map[string]struct {
		By         string
		VerifiedBy string `json:"verified_by"`
	}
}

func checkCLIParity(t *testing.T, ctx context.Context, first entry, source approvedSource, mcpFile string) {
	t.Helper()
	dir := t.TempDir()
	store := seedStore(t, dir)
	cli := func(trigger, want string) {
		t.Helper()
		out, err := exec.CommandContext(ctx, "strata", "correct", "--config", store,
			"--trigger", trigger, "--key", fixtureKey, "--source-id", "A",
			"--title", source.Title, "--description", source.Description, "--statement", source.Statement,
			"--source-resource", source.SourceResource, "--verified-by", source.VerifiedBy,
			"--at", first.Verified[0].At).CombinedOutput()
		if err != nil || !bytes.Contains(out, []byte(want)) {
			t.Fatalf("CLI capture: %v\n%s", err, out)
		}
	}
	cli("explicit", "correct: written\nkey: "+fixtureKey+"\ncount: 1")
	before := snapshot(t, dir)
	front, audit, ok := strings.Cut(mcpFile, "invocations:\n")
	_, body, closed := strings.Cut(audit, "---\n")
	if !ok || !closed || before["episodic/"+fixtureKey+"/A.md"] != front+"---\n"+body {
		t.Fatal("MCP and CLI records differ beyond invocation audit")
	}
	cli("explicit", "correct: present\nkey: "+fixtureKey+"\ncount: 1")
	cli("writable", "correct: refused")
	if !maps.Equal(snapshot(t, dir), before) {
		t.Fatal("CLI no-op or refusal changed the store")
	}
}

type bearerTransport string

func (token bearerTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	req = req.Clone(req.Context())
	req.Header.Set("Authorization", "Bearer "+string(token))
	return http.DefaultTransport.RoundTrip(req)
}

func connect(t *testing.T, ctx context.Context, endpoint, token string) *mcp.ClientSession {
	t.Helper()
	client := mcp.NewClient(&mcp.Implementation{Name: "strata-fixture", Version: "1"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{
		Endpoint: endpoint, HTTPClient: &http.Client{Transport: bearerTransport(token)},
		DisableStandaloneSSE: true,
	}, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = session.Close() })
	return session
}

func recordError(result *mcp.CallToolResult, err error) error {
	if err == nil && result.IsError {
		return errors.New(result.Content[0].(*mcp.TextContent).Text)
	}
	return err
}

func decode[T any](t *testing.T, result *mcp.CallToolResult, err error) T {
	t.Helper()
	if err := recordError(result, err); err != nil {
		t.Fatal(err)
	}
	data, err := json.Marshal(result.StructuredContent)
	if err != nil {
		t.Fatal(err)
	}
	var value T
	if err := json.Unmarshal(data, &value); err != nil {
		t.Fatal(err)
	}
	return value
}

func checkRecord(t *testing.T, result *mcp.CallToolResult, err error, action string, count int) {
	t.Helper()
	got := decode[struct {
		Action string
		Count  int
	}](t, result, err)
	if got.Action != action || got.Count != count {
		t.Fatalf("record result %+v, want %s count %d", got, action, count)
	}
}

func checkRefusal(t *testing.T, result *mcp.CallToolResult, err error, message string) {
	t.Helper()
	if err := recordError(result, err); err == nil || !strings.Contains(err.Error(), message) {
		t.Fatalf("refusal = %v, want %q", err, message)
	}
}

func seedStore(t *testing.T, dir string) string {
	t.Helper()
	for _, name := range []string{
		"okf-core.toml",
		"episodic/stacked-pr-merge-base/first-correction.md",
		"episodic/stacked-pr-merge-base/repeat-correction.md",
		"empirical/org-namespace.md",
	} {
		path := filepath.Join(dir, name)
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, read(t, filepath.Join("..", "fixtures", name)), 0600); err != nil {
			t.Fatal(err)
		}
	}
	return filepath.Join(dir, "okf-core.toml")
}

func read(t *testing.T, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func snapshot(t *testing.T, dir string) map[string]string {
	t.Helper()
	files := map[string]string{}
	if err := fs.WalkDir(os.DirFS(dir), ".", func(path string, info fs.DirEntry, err error) error {
		if err == nil && !info.IsDir() {
			files[path] = string(read(t, filepath.Join(dir, path)))
		}
		return err
	}); err != nil {
		t.Fatal(err)
	}
	return files
}
