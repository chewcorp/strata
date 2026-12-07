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
	ID   string `json:"id"`
	Role string `json:"role"`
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

func newHandler(store, python string, config policy) http.Handler {
	server := mcp.NewServer(&mcp.Implementation{Name: "strata-corrections", Version: "0.1.0"}, nil)
	var writes sync.Mutex
	mcp.AddTool(server, &mcp.Tool{
		Name: "corrections_list", Description: "List the episodic corrections.",
	}, func(ctx context.Context, _ *mcp.CallToolRequest, in struct{}) (*mcp.CallToolResult, any, error) {
		return bridge(ctx, python, store, "list", in)
	})
	mcp.AddTool(server, &mcp.Tool{
		Name: "corrections_get", Description: "Read the episodic correction for a key.",
	}, func(ctx context.Context, _ *mcp.CallToolRequest, in getInput) (*mcp.CallToolResult, any, error) {
		return bridge(ctx, python, store, "get", in)
	})
	mcp.AddTool(server, &mcp.Tool{
		Name: "corrections_record", Description: "Record an approved source for a correction key.",
	}, func(ctx context.Context, req *mcp.CallToolRequest, in recordInput) (*mcp.CallToolResult, any, error) {
		caller := req.Extra.TokenInfo
		if !slices.Contains(caller.Scopes, "writer") {
			return nil, nil, errors.New("writer seat required")
		}
		source, ok := config.Sources[in.SourceID]
		if !ok || source.Key != in.Key {
			return nil, nil, errors.New("source is not approved for this key")
		}
		call := struct {
			approvedSource
			SourceID  string `json:"source_id"`
			InvokedBy string `json:"invoked_by"`
		}{source, in.SourceID, caller.UserID}
		writes.Lock()
		defer writes.Unlock()
		if err := ctx.Err(); err != nil {
			return nil, nil, err
		}
		// Let an admitted atomic write finish even if the client disconnects.
		return bridge(context.WithoutCancel(ctx), python, store, "record", call)
	})

	handler := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server },
		&mcp.StreamableHTTPOptions{JSONResponse: true, SessionTimeout: 30 * time.Minute})
	return auth.RequireBearerToken(func(_ context.Context, token string, _ *http.Request) (*auth.TokenInfo, error) {
		s := config.Seats[token]
		if s.ID == "" || (s.Role != "reader" && s.Role != "writer") {
			return nil, auth.ErrInvalidToken
		}
		return &auth.TokenInfo{UserID: s.ID, Scopes: []string{s.Role}}, nil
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
		return nil, nil, errors.New(response.Error)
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
