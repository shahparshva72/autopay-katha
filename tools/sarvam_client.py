import os

from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()

SARVAM_CHAT_MODEL = "sarvam-105b"


def get_client() -> SarvamAI:
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not set")
    return SarvamAI(api_subscription_key=api_key, timeout=30)


def chat_text(prompt: str, max_tokens: int) -> str:
    response = get_client().chat.completions_v2(
        model=SARVAM_CHAT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
        temperature=0,
        reasoning_effort="none",
    )
    content = response.choices[0].message.content
    return content or ""


def short_chat_completion(prompt: str, max_tokens: int = 8) -> str:
    return chat_text(prompt, max_tokens)


def speak(text: str, language_code: str, speaker: str) -> str:
    response = get_client().text_to_speech.convert(
        text=text,
        language_code=language_code,
        model="bulbul:v4-flash",
        speaker=speaker,
        output_audio_codec="mp3",
        enable_preprocessing=True,
    )
    return response.audios[0]
