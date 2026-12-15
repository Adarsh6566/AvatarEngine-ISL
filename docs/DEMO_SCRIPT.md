# Demo script: ISL avatar for the dataset provider (about 5 minutes)

**Audience:** the people who provided the ISL data. Not technical.
**Aim:** show what their recordings made possible, be honest about what is not good enough yet, and leave them wanting to help with the next step.
**Where:** everything happens in `learn.html`, using its three tabs: Signs, Studio, Lecture.

Fill the **[brackets]** with your own details before you share.

---

## 1. Before you share (about 10 minutes, do it once, in this order)

**Start four things.** Each in its own terminal, from the project folder:

```bash
npm --prefix frontend run dev
```

```bash
python -m uvicorn backend.app:app --port 8000
```

```bash
.venv/Scripts/python -m uvicorn lecture.app:app --port 8002
```

```bash
python -m offline.studio.server
```

Ollama (the language model) must also be running. The lecture server takes about 20 seconds to be ready.

**Then open `http://localhost:5173/learn.html` and do these four things:**

1. **Warm up the translator.** On the Signs tab type `Good morning teacher` and press Sign. The *first* phrase after starting takes up to 30 seconds while the model loads; after that each phrase takes 1 to 3 seconds. Do not skip this, or your first live phrase will hang on screen.
2. **Load the lecture in advance.** On the Lecture tab choose `lecture/samples/greetings-lecture.webm` and press Transcribe. It takes about a minute. **Do not reload the page afterwards:** the transcript is lost when the page reloads.
3. **Tidy the Studio** (see section 2: decisions only you can make).
4. **Screen-share hygiene.** Full-screen the browser, zoom to 110–125%, close other tabs and chat apps, turn on Do Not Disturb, and use the dark theme (it shows the avatar best).

---

## 2. Fix these first (found while preparing this demo)

