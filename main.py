"""
main.py
Command-line chat loop for ChronoBot.

Usage:
    python main.py                 # starts/resumes the "default" session
    python main.py --session work  # named sessions get separate memory threads
"""

import argparse
import logging

from dotenv import load_dotenv

load_dotenv()  # must happen before importing agent, which reads env vars at import time

# Cosmetic: silences a harmless internal LangChain tracer warning that fires
# with Gemini's content-block message format ("'dict' object has no attribute
# 'type'"). It's caught internally and never affects the actual response.
logging.getLogger("langchain_core.callbacks").setLevel(logging.ERROR)
logging.getLogger("langchain_core.tracers").setLevel(logging.ERROR)

import database as db
from agent import build_agent


def extract_text(output) -> str:
    """Normalize agent output to plain text.

    Some providers (notably Gemini via langchain-google-genai) return message
    content as a list of content blocks, e.g.
        [{'type': 'text', 'text': '...', 'extras': {...}}]
    instead of a plain string. This flattens either shape into plain text.
    """
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        parts = []
        for block in output:
            if isinstance(block, dict):
                if block.get("type") == "text" and "text" in block:
                    parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts) if parts else str(output)
    return str(output)


def main():
    parser = argparse.ArgumentParser(description="Chat with ChronoBot")
    parser.add_argument(
        "--session", default="default", help="Session/thread ID for conversation memory"
    )
    args = parser.parse_args()

    db.init_db()  # ensure tasks/reminders tables exist
    agent = build_agent()

    print("ChronoBot is ready. Type 'exit' or 'quit' to stop.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        result = agent.invoke(
            {"input": user_input},
            config={"configurable": {"session_id": args.session}},
        )
        print(f"ChronoBot: {extract_text(result['output'])}\n")


if __name__ == "__main__":
    main()