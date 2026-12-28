package main

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// Each scope is present or absent. Bit 8 represents every unknown name.
func TestPermissions(t *testing.T) {
	scopes := func(mask int) []string {
		names := []string{}
		for i, name := range []string{"episodic", "empirical", "gold", "writer"} {
			if mask&(1<<i) != 0 {
				names = append(names, name)
			}
		}
		return names
	}
	cases := 0
	for grants := -1; grants < 16; grants++ {
		for _, role := range []string{"reader", "writer"} {
			s := seat{Role: role}
			if grants >= 0 {
				s.Scopes = scopes(grants)
			}
			check := func(tool string, request int, want bool) {
				cases++
				if got := s.authorize(tool, scopes(request)) == nil; got != want {
					t.Fatalf("%+v grants=%d %s request=%d allowed=%t, want %t", s, grants, tool, request, got, want)
				}
			}
			episodic := grants == -1 || grants&1 != 0
			check("corrections_list", 0, episodic)
			check("corrections_get", 0, episodic)
			check("corrections_record", 0, episodic && role == "writer")
			check("strata_correct", 0, grants >= 0 && episodic && role == "writer")
			for request := 0; request < 16; request++ {
				check("strata_recall", request, grants >= 0 && request > 0 && request < 8 && request&^grants == 0)
			}
		}
	}
	t.Logf("%d permission decisions matched", cases)
}

func ownerStore(t *testing.T, dir string) string {
	config := seedStore(t, dir)
	put := func(path, text string) {
		if err := os.WriteFile(filepath.Join(dir, path), []byte(text), 0600); err != nil {
			t.Fatal(err)
		}
	}
	put("strata.toml", string(read(t, "../fixtures/strata.toml")))
	put("okf-core.toml", string(read(t, config))+"\n[bundles.gold]\nbundle_root = \"gold\"\nprofile = \"empirical\"\n")
	if err := os.Mkdir(filepath.Join(dir, "gold"), 0700); err != nil {
		t.Fatal(err)
	}
	note := func(path, source, body, successor string) {
		put(path, fmt.Sprintf(`---
type: note
title: Dispatch
description: Owner guide
status: stable
superseded_by: [%s]
sources: [{id: guide, resource: "%s"}]
generated: {by: "human:fixture", at: "2026-12-01T00:00:00Z"}
---

%s
`, successor, source, body))
	}
	note("empirical/dispatch.md", "Team roster", "Blue owns the queue.", "")
	note("empirical/old.md", "Old roster", "Red owns the queue.", "dispatch")
	note("gold/dispatch.md", "Handbook v3", "Use the current roster.", "")
	return config
}

