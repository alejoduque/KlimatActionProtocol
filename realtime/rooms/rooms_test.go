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

func TestClientThatNeverPingsIsDroppedLater(t *testing.T) {
	oldRead, oldFirst := ReadTimeout, FirstPing
	ReadTimeout, FirstPing = 200*time.Millisecond, 200*time.Millisecond
	defer func() { ReadTimeout, FirstPing = oldRead, oldFirst }()

	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	a, b := dial(t, server), dial(t, server)
	defer a.Close()
	defer b.Close()
	receiveType(t, a, "init")
	receiveType(t, b, "init")
	command(t, a, "join", "test:never")
	receiveType(t, a, "info")
	command(t, b, "join", "test:never")
	receiveType(t, b, "info")
	receiveType(t, a, "info")

	// a keeps pinging; b never pings and is dropped after both timeouts
	stop := time.After(300 * time.Millisecond)
	time.Sleep(250 * time.Millisecond)
	command(t, a, "ping", "")
	<-stop
	start := time.Now()
	for {
		m := receive(t, a)
		if m.Type == "info" && usersIn(t, m) == 1 {
			break
		}
		if time.Since(start) > 2*time.Second {
			t.Fatal("the client that never pings was not dropped")
		}
	}
}

func join(t *testing.T, server *httptest.Server, key, room string) *websocket.Conn {
	ws := dial(t, server)
	receiveType(t, ws, "init")
	if key != "" {
		command(t, ws, "client", key)
	}
	command(t, ws, "join", room)
	receiveType(t, ws, "info")
	return ws
}

func TestSameTabReplacesItsOldConnection(t *testing.T) {
	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	other := join(t, server, "tab-b", "test:tab")
	defer other.Close()
	old := join(t, server, "tab-a", "test:tab")
	defer old.Close()
	receiveType(t, other, "info")

	fresh := join(t, server, "tab-a", "test:tab")
	defer fresh.Close()
	if m := receiveType(t, old, "replaced"); m.Type != "replaced" {
		t.Fatal("the old connection was not told")
	}
	if n := usersIn(t, receiveType(t, other, "info")); n != 2 {
		t.Fatalf("expected 2 users (other + fresh), got %d", n)
	}
}

func TestDifferentTabsStay(t *testing.T) {
	server := httptest.NewServer(websocket.Server{Handler: Handler})
	defer server.Close()

	a := join(t, server, "tab-1", "test:tabs")
	defer a.Close()
	b := join(t, server, "tab-2", "test:tabs")
	defer b.Close()
	c := join(t, server, "", "test:tabs")
	defer c.Close()
	command(t, c, "info", "")
	if n := usersIn(t, receiveType(t, c, "info")); n != 3 {
		t.Fatalf("expected 3 users, got %d", n)
	}
}
