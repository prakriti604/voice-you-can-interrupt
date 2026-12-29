# Chai Point: A Voice You Can Interrupt

Order tea and snacks by talking in the browser. Start speaking while the bot is talking and it stops, drops the reply in progress and answers what you just said.

**Demo video:** https://youtu.be/SV3m8IRVJfw

## Why this project

Voice demos often work only when you wait politely for your turn. Real people interrupt, change their mind and pause to think. This project is built around those moments.

## Features

- Talk in the browser, hear the reply, cut it off mid-sentence
- "mhm" or "okay" does not stop the bot
- Waits when you trail off ("I would also like a...")
- Live order table with price, quantity, amount and total
- WhatsApp-style conversation, with interrupted replies marked
- Start and Stop buttons, live stats, clickable example commands
- Developer panel with stop and reply timings

## Menu

| Item | Price (rupees) |
|---|---|
| Masala chai | 20 |
| Ginger chai | 25 |
| Cold coffee | 60 |
| Veg sandwich | 60 |
| Samosa | 15 |

## Try these

| Say | What happens |
|---|---|
| "One masala chai and two samosas" | Items are added to the cart |
| "What is on the menu?" then "Wait, wait!" | The bot stops mid-sentence |
| "Remove one samosa" | Quantity goes down |
| "Make it ginger chai" | The chai is swapped |
| "What is in my order?" | The cart is read back |
| "Cancel everything" | The cart is emptied |

## Tech stack

| Layer | Used |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Speech to text | Chrome Web Speech API |
| Text to speech | Browser speechSynthesis |
| Voice detection | Web Audio API (mic volume) |
| Backend | Python, FastAPI, Pydantic |
| Model | Google Gemini |

## Project structure

```
index.html        UI, microphone, interruption and pause handling
server.py         API, Gemini call, cart and total checks
requirements.txt  Python packages
.gitignore        Keeps .env out of GitHub
```

## Run it

Needs Python, Chrome, internet, headphones and a Gemini API key.

Create a file named `.env`:

```
GEMINI_API_KEY=your_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Then (Windows PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn server:app --port 8001
```

Open http://localhost:8001 in Chrome and allow the microphone.

## How it works

```
Mic -> Chrome speech recognition -> FastAPI /chat -> Gemini
                                                        |
Speaker <- Chrome speech synthesis <- cart and total checked by code
```

| Part | What happens |
|---|---|
| Interrupt | Speech is cancelled and the request is aborted. The server then closes the Gemini stream. |
| Backchannel | "mhm", "okay", "haan" spoken over the bot do not stop it. |
| Trailing off | Waits longer after words like "the", "and", "um". Replies sooner after "that's all". |
| Silence | After 6 seconds of quiet the bot asks once if you want anything else. |
| Order cart | Gemini reports the items. An item changes only if the user named it (or said "more", "cancel all"). |
| Totals | Calculated and spoken by code, never by the model. |
| Remove and order questions | "Remove one samosa", "what is in my order" are answered by code without calling Gemini. |
| Chat view | Full conversation with interrupted replies marked. Start and Stop buttons. |
| Recovery | Speech recognition is restarted if the mic hears sound but no text arrives. Server errors show in the chat. |
| Memory of interrupts | History keeps what the bot had said, marked `[interrupted]`. |

The bot stops when recognition returns a real word, or after 400 ms of continuous sound.

## Design decisions

**Why does code check the cart?** In testing, the model sometimes added items nobody asked for, spoke a total that did not match the cart, and added a samosa when asked to remove one. So totals, removals and order questions are now handled by code.

**Why 400 ms?** At first any sound stopped the bot after about 100 ms, so "mhm" or a cough could stop it. A 600 ms limit was safer but felt slow (recorded stops of 589 and 601 ms). 400 ms is the current balance.

**Why does the wait time change?** A sentence ending in "a", "the" or "and" is probably unfinished, so the bot waits longer. After "that's all" it replies sooner.

## Measurements

Taken in the browser with `performance.now()` on one Windows laptop.

**Stop time** (voice onset at the mic to the stop command), 8 interruptions:
408, 539, 400, 409, 410, 400, 400, 400 ms. **Median about 404 ms.**

This does **not** include the delay until the speaker is actually silent. That was not measured with an audio recording.

**Reply time** (user goes quiet to bot starts speaking), 11 replies:

| Part | Range | Median |
|---|---|---|
| Listening (silence to request sent) | 1.2 - 2.0 s | 1.5 s |
| Gemini (request to first text, older build) | 0.8 - 3.8 s | 1.9 s |
| Total | 2.6 - 5.2 s | 3.8 s |

These were timed before the server started checking the whole reply before sending it, so current replies may differ. The first 8 were timed before the order cart was added.

## Known limits

- Replies are slow. Browser speech recognition and the model account for most of the delay.
- Loud continuous noise can stop the bot.
- A long pause in the middle of a sentence can send it early.
- A bare "yes" to a suggestion does not add the item. Say its name.
- The model can still misread quantities. The on-screen cart shows what it understood.
- Recognition is set to Indian English.
- Chrome speech recognition can stop responding. The automatic restart may lose the first words.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Speech error: network" | Use Chrome and check the internet connection |
| Bot does not hear you | Allow the microphone and check the Windows input device |
| Bot stops by itself | Use headphones, or raise the mic threshold in the developer panel |
| "Request limit is reached" | Wait, the Gemini quota is used up |
| Port already in use | Stop the old server with Ctrl + C |

## What I would improve next

- Faster replies, by streaming again while still checking the cart
- A dedicated speech-to-text service in place of browser recognition
- Stop time measured from an audio recording, including speaker delay
- Hindi voice input and output
- Automated tests in the repository
