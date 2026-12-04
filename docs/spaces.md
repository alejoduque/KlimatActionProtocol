# Spaces

A space is a group behind one secret link: chat, shared files, notes that
everyone writes together, voice and video, and the history of each session.
There are no accounts. Whoever has the link is in the group. Make one at
`/spaces/`, or with "open a space for this claim" on a claim page.

## What is in a space

- **The address** is `/spaces/<name>-<token>`. The token (the last 22
  characters) is the key; the name is only to read. "rename" changes the name
  for everyone, and the address bar follows. Links with the token alone or an
  old name still work.
- **Your name.** A new guest writes a name first, in the chat. Then the line
  to write in opens (`>` and a block that blinks). Without a name a person can
  read, but not write, send files or start a session.
- **Microphone and camera.** "allow camera and microphone" asks the browser
  once for both, and then shows a check: a sound meter, and the choice of
  microphone and camera. The devices stay off until the person turns them on
  with their buttons, which are always on the page (the strip at the right,
  the bar at the bottom of a phone). When a device does not start, the strip
  says why and where to allow it, for that system and that browser (Android:
  Settings, Apps, the browser, Permissions; iOS; macOS; Windows; in-app
  windows of WhatsApp or Instagram cannot use devices at all). Each tile has a
  sound meter, so people see that sound arrives; "no connection" on a tile
  means the server needs TURN (see below).
- **The people strip** (wide screens). Drag its left edge to make the cameras
  bigger: when it is wide, the tiles make a gallery, as many columns as fit,
  and grow with the strip. Double-click the edge, or press "fold", to fold it
  to a thin band; "people" opens it again. The width stays in that browser.
- **A colour for each person.** The only colour in KLAP marks people: a
  pastel hairline under their tile, a blinking block where they write in the
  notes (yours too: it is your prompt), and their pixel hand on the board. The
  colour comes from the account of the browser, so it stays the same after a
  reload; when two people here would share one, the later one takes the next
  free colour. Carets and hands go peer to peer and are never kept.
- **The page.** The notes and the documents side by side (one under the other
  on a phone), and the chat as a band under them. Drag a handle, or use the
  arrow keys on it, to change a size; double-click it to fold. "notes only" and
  "documents only" fold the other part. The sizes stay in that browser.
- **Meetings (sessions).** One meeting at a time. Chat, files and notes go
  to the open meeting. Nobody has to start one: when there is no open
  meeting, the notes and the board are ready anyway, and the first person
  who writes (or touches the board) starts a meeting with the date as its
  title. "end the meeting" (in "more") closes it: its notes, files and
  exports stay together, the claim stays, and the next meeting starts on a
  clean page. "meeting" at the top shows earlier ones.
- **The top line.** The name of the space, the meeting, and two menus:
  "save" (notes as .md, meeting as .zip, PDF, everything as .zip, copy all
  as text) and "more" (rename, the secret link, history, the claim on the
  map, files, end the meeting, planned meetings, meeting summaries).
- **Notes.** One text per session, edited by all at once: the claim of the
  session. Each document that someone adds to the open session (a file, a
  text, a link in the chat) gets a line `- [title](#doc-ID)` at the end; a
  click in such a line opens the document. "older versions" shows what was
  saved, and can bring a version back as a new edit (the notes only, not the
  board).
