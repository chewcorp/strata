package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"log"
	"net/http"
	"os"
	"os/exec"
	"slices"
	"sync"
	"time"

	"github.com/modelcontextprotocol/go-sdk/auth"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type seat struct {
	ID     string   `json:"id"`
	Role   string   `json:"role"`
	Scopes []string `json:"scopes"`
}

type approvedSource struct {
	Key            string `json:"key"`
	Title          string `json:"title"`
	Description    string `json:"description"`
	Statement      string `json:"statement"`
	SourceResource string `json:"source_resource"`
	VerifiedBy     string `json:"verified_by"`
}

type policy struct {
	Seats   map[string]seat           `json:"seats"`
	Sources map[string]approvedSource `json:"sources"`
}

type getInput struct {
	Key string `json:"key"`
}

type recordInput struct {
	Key      string `json:"key"`
	SourceID string `json:"source_id"`
}

type correctInput struct {
	Trigger         string  `json:"trigger" jsonschema:"explicit or hook to record; writable is refused"`
	Key             string  `json:"key,omitempty"`
	SourceID        string  `json:"source_id,omitempty"`
	Title           string  `json:"title,omitempty"`
	Description     string  `json:"description,omitempty"`
	Statement       string  `json:"statement,omitempty"`
	SourceResource  string  `json:"source_resource,omitempty"`
	VerifiedBy      string  `json:"verified_by,omitempty"`
	At              string  `json:"at,omitempty"`
	SourceBy        string  `json:"source_by,omitempty"`
	EvidenceExcerpt *string `json:"evidence_excerpt,omitempty"`
	EvidenceRef     *string `json:"evidence_ref,omitempty"`
	EvidenceVersion *string `json:"evidence_version,omitempty"`
}

type recallInput struct {
	Scopes []string `json:"scopes" jsonschema:"Requested layers from episodic, empirical and gold"`
	Keys   []string `json:"keys,omitempty"`
	Query  *string  `json:"query,omitempty"`
}

type refusal string

func (r refusal) Error() string { return string(r) }

// Legacy policies grant the three original operations only.
func (s seat) authorize(tool string, requested []string) error {
	if s.Scopes == nil && slices.Contains([]string{"corrections_list", "corrections_get", "corrections_record"}, tool) {
		s.Scopes = []string{"episodic"}
	}
	if tool != "strata_recall" {
		requested = []string{"episodic"}
	}
	if len(requested) == 0 {
		return refusal("scope denied")
	}
	for _, layer := range requested {
		if !slices.Contains([]string{"episodic", "empirical", "gold"}, layer) || !slices.Contains(s.Scopes, layer) {
			return refusal("scope denied")
		}
	}
	if (tool == "corrections_record" || tool == "strata_correct") && s.Role != "writer" {
		return refusal("writer seat required")
	}
	return nil
}

func addTool[In any](server *mcp.Server, tool *mcp.Tool, handle mcp.ToolHandlerFor[In, any]) {
	mcp.AddTool(server, tool, func(ctx context.Context, req *mcp.CallToolRequest, in In) (*mcp.CallToolResult, any, error) {
		caller := req.Extra.TokenInfo.Extra["seat"].(seat)
		recall, _ := any(in).(recallInput)
		if err := caller.authorize(tool.Name, recall.Scopes); err != nil {
			return nil, nil, err
		}
		return handle(ctx, req, in)
	})
}

// SDK schema errors can echo caller-supplied property names and values.
func hideArguments(next mcp.MethodHandler) mcp.MethodHandler {
	return func(ctx context.Context, method string, req mcp.Request) (mcp.Result, error) {
		result, err := next(ctx, method, req)
		if method != "tools/call" {
			return result, err
		}
		if call, ok := result.(*mcp.CallToolResult); ok && call != nil && err == nil {
			if _, safe := call.GetError().(refusal); !call.IsError || safe {
				return result, nil
			}
		}
		var denied mcp.CallToolResult
		denied.SetError(errors.New("invalid or additional arguments, or operation failed"))
		return &denied, nil
	}
}

