from tools.sarvam_client import SARVAM_CHAT_MODEL, short_chat_completion


def main() -> None:
    prompt = "Reply with exactly: ok"
    output = short_chat_completion(prompt, max_tokens=8)
    print(f"model={SARVAM_CHAT_MODEL}")
    print(f"output={output}")


if __name__ == "__main__":
    main()