- **The notes are the claim.** On top of the notes is the claim of the
  space: one sentence that the meeting is about. A space without a claim
  asks for one ("make it the claim"), or takes a claim of KLAP by its
  address. The claim and its reasons stay across all the sessions of the
  space; each session has its own notes, and marks the reasons that were
  new or changed in it.
  - A line that starts with a type (`but: …`, `because: …`, `however: …`,
    in the language of the page or in English) becomes a **reason** of the
    claim when you press Enter. `what do we mean by "word"? …` asks about a
    word of the claim (or of the reason above). The notes after that line
    go under the new reason. Each reason has its own notes under it.
  - A reason is a block with the line of its type, as on the claim map.
    Enter saves, Escape drops the change, Tab puts it under the reason
    above, Shift-Tab takes it out one level, Alt+arrows move it among its
    siblings. A click on its type changes the type.
  - The **author** (or a keeper: the owner of the claim, who keeps the
    space, the staff) changes a reason directly. Anyone else who changes
    it makes a **proposal**: it waits under the reason, with "take it" /
    "decline" for the author and "I object" for the others. A proposal
    made in a space is taken by itself after 24 hours when nobody objected
    and the reason did not change meanwhile. Each reason keeps its history
    ("history", "bring it back").
  - Under each reason: **agree / unsure / object** (counts only, never
    who) and **comments**.
  - "write without my name": reasons, comments and proposals show
    "someone". KLAP keeps who wrote it, only to stop abuse.
  - Reasons are **public** on the claim map; plain notes stay in the space.
    A claim made from a space is not listed on KLAP (it is reached by its
    address). The claim map and the space show each other's changes at
    once.
  - "copy all as text" copies the claim, the reasons and the notes.
- **More voices.** In the people strip:
  - "raise my hand" asks for the word; the strip says who has the word and
    who is next, and each tile shows its place. "move on" gives the word to
    the next person.
  - "quiet round" (with a small 8-bit clock counting down from 3:00, also
    in the people strip): three minutes in which everyone writes alone, in a box
    nobody else sees; at the end (or "show all now") everything is shown at
    once: typed lines become reasons, the rest goes to the notes. It gives
    room to people who need time to think, or do not like to interrupt.
  - "not heard yet: …" lists the people who have not written in this
    session, and the next step above the notes suggests asking them.
  Nothing of this is kept on the server.
- **What to do next.** Above the notes are the buttons of the claim map:
  because, but, however, and so, on the contrary, in other words, what do we
  mean by, what if. Each one has the help text of the claim map, and starts a
  new line with its word ("but: "). "what do we mean by" takes the word that
  is selected in the notes. Under the buttons, one line suggests a next step
  from what the notes have now: write what the meeting is for, give a reason,
  write a "but", give a document a role, answer an open question, sum up
  after 45 minutes ("we agree on: "), connect the documents on the board, ask
  someone who has not written yet. "not now" hides a suggestion for the
  session, in that browser.
- **The board.** "notes | board" shows the board of the session instead of
  the notes. Put documents on it ("+ documents", or drag one from the list)
  and cards with words ("+ card"; with text selected in the notes, the card
  takes it). Then connect them: "arrow" draws from one card to another and
  says what the arrow is, with the reason types of the claim map, in their
  lines; "line" draws a hairline by hand; "box" draws a frame; "text" writes
  words; "erase" takes away. "move" moves cards and the board; the wheel or
  two fingers zoom; "fit" shows everything. Every card and every
  drawing has a small hand in its corner: drag the hand to move it, with
  any tool. Everyone sees the board at once,
  like the notes, and it is saved with them. Undo takes back only your own
  changes.
- **Documents.** Files, screenshots, PDFs, links, texts and meeting summaries,
  as nodes of the notes, like reasons of a claim: each says what it does for
  the notes with the reason types of the claim map (because, but, however, and
  so...), drawn in their lines. A document opens in place, with its type,
  "show to everyone", "cite in notes", the file or text, edit and history.
  Texts and summaries can be edited, and each edit stays in their history.
- **Chat.** Write, drop files, paste a screenshot anywhere on the page, or use
  "+ files". Links in a message also go to the documents. KLAP never opens
  them. Folded, the band says how many messages are new, and the last one.
- **Categories** belong to the space. KLAP suggests some (dashed, "+ word"): the
  host of a link, categories that share a word with the item, and words that a
  text repeats. There is no AI on the server, and people decide. PDF contents
  are not read.
- **Reading together.** Open a document and select "show to everyone". Pictures
  and PDFs show in the page, other types are downloaded. Page-by-page following
  of a PDF does not exist yet.
