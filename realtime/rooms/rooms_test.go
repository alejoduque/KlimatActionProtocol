package rooms

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"golang.org/x/net/websocket"
)

func dial(t *testing.T, server *httptest.Server) *websocket.Conn {
	url := "ws" + strings.TrimPrefix(server.URL, "http")
	ws, err := websocket.Dial(url, "", server.URL)
	if err != nil {
		t.Fatal(err)
	}
	return ws
}

func receive(t *testing.T, ws *websocket.Conn) Message {
	var m Message
	ws.SetReadDeadline(time.Now().Add(2 * time.Second))
	if err := websocket.JSON.Receive(ws, &m); err != nil {
		t.Fatal(err)
	}
	return m
}

// receiveType skips messages until one of the given type arrives
func receiveType(t *testing.T, ws *websocket.Conn, kind string) Message {
	for {
		if m := receive(t, ws); m.Type == kind {
			return m
		}
	}
}

func command(t *testing.T, ws *websocket.Conn, action, data string) {
	raw, _ := json.Marshal(Cmd{Action: action, Data: data})
	if err := websocket.JSON.Send(ws, Message{Type: "cmd", Data: string(raw)}); err != nil {
		t.Fatal(err)
	}
}

func usersIn(t *testing.T, info Message) int {
	var room Room
	if err := json.Unmarshal([]byte(info.Data), &room); err != nil {
		t.Fatal(err)
	}
	return len(room.Users)
}

func TestPingIsAnsweredAndNotRelayed(t *testing.T) {
	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	a, b := dial(t, server), dial(t, server)
	defer a.Close()
	defer b.Close()
	receiveType(t, a, "init")
	receiveType(t, b, "init")
	command(t, a, "join", "test:ping")
	receiveType(t, a, "info")
	command(t, b, "join", "test:ping")
	receiveType(t, b, "info")
	receiveType(t, a, "info") // b joined

	command(t, a, "ping", "")
	if m := receive(t, a); m.Type != "pong" {
		t.Fatalf("expected pong, got %q", m.Type)
	}

	// b gets the next real message, not the ping
	websocket.JSON.Send(a, Message{Type: "hello", Data: "1"})
	if m := receive(t, b); m.Type != "hello" {
		t.Fatalf("expected hello, got %q", m.Type)
	}
}

func TestSilentClientAfterPingIsDropped(t *testing.T) {
	old := ReadTimeout
	ReadTimeout = 300 * time.Millisecond
	defer func() { ReadTimeout = old }()

	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	a, b := dial(t, server), dial(t, server)
	defer a.Close()
	defer b.Close()
	receiveType(t, a, "init")
	receiveType(t, b, "init")
	command(t, a, "join", "test:silent")
	receiveType(t, a, "info")
	command(t, b, "join", "test:silent")
	receiveType(t, b, "info")
	receiveType(t, a, "info")

	// b pings once, then goes silent: the relay drops it and tells a
	command(t, b, "ping", "")
	if n := usersIn(t, receiveType(t, a, "info")); n != 1 {
		t.Fatalf("expected 1 user after the silent client was dropped, got %d", n)
	}
}

func TestClientThatNeverPingsIsKept(t *testing.T) {
	old := ReadTimeout
	ReadTimeout = 200 * time.Millisecond
	defer func() { ReadTimeout = old }()

	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	a := dial(t, server)
	defer a.Close()
	receiveType(t, a, "init")
	command(t, a, "join", "test:old")
	receiveType(t, a, "info")
	time.Sleep(500 * time.Millisecond)

	command(t, a, "info", "")
	if n := usersIn(t, receiveType(t, a, "info")); n != 1 {
		t.Fatalf("an old client without pings must stay, got %d users", n)
	}
}
