// Package rooms is the chatb.org room relay (https://r-w-x.org/r/chatb.git),
// vendored for KLAP assemblies. The protocol is unchanged: clients receive
// an "init" message with their id, send {"type":"cmd"} messages to join a
// room or set a nick, and every other message is relayed to the room (or to
// a single user when "to" is set). The server never inspects or stores the
// payloads, so drafts, WebRTC signalling and ascii frames all pass through
// the same relay and disappear when the room empties.
//
// Changes from upstream: all room state is guarded by one mutex, the send
// channel is closed exactly once, sends never block the relay, and messages
// from users that have not joined a room are dropped instead of panicking.
//
// Keepalive: a client may send {"type":"cmd","data":"{\"action\":\"ping\"}"}.
// The relay answers {"type":"pong"} to that client only and relays nothing.
// A client that is silent for ReadTimeout is dropped, so a phone that lost
// its network does not stay in the room as a person nobody can reach. Before
// its first ping a client gets FirstPing more time (pages ping every 25 s).
//
// One place per tab: a client may send {"action":"client","data":KEY} with a
// key that stays the same while its tab lives (also across reloads). When it
// joins a room where the same key is already in, the old connection gets
// {"type":"replaced"} and is dropped, so a page that was left without
// closing its socket does not show the same person twice.
package rooms

import (
	"bytes"
	"encoding/json"
	"io"
	"log"
	"strconv"
	"sync"
	"time"

	"golang.org/x/net/websocket"
)

const (
	MaxMessageBytes = 64 * 1024
	MaxNameLength   = 255
	sendBuffer      = 256
)

// ReadTimeout is how long a client that pings may stay silent. Clients ping
// every 25 seconds.
var ReadTimeout = 70 * time.Second

// FirstPing is the extra time a client has before its first ping.
var FirstPing = 30 * time.Second

// replacedDelay lets the "replaced" message reach the old connection before
// it is closed.
var replacedDelay = 500 * time.Millisecond

const MaxClientLength = 64

type Room struct {
	Name  string           `json:"name"`
	Users map[string]*User `json:"users"`
}

type Message struct {
	Type string `json:"type,omitempty"`
	Data string `json:"data,omitempty"`
	To   string `json:"to,omitempty"`
	From string `json:"from,omitempty"`
}

type Cmd struct {
	Action string `json:"action"`
	Data   string `json:"data,omitempty"`
}

type User struct {
	Id   string `json:"id"`
	Name string `json:"name"`
	// Client is the key of the tab (see "client" above), never sent out
	Client string          `json:"-"`
	Room   *Room           `json:"-"`
	send   chan Message    `json:"-"`
	ws     *websocket.Conn `json:"-"`
	once   sync.Once       `json:"-"`
}

var (
	mu    sync.Mutex
	rooms = make(map[string]*Room)
)

// The methods below expect mu to be held by the caller.

func (r *Room) Join(u *User) {
	if u.Room != r {
		if u.Room != nil {
			u.Room.Leave(u)
		}
		if u.Client != "" {
			for _, old := range r.Users {
				if old.Client == u.Client {
					r.replace(old)
				}
			}
		}
		u.Room = r
		r.Users[u.Id] = u
		r.SendInfo()
	}
}

// replace takes an older connection of the same tab out of the room, tells
// it why, and closes it a moment later.
func (r *Room) replace(old *User) {
	old.Room = nil
	delete(r.Users, old.Id)
	old.Send(Message{Type: "replaced"})
	go func() {
		time.Sleep(replacedDelay)
		old.close()
	}()
}

func (r *Room) Leave(u *User) {
	u.Room = nil
	delete(r.Users, u.Id)
	if len(r.Users) == 0 {
		delete(rooms, r.Name)
	} else {
		r.SendInfo()
	}
}

func (r *Room) Send(m Message) {
	for _, u := range r.Users {
		u.Send(m)
	}
}

func (r *Room) SendOthers(m Message, sender *User) {
	for _, u := range r.Users {
		if u != sender {
			u.Send(m)
		}
	}
}

func (r *Room) SendPrivateMessage(m Message) {
	if user, ok := r.Users[m.To]; ok {
		user.Send(m)
	}
}