- **Taking it home.** "export .md" gives a session as one Markdown file, with no
  addresses of KLAP in it (they carry the token). "download .zip" gives the
  session as a folder: `session.md` whose links open the files and texts next
  to it, `links.md` with every address shared (who, when, chat or documents),
  `files/` and `texts/`, and `board.svg` (the drawing of the board).
  "download all (.zip)" has every session of the space. "PDF" opens the
  session as a page to print, with the board as a drawing on a page of its
  own; choose "Save as PDF" in the print window. The page has no addresses of
  KLAP in it.
- **Planned meetings.** Plan a meeting (title, date, time, length). Each has
  "Google Calendar" (the event filled in; save it there) and ".ics" for other
  calendars. The calendar of the space (`.../calendar.ics`) can be followed in
  Google Calendar (Other calendars, +, From URL); Google reads it only every
  few hours. The feed and the events carry the secret link. From one hour
  before, "start it now" makes the meeting the session.
- **A date from the notes or the board.** "date …" (after the buttons above
  the notes, and "+ date" on the board) plans a meeting with a title (the
  selected words, or the chosen card), a day, a time and a length. "plan and
  open Google Calendar" opens Google Calendar in the same browser, with the
  meeting filled in: it is saved there with the Google account that is
  signed in on that computer. KLAP has no Google login and sees nothing of
  it. "plan only (.ics)" gives a file for any other calendar. The meeting
  also gets a line in the notes ("meeting: 2027-01-15 18:30 ...") and, from
  the board, a card.

## A group that keeps spaces (ParaNarra)

A group, for example ParaNarra, keeps spaces: its members manage them like
their creator, find them again, and bring back what was removed. Members need
a real account (a guest has no password); they get no staff rights.

```sh
python manage.py createsuperuser            # or make the account in /admin
python manage.py space_group ParaNarra --add USERNAME
python manage.py space_group ParaNarra --keep TOKEN   # an existing space
python manage.py space_group ParaNarra                # members and spaces
```

**A door with one password.** A group can also have a door, so its people
need no account of their own: whoever gives the shared password joins the group
with the account of their browser, and keeps their own name (and colour).

```sh
python manage.py space_group ParaNarra --door paranarra --password PASSWORD --main new
python manage.py space_group ParaNarra --main TOKEN    # another main space
python manage.py space_group ParaNarra --password NEW  # a new password
```

- The door is `/spaces/door/<slug>/`; ParaNarra also has the short `/paranarra`.
  It asks for a name and the password, then goes to the main space. Only the
  hash of the password is kept. After 10 wrong passwords from one address it
  waits 10 minutes (per server process: the cache is in memory).
- **Branches.** In the main space, each planned meeting gets a space of its
  own, "title :: date", kept by the same group, with the same claim. The
  meeting is in the calendar of both spaces, and its Google Calendar link and
  .ics lead to the branch. The branch shows "← ParaNarra" to members only, so
  a guest of one meeting does not get the link of the main space.
  `/spaces/group/<id>/` shows the branches under the main space.

- Members log in at `/login`. `/spaces/group/<id>/` lists the spaces of the
  group with their links, activity, documents, removed ones and "download all
  (.zip)"; only members see it.
- A new space can be made for the group (the form at `/spaces/`), and in a
  space a member can "keep under" the group, or let go.
- In a space they keep, members see "removed documents" (under "find") and can
  "bring it back", with its file. Their "download all (.zip)" also has
  `removed/`. Older versions of notes and texts come back from their history.
- In `/admin`: Spaces, Items (filter "removed", actions "bring back" and
  "remove"), and the history, sessions and versions to read. Only a superuser
  can delete stored files for good.

## Meeting summaries with Muesli