func TestOwnerCorrection(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	dir := t.TempDir()
	store, local := ownerStore(t, dir), ownerStore(t, t.TempDir())
	all := []string{"episodic", "empirical", "gold"}
	var config policy
	if err := json.Unmarshal(read(t, "testdata/policy.json"), &config); err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(newHandler(store, "python3", config))
	defer server.Close()
	t.Log("MCP", server.URL)
	writer := connect(t, ctx, server.URL, "fixture-submit-token")
	call := func(c *mcp.ClientSession, tool string, args any) (*mcp.CallToolResult, error) {
		return c.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: args})
	}
	event := map[string]string{"trigger": "explicit", "key": "dispatch", "source_id": "event1", "title": "Dispatch",
		"description": "Wrong owner", "statement": "Route the task to Blue.", "source_resource": "Task 7",
		"evidence_excerpt": "Assigned to Red. Correction: Blue owns this task.", "source_by": "human:source",
		"verified_by": "human:reviewer", "at": "2026-12-01T01:00:00Z"}
	cli := func(operation string, args ...string) string {
		out, err := exec.CommandContext(ctx, "strata", append([]string{operation, "--config", local}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("%v: %s", err, out)
		}
		return string(out)
	}
	args := []string{"--invoked-by", "seat:submitter"}
	for key, value := range event {
		args = append(args, "--"+strings.ReplaceAll(key, "_", "-"), value)
	}
	t.Log(cli("correct", args...))
	result, err := call(writer, "strata_correct", event)
	checkRecord(t, result, err, "written", 1)
	if !maps.Equal(snapshot(t, dir), snapshot(t, filepath.Dir(local))) {
		t.Fatal("CLI and MCP stores differ")
	}
	t.Log("CLI and MCP stores match byte for byte")
	before := snapshot(t, dir)
	deny := func(c *mcp.ClientSession, tool string, args any, want string) {
		t.Helper()
		result, err := call(c, tool, args)
		checkRefusal(t, result, err, want)
		data, _ := json.Marshal(result)
		if want == "scope denied" && recordError(result, err).Error() != want {
			t.Fatal("scope refusal disclosed details")
		}
		if strings.Contains(string(data), "private") || result.StructuredContent != nil {
			t.Fatalf("leaked %s", data)
		}
		t.Log(tool, recordError(result, err))
	}
	result, err = call(writer, "strata_correct", event)
	checkRecord(t, result, err, "present", 1)
	event["private-field"] = "private-value"
	deny(writer, "strata_correct", event, "additional")
	delete(event, "private-field")
	event["invoked_by"] = "seat:private"
	deny(writer, "strata_correct", event, "additional")
	delete(event, "invoked_by")
	event["evidence_excerpt"] = "private"
	deny(writer, "strata_correct", event, "correct: conflict")
	event["source_id"] = "event2"
	event["trigger"] = "writable"
	deny(writer, "strata_correct", event, "writable trigger")
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}

	reader := connect(t, ctx, server.URL, "fixture-recall-token")
	event["trigger"] = "explicit"
	deny(reader, "strata_correct", event, "writer seat required")
	query := "dispatch"
	for _, selection := range []recallInput{{Scopes: all, Keys: []string{"dispatch", "old"}}, {Scopes: all, Query: &query}} {
		flags := []string{"--key", "dispatch", "--key", "old"}
		if selection.Query != nil {
			flags = []string{"--query", query}
		}
		result, err := call(reader, "strata_recall", selection)
		pack := decode[struct {
			Text        string
			Occurrences []json.RawMessage
		}](t, result, err)
		if pack.Text != cli("recall", flags...) || strings.Count(pack.Text, "=== ") != 3 || len(pack.Occurrences) != 1 {
			t.Fatalf("pack mismatch: %+v", pack)
		}
		for _, want := range []string{"episodic/dispatch", "event1: Task 7", "empirical/dispatch.md", "Team roster", "gold/dispatch.md", "Handbook v3"} {
			if !strings.Contains(pack.Text, want) {
				t.Fatal(pack.Text)
			}
		}
		t.Log(flags, "matched CLI", pack.Text, string(pack.Occurrences[0]))
		var occurrence struct {
			Statement string
			Sources   []struct {
				Evidence struct{ Kind, Excerpt, By string }
			}
			Invocations map[string]struct{ By string }
		}
		if err := json.Unmarshal(pack.Occurrences[0], &occurrence); err != nil {
			t.Fatal(err)
		}
		if occurrence.Statement != event["statement"] || occurrence.Invocations["event1"].By != "seat:submitter" ||
			len(occurrence.Sources) != 1 || occurrence.Sources[0].Evidence.Kind != "excerpt" ||
			occurrence.Sources[0].Evidence.Excerpt != "Assigned to Red. Correction: Blue owns this task." ||
			occurrence.Sources[0].Evidence.By != event["source_by"] {
			t.Fatal("wrong provenance", occurrence)
		}
	}
	limited := connect(t, ctx, server.URL, "fixture-gold-token")
	deny(limited, "corrections_list", struct{}{}, "scope denied")
	deny(limited, "corrections_get", getInput{Key: "dispatch"}, "scope denied")
	for _, key := range []string{"dispatch", "absent"} {
		deny(limited, "strata_recall", recallInput{Scopes: all, Keys: []string{key}}, "scope denied")
	}
	result, err = call(limited, "strata_recall", recallInput{Scopes: []string{"gold"}, Query: &query})
	narrow := decode[struct {
		Text        string
		Occurrences []json.RawMessage
	}](t, result, err)
	if strings.Count(narrow.Text, "=== ") != 1 || !strings.Contains(narrow.Text, "Handbook v3") || len(narrow.Occurrences) != 0 {
		t.Fatal("wrong scope", narrow)
	}
	t.Log("gold-only query", narrow.Text)
	if !maps.Equal(before, snapshot(t, dir)) {
		t.Fatal("read or refusal changed the store")
	}
}