func (r *Room) Info() string {
	var b bytes.Buffer
	s, err := json.Marshal(r)
	if err == nil {
		b.Write(s)
	} else {
		log.Println("failed to marshal room", err)
	}
	return b.String()
}

func (r *Room) SendInfo() {
	r.Send(Message{Type: "info", Data: r.Info()})
}

// Send queues a message without blocking the relay. A client that cannot
// keep up with sendBuffer messages loses the overflow; drafts and frames are
// superseded by the next update anyway.
func (u *User) Send(m Message) {
	if u.send == nil {
		return
	}
	select {
	case u.send <- m:
	default:
		log.Println("dropping message for slow client", u.Id)
	}
}

func (u *User) SendInfo() {
	u.Send(Message{Type: "info", Data: u.Room.Info()})
}

func (u *User) close() {
	u.once.Do(func() {
		mu.Lock()
		if u.Room != nil {
			u.Room.Leave(u)
		}
		close(u.send)
		u.send = nil
		mu.Unlock()
		u.ws.Close()
	})
}

func (u *User) handle(message Message) {
	mu.Lock()
	defer mu.Unlock()

	if message.Type == "cmd" {
		var cmd Cmd
		if err := json.Unmarshal([]byte(message.Data), &cmd); err != nil {
			log.Println("Invalid command", message.Data)
			return
		}
		switch cmd.Action {
		case "leave":
			if u.Room != nil {
				u.Room.Leave(u)
			}
		case "join":
			name := cmd.Data
			if name == "" || len(name) > MaxNameLength {
				return
			}
			room, ok := rooms[name]
			if !ok {
				room = &Room{Name: name, Users: make(map[string]*User)}
				rooms[name] = room
			}
			room.Join(u)
		case "info":
			if u.Room != nil {
				u.SendInfo()
			}
		case "ping":
			u.Send(Message{Type: "pong"})
		case "client":
			if len(cmd.Data) <= MaxClientLength {
				u.Client = cmd.Data
			}
		case "nick":
			if len(cmd.Data) > MaxNameLength {
				return
			}
			u.Name = cmd.Data
			if u.Room != nil {
				u.Room.SendInfo()
			}
		default:
			log.Println("Unknown action", cmd.Action)
		}
		return
	}

	if u.Room == nil {
		return
	}
	message.From = u.Id
	if message.To != "" {
		u.Room.SendPrivateMessage(message)
	} else {
		u.Room.SendOthers(message, u)
	}
}

// isPing tells a keepalive command apart without taking the lock.
func isPing(message Message) bool {
	if message.Type != "cmd" {
		return false
	}
	var cmd Cmd
	return json.Unmarshal([]byte(message.Data), &cmd) == nil && cmd.Action == "ping"
}

func (u *User) reader() {
	keepalive := false
	for {
		if keepalive {
			u.ws.SetReadDeadline(time.Now().Add(ReadTimeout))
		} else {
			u.ws.SetReadDeadline(time.Now().Add(ReadTimeout + FirstPing))
		}
		var message Message
		if err := websocket.JSON.Receive(u.ws, &message); err != nil {
			if err != io.EOF {
				log.Println("invalid message or silent client", err)
			}
			return
		}
		if !keepalive && isPing(message) {
			keepalive = true
		}
		u.handle(message)
	}
}

func (u *User) writer(send chan Message) {
	for m := range send {
		u.ws.SetWriteDeadline(time.Now().Add(5 * time.Second))
		if err := websocket.JSON.Send(u.ws, m); err != nil {
			log.Println("send failed, user disconnected", err)
			go u.close()
			// drain until close() closes the channel
			for range send {
			}
			return
		}
	}
}

func IDChan() <-chan string {
	next := make(chan string)
	id := uint64(time.Now().Unix())
	go func() {
		for {
			next <- strconv.FormatUint(id, 10)
			id++
		}
	}()
	return next
}

var getID = IDChan()

func Handler(ws *websocket.Conn) {
	ws.MaxPayloadBytes = MaxMessageBytes
	send := make(chan Message, sendBuffer)
	u := &User{Id: <-getID, send: send, ws: ws, Room: nil}
	u.Send(Message{Type: "init", Data: u.Id})
	defer u.close()
	go u.writer(send)
	u.reader()
}