| Finding | Why it matters | Suggested fix |
|---|---|---|
| **HAPPY, HELLO and PLEASED in the Studio all contain the same videos.** The Pleased recordings were uploaded to all three (17 of Pleased's 21 clips are flagged "same video as another sign"). | **HAPPY is live and plays the Pleased motion.** If you press *Update sign* on HELLO, the avatar's Hello would become the Pleased motion. | Delete HAPPY and HELLO in the Studio (**Delete sign** moves them to the Studio's `_trash` folder; nothing is erased). Re-add them later with the right recordings. |
| **Pleased shows "Out of date".** | The avatar still plays the original Pleased, and the Studio page looks unfinished. | Open Pleased and press **Update sign**. Wait until it says **Live**. Do this well before the demo. |
| **The count says 62 signs** because HAPPY is counted. | It would otherwise say 61. | Resolved by deleting HAPPY. |

---

## 3. Run of show

| Time | Tab | What you do | Length |
|---|---|---|---|
| 0:00 | Signs | Opening | 0:35 |
| 0:35 | Signs | Live phrases | 1:25 |
| 2:00 | Studio | How a sign gets made | 1:15 |
| 3:15 | Lecture | A real lecture, signed | 1:05 |
| 4:20 | Signs | Closing and ask | 0:40 |

Total about **5:00**. To get nearer 4:00, shorten the phrases section to two phrases and skip the Studio's "Check before relying on it" note.

### 0:00 Opening (Signs tab, avatar on screen)
> "This is an avatar that signs Indian Sign Language. You type a sentence, it signs it. Every sign it performs comes from real recordings of real signers, and a good part of that came from **[provider / dataset name]**. I'll show what it can do now, how new signs are added, and where it still falls short, because that's where I'd value your view."

### 0:35 Live phrases (Signs tab)
All of these were tested and translate completely with the current setup. Say a line, then type the phrase:

1. Click the **Hello** card. *"Each card is one sign. Every one carries a small badge, 'unverified'. That is deliberate. No ISL expert has reviewed these yet, and I'd rather say so than imply they have."*
2. Type `Good morning teacher`. *"A greeting and a person, signed in order."*
3. Type `Mother helps father`. *"The order of who does what matters, and it never gets swapped."*
4. Type `Where is the hospital?` *"Hospital is one of the signs that came straight from your recordings."*
5. Optional: set the speed to **0.5×** and replay. *"Slowed down, you can follow the hands."*

Other phrases that also work well: `Today I eat food`, `Do you understand?`, `Please sit`, `I am hungry`.
If asked about a word it can't sign: type `I am not hungry`. It signs "I" and "No" and says that *hungry* has no sign, instead of guessing. *"It tells you what it can't sign instead of making something up."* (Note: the page does not yet *display* the unsigned words. Say it will.)

### 2:00 How a sign gets made (Studio tab)
Open **Pleased** (it should say **Live** after the fix above).
> "This is how new signs get added. Each sign is many recordings of the same sign. Here there are 21. The system checks each one. Three were rejected, and it says why, in plain words, like 'hands leave the frame too often'. The 18 that passed are averaged into one clean version. The average can look smoother than any single recording."
>
> "Anyone can add a sign: drop the video clips in and the system extracts the motion, checks it, and puts the sign on the avatar. Nothing to press. It does **not** train an AI model; it works from the motion in the recordings."

Point at the **progress bar** (Clips, Motion, Live) and the clip grid.
Optional live moment (adds about 45 seconds): in **New sign**, add three short clips and let it process while you talk about data quality. Rehearse this once before using it, and delete the test sign afterwards.

### 3:15 A real lecture (Lecture tab, already loaded)
> "The same avatar can follow a recorded lecture. It listens to the speech, and the avatar signs along with it. This is a six-minute English lesson."

Press play for about 20 seconds, then click a line in the transcript to jump to it. Point at the tags on the right of each line (HELLO, GOOD_MORNING...).
> "Roughly a third of the words in this lecture have a sign today. That number is limited by how many signs we have. Every sign added raises it. It also copes with long lectures: we tested close to an hour, and it is built for three hours or more."

(That last claim is true of the tests we ran: a 47-minute recording was transcribed completely. Don't say we have tested three hours.)

### 4:20 Closing and ask (back on the Signs tab)
> "To sum up. About sixty signs, built from real recordings, performing on a 3D avatar, with a tool that lets anyone add more. Several signs came from your dataset: **[say which: e.g. 26 single words from ISL500, 3 from INCLUDE]**."
>
> "What would help most, and why: **(1)** footage where the signer's whole upper body and hips are in frame. Most of the clips we received were cropped at the chest, which cost us quality on the hand shapes. **(2)** More than one signer for the same sign, so we can tell the sign from the signer. **(3)** Clips where the sign starts and ends cleanly. **(4)** Someone who knows ISL well enough to review the signs. None of them has been validated yet."

---

## 4. What not to claim (it would not survive a follow-up question)

- **Don't say the AI was "trained".** The avatar replays averaged motion; the Studio does not train a model.
- **Don't say the signs are "validated", "correct" or "production-ready".** They are unverified. Say so; it builds trust.
- **Don't quote accuracy figures.** None of the project's tests measures whether a sign is *correct ISL*.
- **Don't say it recognises signing.** It goes one way: text and speech to signs.
- **Don't say it handles any English.** It signs only the words it has signs for (about 60), and reports the rest.
- **Don't say we have tested three-hour lectures.** The longest real test was 47 minutes.

---

## 5. If something goes wrong

| Problem | What to do |
|---|---|
| A phrase hangs on "Translating…" | Click a vocabulary card instead (it is instant), and say the language model is warming up. |
| The lecture tab shows nothing | You reloaded the page. Say the transcript takes about a minute to generate, and go back to the Signs tab. |
| The Studio tab is missing | The Studio server isn't running. Skip that segment and describe it. |
| The avatar looks frozen in a screen-share | Share the browser *window* and make sure it is the visible, focused window. |

## 6. Privacy note for screen sharing

The Studio shows video previews of real signers' faces, and the Lecture sample is a public video of a teacher. Be sure you're allowed to show them to this audience, and if in doubt, show the Studio without opening the clip previews.
