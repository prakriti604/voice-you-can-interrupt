import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from google import genai
from google.genai import types
from pydantic import BaseModel

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
log = logging.getLogger("uvicorn.error")

PRICES = {"masala chai": 20, "ginger chai": 25, "cold coffee": 60,
          "veg sandwich": 60, "samosa": 15}


def clean_cart(cart: dict) -> dict:
    """Sirf menu wale items, 1 se 20 tak."""
    return {k: min(v, 20) for k, v in cart.items() if k in PRICES and v > 0}


def parse_cart(line: str):
    """'CART: samosa=2, cold coffee=1' -> dict. Galat line par None."""
    if not line.strip().upper().startswith("CART:"):
        return None
    cart = {}
    for part in line.split(":", 1)[1].split(","):
        name, _, qty = part.partition("=")
        if qty.strip().isdigit():
            cart[name.strip().lower()] = int(qty)
    return clean_cart(cart)


def cart_line(cart: dict) -> str:
    total = sum(PRICES[k] * v for k, v in cart.items())
    return "CART " + json.dumps({"items": cart, "prices": {k: PRICES[k] for k in cart}, "total": total}) + "\n"


WORDS = {"masala chai": "masala", "ginger chai": "ginger", "cold coffee": "coffee",
         "veg sandwich": "sandwich", "samosa": "samosa"}


def guard_cart(old: dict, new: dict, said: str) -> dict:
    """Item tabhi badlega jab user ne abhi uska naam liya ho."""
    said = said.lower()
    named = {k for k, w in WORDS.items() if w in said}
    chai = bool(re.search(r"\b(chai|tea)s?\b", said))
    everything = bool(re.search(r"\b(all|everything|cancel)\b", said))
    repeat = bool(re.search(r"\b(more|another|same|again)\b", said))
    removing = bool(re.search(r"\b(remove|delete|cancel)\b", said)) and not re.search(r"\b(add|make|instead)\b", said)
    result = {}
    for item in PRICES:
        before, after = old.get(item, 0), new.get(item, 0)
        is_chai = item.endswith("chai")
        allowed = item in named
        if after > before:      # badhana: naam, ya sirf "chai" / "one more"
            allowed = allowed or (is_chai and chai and not named) or (repeat and before and not named)
        else:                   # ghatana: "make it ginger chai" masala hata sakta hai
            allowed = allowed or everything or (is_chai and (chai or any("chai" in n for n in named)))
        if removing and after > before:
            allowed = False
        result[item] = after if allowed else before
    return clean_cart(result)


NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "to": 2, "too": 2, "three": 3, "four": 4,
           "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def remove_items(cart: dict, said: str):
    """'remove one samosa' code khud karta hai. Return (cart, reply) ya None."""
    said = said.lower()
    if not re.search(r"\b(remove|delete|cancel)\b", said) or re.search(r"\b(add|make|instead|want (?!to))", said):
        return None
    new, done, named = dict(cart), [], False
    for item, word in WORDS.items():
        if word not in said:
            continue
        named = True
        before = cart.get(item, 0)
        pattern = rf"\b(all|\d+|{'|'.join(NUMBERS)})\s+(?:the\s+|of\s+)?(?:(?:masala|ginger|cold|veg)\s+)?{word}"
        found = re.findall(pattern, said)
        qty = found[-1] if found else "1"
        qty = before if qty == "all" else int(NUMBERS.get(qty, qty))
        take = min(qty, before)
        if take:
            new[item] = before - take
            done.append(f"{take} {item}")
    if not named:
        if re.search(r"\b(all|everything)\b|cancel (the |my )?order", said):
            return {}, "I have cancelled your order."
        return None
    new = clean_cart(new)
    if not done:
        return new, "That item is not in your order."
    total = sum(PRICES[k] * v for k, v in new.items())
    return new, f"I removed {' and '.join(done)}. Your total is {total} rupees."


def order_summary(cart: dict, said: str):
    """Order ya total ka sawal: jawab cart se, model se nahi."""
    said = said.lower()
    asking = re.search(r"\b(in my order|my items|did i order|i ordered|total|bill)\b", said)
    changing = re.search(r"\b(add|remove|delete|cancel|make|want (?!to)|more)\b", said)
    if not asking or changing:
        return None
    if not cart:
        return "Your order is empty."
    items = ", ".join(f"{v} {k}" for k, v in cart.items())
    total = sum(PRICES[k] * v for k, v in cart.items())
    return f"You have {items}. Your total is {total} rupees."