func newHandler(store, python string, config policy) http.Handler {
	server := mcp.NewServer(&mcp.Implementation{Name: "strata-corrections", Version: "0.1.0"}, nil)
	server.AddReceivingMiddleware(hideArguments)
	var writes sync.Mutex
	record := func(ctx context.Context, call any) (*mcp.CallToolResult, any, error) {
		writes.Lock()
		defer writes.Unlock()
		if err := ctx.Err(); err != nil {
			return nil, nil, err
		}
		// Let an admitted atomic write finish even if the client disconnects.
		return bridge(context.WithoutCancel(ctx), python, store, "record", call)
	}
	addTool(server, &mcp.Tool{
		Name: "corrections_list", Description: "List the episodic corrections.",
	}, func(ctx context.Context, _ *mcp.CallToolRequest, in struct{}) (*mcp.CallToolResult, any, error) {
		return bridge(ctx, python, store, "list", in)
	})
	addTool(server, &mcp.Tool{
		Name: "corrections_get", Description: "Read the episodic correction for a key.",
	}, func(ctx context.Context, _ *mcp.CallToolRequest, in getInput) (*mcp.CallToolResult, any, error) {
		return bridge(ctx, python, store, "get", in)
	})
	addTool(server, &mcp.Tool{
		Name: "corrections_record", Description: "Record an approved source for a correction key.",
	}, func(ctx context.Context, req *mcp.CallToolRequest, in recordInput) (*mcp.CallToolResult, any, error) {
		caller := req.Extra.TokenInfo
		source, ok := config.Sources[in.SourceID]
		if !ok || source.Key != in.Key {
			return nil, nil, refusal("source is not approved for this key")
		}
		call := struct {
			approvedSource
			SourceID  string `json:"source_id"`
			InvokedBy string `json:"invoked_by"`
		}{source, in.SourceID, caller.UserID}
		return record(ctx, call)
	})
	addTool(server, &mcp.Tool{
		Name: "strata_correct", Description: "Supply key, source_id, source_resource, title, description, statement and any required verified_by. Include an excerpt or a versioned reference if available.",
	}, func(ctx context.Context, req *mcp.CallToolRequest, in correctInput) (*mcp.CallToolResult, any, error) {
		return record(ctx, struct {
			correctInput
			InvokedBy string `json:"invoked_by"`
		}{in, req.Extra.TokenInfo.UserID})
	})
	addTool(server, &mcp.Tool{
		Name: "strata_recall", Description: "Read a pack by keys or query, with evidence for included corrections.",
	}, func(ctx context.Context, _ *mcp.CallToolRequest, in recallInput) (*mcp.CallToolResult, any, error) {
		return bridge(ctx, python, store, "recall", in)
	})

	handler := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server },
		&mcp.StreamableHTTPOptions{JSONResponse: true, SessionTimeout: 30 * time.Minute})
	return auth.RequireBearerToken(func(_ context.Context, token string, _ *http.Request) (*auth.TokenInfo, error) {
		s := config.Seats[token]
		if s.ID == "" || (s.Role != "reader" && s.Role != "writer") {
			return nil, auth.ErrInvalidToken
		}
		return &auth.TokenInfo{UserID: s.ID, Extra: map[string]any{"seat": s}}, nil
	}, &auth.RequireBearerTokenOptions{AllowMissingExpiration: true})(handler)
}

func bridge(ctx context.Context, python, store, operation string, input any) (*mcp.CallToolResult, any, error) {
	data, err := json.Marshal(input)
	if err != nil {
		return nil, nil, err
	}
	cmd := exec.CommandContext(ctx, python, "-m", "strata._mcp", store, operation)
	cmd.Stdin = bytes.NewReader(data)
	out, err := cmd.Output()
	if err != nil {
		return nil, nil, errors.New("episodic capture could not complete")
	}
	var response struct {
		Result json.RawMessage
		Error  string
	}
	if err := json.Unmarshal(out, &response); err != nil {
		return nil, nil, errors.New("invalid response from episodic capture")
	}
	if response.Error != "" {
		return nil, nil, refusal(response.Error)
	}
	return &mcp.CallToolResult{
		StructuredContent: response.Result,
		Content:           []mcp.Content{&mcp.TextContent{Text: string(response.Result)}},
	}, nil, nil
}

func main() {
	store := flag.String("store", "", "path to the synthetic store's okf-core.toml")
	config := flag.String("config", "", "path to the synthetic seat and source policy JSON")
	python := flag.String("python", "python3", "Python interpreter with strata installed")
	flag.Parse()
	if *store == "" || *config == "" {
		flag.Usage()
		os.Exit(2)
	}
	data, err := os.ReadFile(*config)
	if err != nil {
		log.Fatal(err)
	}
	var rules policy
	if err := json.Unmarshal(data, &rules); err != nil {
		log.Fatal(err)
	}
	mux := http.NewServeMux()
	mux.Handle("/mcp", newHandler(*store, *python, rules))
	server := &http.Server{
		Addr:              "127.0.0.1:8080",
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
	}
	log.Fatal(server.ListenAndServe())
}
