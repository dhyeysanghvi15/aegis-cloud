// The collector is a transport. Validation belongs to the durable consumer so
// malformed input is observable alongside successful deliveries.
package main

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"
)

const (
	maxLine    = 512 << 10
	batchBytes = 4 << 20
	batchSize  = 1000
)

// Records for an ID must reach the same partition, including conflicting edits.
func recordKey(raw []byte) []byte {
	var envelope struct {
		ID string `json:"event_id"`
	}
	if json.Unmarshal(raw, &envelope) == nil && len(envelope.ID) > 0 && len(envelope.ID) <= 64 {
		return []byte(envelope.ID)
	}
	return []byte(fmt.Sprintf("invalid:%x", sha256.Sum256(raw)))
}

type sender func(context.Context, []*kgo.Record) error

func forward(ctx context.Context, in io.Reader, topic string, send sender) (int, error) {
	var batch []*kgo.Record
	buffered, confirmed := 0, 0
	flush := func() error {
		if len(batch) == 0 {
			return nil
		}
		if err := send(ctx, batch); err != nil {
			return fmt.Errorf("Kafka batch starting on line %d: %w", confirmed+1, err)
		}
		confirmed += len(batch)
		batch = nil
		buffered = 0
		return nil
	}
	scanner := bufio.NewScanner(in)
	scanner.Buffer(make([]byte, 64<<10), maxLine+2)
	for scanner.Scan() {
		if err := ctx.Err(); err != nil {
			return confirmed, err
		}
		if len(scanner.Bytes()) > maxLine {
			return confirmed, fmt.Errorf("line %d exceeds %d bytes", confirmed+len(batch)+1, maxLine)
		}
		if len(batch) >= batchSize || buffered+len(scanner.Bytes()) > batchBytes {
			if err := flush(); err != nil {
				return confirmed, err
			}
		}
		// Detached and non-nil even for an empty line, which is not a Kafka tombstone.
		raw := append([]byte{}, scanner.Bytes()...)
		batch = append(batch, &kgo.Record{Topic: topic, Key: recordKey(raw), Value: raw})
		buffered += len(raw)
	}
	if err := scanner.Err(); err != nil {
		return confirmed, fmt.Errorf("input line %d: %w", confirmed+len(batch)+1, err)
	}
	err := flush()
	return confirmed, err
}

func config(key, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(key)); value != "" {
		return value
	}
	return fallback
}

func run(ctx context.Context, args []string, in io.Reader, out io.Writer) error {
	flags := flag.NewFlagSet("collector", flag.ContinueOnError)
	flags.Usage = func() {
		fmt.Fprintln(flags.Output(), "Usage: collector [-topic name] [-brokers host:port,...] < charges.ndjson")
		flags.PrintDefaults()
	}
	topic := flags.String("topic", config("KAFKA_TOPIC", "aegis-charges"), "Kafka topic")
	seeds := flags.String("brokers", config("KAFKA_BROKERS", "127.0.0.1:9092"), "comma-separated Kafka seed addresses")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 || strings.TrimSpace(*topic) == "" {
		return fmt.Errorf("supply a topic and read NDJSON from stdin")
	}
	brokers := strings.Split(*seeds, ",")
	for i := range brokers {
		brokers[i] = strings.TrimSpace(brokers[i])
		if brokers[i] == "" {
			return fmt.Errorf("empty Kafka broker address")
		}
	}
	client, err := kgo.NewClient(
		kgo.SeedBrokers(brokers...), kgo.ClientID("aegis-collector"),
		kgo.RequiredAcks(kgo.AllISRAcks()), kgo.RecordPartitioner(kgo.StickyKeyPartitioner(nil)),
		kgo.RecordDeliveryTimeout(30*time.Second), kgo.MaxBufferedBytes(8<<20),
	)
	if err != nil {
		return err
	}
	defer client.Close()
	n, err := forward(ctx, in, *topic, func(ctx context.Context, batch []*kgo.Record) error {
		return client.ProduceSync(ctx, batch...).FirstErr()
	})
	if err != nil {
		return fmt.Errorf("confirmed %d records in complete batches: %w", n, err)
	}
	return json.NewEncoder(out).Encode(map[string]any{"topic": *topic, "published": n})
}

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if err := run(ctx, os.Args[1:], os.Stdin, os.Stdout); err != nil && err != flag.ErrHelp {
		log.Print(err)
		os.Exit(1)
	}
}
