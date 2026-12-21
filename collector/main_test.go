package main

import (
	"bytes"
	"context"
	"errors"
	"reflect"
	"strings"
	"testing"

	"github.com/twmb/franz-go/pkg/kgo"
)

func TestRouteMalformedAndConflictingLines(t *testing.T) {
	input := []string{`{"event_id":"W02:2026-12-01:02","cost_cents":1}`, `{"event_id":"W02:2026-12-01:02","cost_cents":2}`, "{", "", "{"}
	var records []*kgo.Record
	n, err := forward(t.Context(), strings.NewReader(strings.Join(input, "\r\n")), "test", func(_ context.Context, b []*kgo.Record) error { records = append(records, b...); return nil })
	if err != nil || n != len(input) {
		t.Fatalf("forward=%d,%v", n, err)
	}
	for i, r := range records {
		if r.Topic != "test" || r.Value == nil || string(r.Value) != input[i] {
			t.Fatalf("bad payload on line %d", i+1)
		}
	}
	if string(records[0].Key) != "W02:2026-12-01:02" || !bytes.Equal(records[0].Key, records[1].Key) || !bytes.Equal(records[2].Key, records[4].Key) || bytes.Equal(records[2].Key, records[3].Key) {
		t.Fatal("inconsistent routing")
	}
}

func TestBatchFailureAndBackpressure(t *testing.T) {
	var sizes []int
	fail := errors.New("broker unreachable")
	n, err := forward(t.Context(), strings.NewReader(strings.Repeat("x\n", 2*batchSize+1)), "test", func(_ context.Context, b []*kgo.Record) error {
		sizes = append(sizes, len(b))
		if len(sizes) == 2 {
			return fail
		}
		return nil
	})
	if !errors.Is(err, fail) || n != batchSize || !reflect.DeepEqual(sizes, []int{batchSize, batchSize}) {
		t.Fatalf("sizes=%v count=%d err=%v", sizes, n, err)
	}
}

func TestLineSizeAndCancellation(t *testing.T) {
	send := func(_ context.Context, _ []*kgo.Record) error { return nil }
	if n, err := forward(t.Context(), strings.NewReader(strings.Repeat("z", maxLine)+"\r\n"), "test", send); n != 1 || err != nil {
		t.Fatalf("boundary: %d,%v", n, err)
	}
	if _, err := forward(t.Context(), strings.NewReader(strings.Repeat("z", maxLine+1)), "test", send); err == nil {
		t.Fatal("oversized line accepted")
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if _, err := forward(ctx, strings.NewReader("x"), "test", send); !errors.Is(err, context.Canceled) {
		t.Fatalf("cancel: %v", err)
	}
}

func TestCLISettings(t *testing.T) {
	t.Setenv("KAFKA_BROKERS", "127.0.0.1:9092")
	t.Setenv("KAFKA_TOPIC", "from-env")
	for _, tc := range []struct {
		args []string
		want string
	}{
		{nil, "from-env"}, {[]string{"-topic", "from-cli"}, "from-cli"},
	} {
		var out bytes.Buffer
		if err := run(t.Context(), tc.args, strings.NewReader(""), &out); err != nil {
			t.Fatal(err)
		}
		if got := out.String(); got != "{\"published\":0,\"topic\":\""+tc.want+"\"}\n" {
			t.Fatalf("unexpected result %s", got)
		}
	}
	for _, args := range [][]string{{"-brokers", "localhost:9092,"}, {"-topic", " "}, {"unexpected"}} {
		if err := run(t.Context(), args, strings.NewReader(""), &bytes.Buffer{}); err == nil {
			t.Fatal("accepted invalid arguments", args)
		}
	}
}