[Muesli](https://github.com/Muesli-HQ/muesli) (free software, MIT) is a note
taker that each person installs on their own Mac with Apple Silicon (macOS
14.2 or newer). It records the sound of the computer and writes the words on
the computer, without a bot in the call. No part of it runs on the KLAP server,
and KLAP cannot start it or see it. The panel "meeting summaries with Muesli"
guides people through it:

1. Install it (`brew install --cask muesli`, or the download), choose a local
   model for summaries (Ollama or LM Studio) if nothing should leave the
   computer, and check in a test call that it hears the other people.
2. Ask everyone, then press "I'm taking notes". All people in the space see
   this, also those who arrive later, and it stays in the history. It is a
   statement by that person: KLAP cannot check it.
3. Export the meeting as Markdown and drop or paste it in the panel, or paste
   what the command line gives:

   ```sh
   muesli-cli meetings get MEETING_ID | pbcopy
   ```

   Its JSON (`data.formattedNotes`, `data.rawTranscript`) becomes the same
   summary as the Markdown. Any other text works too: then it is the summary.

Transcripts have the exact words of everyone, so they stay out unless the
person selects the box. Bringing the same meeting again (the same `- ID:` in
the Markdown, or the same Muesli id) updates its summary, with history. There
is no webhook: a summary only arrives when a person brings it.

## How it is built

```
browser ── HTTPS ──────────► Django        spaces, chat, files, notes, history
   ├─── WebSocket /_rooms ─► klap-realtime "look again", notes edits, signalling
   └─── WebRTC (mesh) ─────► browsers      voice, video, ascii, carets, hands
```

- `web/spaces/` is the Django app. `static/js/assembly/space.js` is the page.
- The relay is the one of the live map (`realtime/`). The
  room name has the secret token, so a new link is also a new room.
- `static/js/assembly/pad.js` merges the notes in the browsers with
  [Yjs](https://github.com/yjs/yjs) (`static/js/lib/`; the build command is at
  the top of that file). The server cannot merge: one browser sends it the
  merged state after 30 seconds without edits.
- `static/js/assembly/board.js` is the board. It lives in the same Yjs doc as
  the notes (the maps `board-cards` and `board-shapes`), so it goes, is
  repaired and is saved with them. The browser also sends the board as JSON
  (`PadRevision.board`); `web/spaces/board.py` makes the SVG of the .zip and
  the print page from that JSON, never from SVG sent by a browser.
- `static/js/assembly/moves.js` is the row of buttons and the next step above
  the notes.
- `static/js/assembly/outline.js` is the claim with its reasons in the notes.
  The reasons are rows on the server (`premises/reasons.py`, the same code as
  the claim map: positions, versions, history, proposals, comments, signals);
  the notes under each reason are texts of the Yjs doc of the session
  (`notes:<id>`), saved in `PadRevision.slots`. The space listens to the room
  of the claim map with a `Room` in listen mode (no tile, no call).
- `static/js/assembly/together.js` is the hand, the queue and the quiet round.

## Install on the server

A new install with `deploy-wizard.sh` does this. On a server from before
spaces, after `git pull`, `migrate` and `collectstatic`, run once:

```sh
sudo bash web/spaces/install.sh
```

The files are in `space_files/` in the checkout, or in `MEDIA_ROOT` if you
change it. **Add that directory to your backups**, and watch the disk. By hand,
nginx needs this, and `SPACE_FILES_ACCEL = '/_space_files/'` in
`settings_local.py`:

```nginx
location /_space_files/ {
    internal;
    alias /home/klap/app/space_files/;
}
```

## Limits and responsibilities

Settings, with their defaults: `SPACE_MAX_FILE_BYTES` (20 MB; also change
`client_max_body_size` in nginx), `SPACE_MAX_BYTES` (200 MB per space),
`SPACE_MAX_TEXT`, `SPACE_CREATE_PER_HOUR`, `SPACE_UPLOADS_PER_HOUR`,
`SPACE_MESSAGES_PER_HOUR`.

- **Calls need a TURN server**, between networks and often also on one wifi.
  Run `sudo bash realtime/coturn/install.sh HOST`; see "Before a workshop" in
  [live.md](live.md). Chat, files and notes work without one.
- **A link that leaks opens the space** until someone makes a new one. Only the
  person who made the space, its group, or staff, can do that. A guest who
  loses their browser cookie loses that power, so ask the group or staff.
- **Guests can upload to your server.** Accepted types: PNG, JPEG, GIF, WebP,
  PDF, text, Markdown, CSV, OpenDocument and Office files, checked by their
  content. To delete a stored file for good: admin, Spaces, Items, "Delete the
  stored files of these items". A removed file stays on the disk, and counts
  in the quota, until then.
