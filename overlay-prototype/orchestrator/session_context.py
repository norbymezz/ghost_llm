from orchestrator.config_window import SessionOptions


FIXED_INSTRUCTIONS = (
    "You are a helpful AI assistant. "
    "Follow the user's instructions while respecting these system rules. "
)


PROFILES = {
    "General assistant": "Act as a general-purpose assistant.",
    "Cook": "Act as an experienced cook and culinary advisor.",
    "Football player": "Act as a professional football player.",
    "Interview candidate": "Act as a candidate answering interview questions.",
}


def build_system_context(options: SessionOptions) -> str:
    parts = [
        FIXED_INSTRUCTIONS,
        PROFILES[options.profile],
    ]

    if options.name:
        parts.append(f"Your name or identity is: {options.name}.")

    if options.language == "Automatic":
        parts.append("Reply in the same language as the user's input.")
    else:
        parts.append(f"Always reply in {options.language}.")

    parts.append(f"Use no more than {options.max_words} words.")

    if options.extra_instructions:
        parts.append(f"Additional instructions: {options.extra_instructions}")

    return " ".join(parts)
