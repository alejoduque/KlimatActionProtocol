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
- **The page.** The notes and the documents side by side (one under the other
  on a phone), and the chat as a band under them. Drag a handle, or use the
  arrow keys on it, to change a size; double-click it to fold. "notes only" and
  "documents only" fold the other part. The sizes stay in that browser.
- **Sessions.** One meeting at a time. Chat, files and notes go to the open
  session. "history" is the log of what happened.
- **Notes.** One text per session, edited by all at once: the claim of the
  session. Each document that someone adds to the open session (a file, a
  text, a link in the chat) gets a line `- [title](#doc-ID)` at the end; a
  click in such a line opens the document. "older versions" shows what was
  saved, and can bring a version back as a new edit (the notes only, not the
  board).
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
  two fingers zoom; "fit" shows everything. Everyone sees the board at once,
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

## Meeting summaries with anarlog

[Anarlog](https://github.com/fastrepl/anarlog) is a note taker that each person
installs on their own computer. No part of it runs on the KLAP server, and KLAP
cannot start it or see it. The panel "meeting summaries with anarlog" guides
people through it:

1. Install it, and check in a test call that it hears the other people.
2. Ask everyone, then press "I'm taking notes". All people in the space see
   this, also those who arrive later, and it stays in the history. It is a
   statement by that person: KLAP cannot check it.
3. Export the meeting as Markdown and drop or paste it in the panel:

   ```sh
   anarlog meetings export MEETING_ID --format markdown --output meeting.md
   ```

Transcripts have the exact words of everyone, so they stay out unless the
person selects the box. Exporting the same meeting again updates its summary,
with history.

**Automatically, with a webhook.** In anarlog: Settings, Developers, Webhooks.
Add the address from the panel and paste anarlog's secret (`whsec_…`) in the
panel. The address must be `https://`. Events only arrive while anarlog is open;
events from when it is closed are lost. KLAP checks the signature of each
event, and keeps participants' names but not their email addresses.

## How it is built

```
browser ── HTTPS ──────────► Django        spaces, chat, files, notes, history
   ├─── WebSocket /_rooms ─► klap-realtime "look again", notes edits, signalling
   └─── WebRTC (mesh) ─────► browsers      voice, video, ascii

anarlog (on a computer) ── HTTPS, signed ─► Django (optional)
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