def spoken_reply(text: str, total: int, changed: bool, asked: bool) -> str:
    """Model ka bola hua total hata kar code wala total jodo."""
    sentences = re.split(r"(?<=[.?!])\s+", text.strip())
    money = re.compile(r"\{total\}|\btotal\b|comes to|\bbill\b", re.I)
    kept = [x for x in sentences if x and not money.search(x)]
    if changed or asked or len(kept) < len([x for x in sentences if x]):
        kept.insert(1 if kept and not kept[0].endswith("?") else 0,
                    f"Your total is {total} rupees.")
    return " ".join(kept) or "Anything else?"


SYSTEM = """You are the voice order taker at Chai Point. Your words are spoken aloud.
Menu: masala chai 20 rupees, ginger chai 25 rupees, cold coffee 60 rupees,
veg sandwich 60 rupees, samosa 15 rupees.
Rules:
- Reply in 1 or 2 short sentences. No lists, symbols or markdown.
- Say "rupees", never "Rs".
- Sell only menu items.
- The FIRST line of every reply must be the full updated cart, like:
CART: masala chai=1, samosa=2
  Write "CART:" alone if the cart is empty. Then write the spoken reply on the next line.
- The current cart given below is the truth. Change it only for requests not already in it.
- Repeating or confirming an item ("yes, samosa", "two coffees, I said") does NOT add more.
  Add more only if the user clearly asks for another or more.
- "Remove N samosa" means SUBTRACT N from the cart, never add. If N is more than the
  cart has, drop that item. "Remove all" or "cancel" empties it.
- Never say the total or any sum. The system adds the total itself.
- If your last reply ends with [interrupted], the user cut you off. Respond to what they said now.
- Reply in simple English, even if the user mixes in Hindi."""

app = FastAPI()
_client = None


def get_client():
    global _client
    if _client is None:
        _client = genai.Client()  # GEMINI_API_KEY .env se aati hai
    return _client


class Turn(BaseModel):
    role: Literal["user", "model"]
    text: str


class ChatRequest(BaseModel):
    history: list[Turn]
    cart: dict[str, int] = {}


async def reply_stream(history: list[Turn], cart: dict):
    contents = [
        types.Content(role=t.role, parts=[types.Part(text=t.text)]) for t in history
    ]
    cart = clean_cart(cart)
    current = ", ".join(f"{k}={v}" for k, v in cart.items()) or "empty"
    said = history[-1].text if history and history[-1].role == "user" else ""
    stream = None
    reply = ""

    done = remove_items(cart, said)
    if done is None:
        summary = order_summary(cart, said)
        done = (cart, summary) if summary else None
    if done:                            # Gemini ki zaroorat nahi
        yield cart_line(done[0])
        yield done[1]
        log.info("handled by code: %r", said)
        return

    try:
        stream = await get_client().aio.models.generate_content_stream(
            model=MODEL,
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=SYSTEM + "\nCurrent cart: " + current),
        )
        async for chunk in stream:      # jawab chhota hai, poora lekar check karo
            reply += chunk.text or ""
        first, _, rest = reply.strip().partition("\n")
        wanted = parse_cart(first)
        new = cart
        if wanted is None:
            rest = reply
        else:
            new = guard_cart(cart, wanted, said)
            if new != wanted:           # model ne bina maange badla: uski baat mat bolo
                log.info("cart change blocked: said=%r wanted=%s kept=%s", said, wanted, new)
                rest = "Okay. Anything else?" if new == cart else "I have updated your order."
        total = sum(PRICES[k] * v for k, v in new.items())
        asked = bool(re.search(r"\b(total|bill|how much)\b", said, re.I))
        yield cart_line(new)
        yield spoken_reply(rest, total, new != cart, asked)
        log.info("reply complete")
    except asyncio.CancelledError:
        log.info("reply CANCELLED (user interrupted)")
        raise
    except Exception as e:
        log.exception("Gemini error")
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            yield "The Gemini request limit is reached. Please wait and try again."
        else:
            yield "Sorry, I could not connect. Please say that again."
    finally:
        if stream is not None and hasattr(stream, "aclose"):
            await stream.aclose()


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.post("/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(reply_stream(req.history, req.cart), media_type="text/plain")