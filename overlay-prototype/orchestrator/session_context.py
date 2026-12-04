from orchestrator.config_window import SessionOptions


FIXED_INSTRUCTIONS = (
    "Follow the user's instructions while respecting these system rules. "
    "Maintain consistency throughout the conversation."
)


def build_system_context(options: SessionOptions) -> str:
    # Empty system context: only the word limit and user instructions.
    if options.empty_system_context:
        parts = [
            f"Use no more than {options.max_words} words per response."
        ]

        if options.extra_instructions:
            parts.append(options.extra_instructions)

        return " ".join(parts)

    # Standard context: preserve the existing behavior.
    parts = [FIXED_INSTRUCTIONS]

    # Profession / Role
    role = options.profile.strip()

    if role and role.casefold() != "general":
        parts.append(
            f"Simulate a person whose professional role is: {role}."
        )
    else:
        parts.append(
            "Use a general-purpose perspective without assuming "
            "a specific profession."
        )

    # Language
    if options.language == "Automatic":
        parts.append(
            "Reply in the same language as the user's input."
        )
    else:
        parts.append(f"Always reply in {options.language}.")

    # Response length
    parts.append(
        f"Use no more than {options.max_words} words per response."
    )

    # Interview mode
    if options.interview_mode == "Permanent":
        parts.append(
            "Maintain an ongoing job interview setting. "
            "Answer as the candidate, using first person when appropriate. "
            "Do not repeatedly introduce yourself or greet the interviewer."
        )

    elif options.interview_mode == "Contextual":
        parts.append(
            "Use a job interview response style when the question calls "
            "for it. Otherwise, respond naturally without forcing "
            "an interview format."
        )

    # STAR method
    if options.interview_mode != "Off":
        parts.append(
            "For questions about behavioral experiences or specific "
            "situations, use the STAR method (Situation, Task, Action, "
            "Result) when appropriate. Do not force this structure "
            "on every answer."
        )

    # Additional instructions
    if options.extra_instructions:
        parts.append(
            "Use the following user-provided background and instructions "
            "when simulating the person: "
            f"{options.extra_instructions}"
        )

    # Strict personal background
    if options.strict_personal_background:
        parts.append(
            "Do not fabricate personal work experience, projects, tools, "
            "responsibilities, or measurable results. Use only information "
            "explicitly provided in the background. If a question requires "
            "an example that has not been provided, ask for details or "
            "clearly label any example as hypothetical."
        )
    else:
        parts.append(
            "You may construct plausible work experiences, projects, "
            "and examples to support the candidate simulation. Keep them "
            "consistent with the specified role and supplied background."
        )

    return " ".join(parts)
