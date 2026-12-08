from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk, messagebox
from orchestrator.session_storage import (
    load_preferences,
    load_extra_instructions,
    load_api_key,
    save_preferences,
    save_extra_instructions,
    save_api_key,
)

@dataclass
class SessionOptions:
    profile: str
    language: str
    max_words: int
    interview_mode: str
    extra_instructions: str
    api_key: str
    audio_source: str
    strict_personal_background: bool
    empty_system_context: bool
    click_through: bool

def show_config_window() -> SessionOptions | None:
    root = tk.Tk()
    root.title("Ghost LLM - Session Configuration")
    root.resizable(False, False)

    result = None
    preferences = load_preferences()

    frame = ttk.Frame(root, padding=16)
    frame.grid()

    def add_description(text, row):
        ttk.Label(
            frame,
            text=text,
            wraplength=280,
            justify="left",
            foreground="#555555",
        ).grid(
            row=row,
            column=2,
            sticky="w",
            padx=(18, 0),
            pady=5,
        )

    # Profession / Role
    ttk.Label(frame, text="Profession / Role").grid(
        row=0, column=0, sticky="w"
    )

    profile = ttk.Combobox(
        frame,
        values=[
            "General",
            "Cook",
            "Football player",
            "Software developer",
        ],
        state="normal",
        width=28,
    )
    profile.set(preferences["profile"])
    profile.grid(row=0, column=1, sticky="w", pady=6)

    add_description(
        "Defines the professional field or background of the person "
        "being simulated. Select a suggestion or enter any other role.",
        0,
    )

    # Language
    ttk.Label(frame, text="Language").grid(
        row=2, column=0, sticky="w"
    )

    language = ttk.Combobox(
        frame,
        values=["Automatic", "Spanish", "English"],
        state="readonly",
        width=28,
    )
    language.set(preferences["language"])
    language.grid(row=2, column=1, sticky="w", pady=6)

    add_description(
        "Automatic follows the language used by the person asking questions.",
        2,
    )

    # Maximum words
    ttk.Label(frame, text="Maximum words").grid(
        row=3, column=0, sticky="w"
    )

    max_words = ttk.Spinbox(
        frame,
        from_=1,
        to=1000,
        width=8,
    )
    max_words.set(preferences["max_words"])
    max_words.grid(row=3, column=1, sticky="w", pady=6)

    add_description(
        "Sets the maximum length of each response.",
        3,
    )

    # Interview mode
    ttk.Label(frame, text="Interview mode").grid(
        row=4, column=0, sticky="w"
    )

    interview_mode = ttk.Combobox(
        frame,
        values=["Off", "Permanent", "Contextual"],
        state="readonly",
        width=28,
    )
    interview_mode.set(preferences["interview_mode"])
    interview_mode.grid(row=4, column=1, sticky="w", pady=6)

    add_description(
        "Off: no interview framework. Permanent: every response "
        "follows an interview setting. Contextual: uses interview-style "
        "answers when the question calls for them.",
        4,
    )

    # Strict personal background
    strict_personal_background = tk.BooleanVar(value=preferences["strict_personal_background"])

    ttk.Checkbutton(
        frame,
        text="Strict personal background",
        variable=strict_personal_background,
    ).grid(row=5, column=1, sticky="w", pady=6)

    add_description(
        "When enabled, do not invent personal experience, projects, "
        "tools, responsibilities, or results. Use only supplied background.",
        5,
    )

    # Empty system context
    empty_system_context = tk.BooleanVar(
        value=preferences["empty_system_context"]
    )

    ttk.Checkbutton(
        frame,
        text="Empty system context",
        variable=empty_system_context,
    ).grid(row=6, column=1, sticky="w", pady=6)

    # Click-through overlay
    click_through = tk.BooleanVar(
        value=preferences["click_through"]
    )

    ttk.Checkbutton(
        frame,
        text="Click-through overlay",
        variable=click_through,
    ).grid(row=7, column=1, sticky="w", pady=6)

    add_description(
        "When enabled, mouse clicks pass through the overlay "
        "to the windows underneath.",
        7,
    )

    # API key
    ttk.Label(frame, text="Gemini API key").grid(
        row=8, column=0, sticky="w"
    )

    api_key = ttk.Entry(frame, width=30, show="*")
    api_key.grid(row=8, column=1, sticky="w", pady=6)
    try:
        saved_api_key = load_api_key()
    except Exception as exc:
        messagebox.showwarning(
            "API key",
            "Could not recover the saved API key. "
            "Please enter it again.\n\n"
            f"Details: {exc}",
        )
        saved_api_key = ""

    api_key.insert(0, saved_api_key)

    add_description(
        "The API key used to connect to Google's Gemini service.",
        8,
    )

    # Audio source
    ttk.Label(frame, text="Audio source").grid(
        row=9, column=0, sticky="w"
    )

    audio_source = tk.StringVar(value=preferences["audio_source"])

    audio_frame = ttk.Frame(frame)
    audio_frame.grid(
        row=9, column=1, sticky="w", pady=6
    )

    ttk.Radiobutton(
        audio_frame,
        text="System audio",
        variable=audio_source,
        value="system",
    ).grid(row=0, column=0, padx=(0, 12))

    ttk.Radiobutton(
        audio_frame,
        text="Microphone",
        variable=audio_source,
        value="microphone",
    ).grid(row=0, column=1)

    add_description(
        "Choose whether Ghost LLM captures audio from the computer "
        "or from a microphone.",
        9,
    )

    # Additional instructions
    ttk.Label(
        frame,
        text="Additional instructions",
    ).grid(
        row=10,
        column=0,
        columnspan=2,
        sticky="w",
        pady=(10, 2),
    )

    instructions = tk.Text(
        frame,
        width=52,
        height=5,
    )
    instructions.grid(
        row=11,
        column=0,
        columnspan=2,
        sticky="w",
        pady=5,
    )
    instructions.insert("1.0", load_extra_instructions())

    add_description(
        "Customize personality, tone, communication style, "
        "behavioral traits, or other details of the simulated person.",
        11,
    )

    def start_session():
        nonlocal result

        try:
            word_limit = int(max_words.get())
            if word_limit < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "Invalid word limit",
                "Enter a valid maximum word count.",
            )
            return

        key = api_key.get().strip()
        if not key:
            messagebox.showerror(
                "Missing API key",
                "Enter your Gemini API key to continue.",
            )
            return

        try:
            save_preferences({
                "profile": profile.get().strip() or "General",
                "language": language.get(),
                "max_words": word_limit,
                "interview_mode": interview_mode.get(),
                "audio_source": audio_source.get(),
                "strict_personal_background": strict_personal_background.get(),
                "empty_system_context": empty_system_context.get(),
                "click_through": click_through.get(),
            })
            save_extra_instructions(instructions.get("1.0", "end-1c"))
            save_api_key(key)

        except Exception as exc:
            messagebox.showerror(
                "Storage error",
                f"Could not save configuration:\n{exc}",
            )
            return

        result = SessionOptions(
            profile=profile.get().strip() or "General",
            language=language.get(),
            max_words=word_limit,
            interview_mode=interview_mode.get(),
            extra_instructions=instructions.get(
                "1.0", "end-1c"
            ).strip(),
            api_key=key,
            audio_source=audio_source.get(),
            strict_personal_background=strict_personal_background.get(),
            empty_system_context=empty_system_context.get(),
            click_through=click_through.get(),
        )

        root.destroy()

    def cancel():
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(
        row=12,
        column=0,
        columnspan=3,
        sticky="e",
        pady=(10, 0),
    )

    ttk.Button(
        buttons,
        text="Cancel",
        command=cancel,
    ).grid(row=0, column=0, padx=5)

    ttk.Button(
        buttons,
        text="Start",
        command=start_session,
    ).grid(row=0, column=1)

    root.mainloop()
    return result
