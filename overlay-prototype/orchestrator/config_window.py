from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk


@dataclass
class SessionOptions:
    profile: str
    name: str
    language: str
    max_words: int
    extra_instructions: str


def show_config_window() -> SessionOptions | None:
    root = tk.Tk()
    root.title("Ghost LLM - Session Configuration")
    root.resizable(False, False)

    result = None

    frame = ttk.Frame(root, padding=16)
    frame.grid()

    ttk.Label(frame, text="Profile").grid(row=0, column=0, sticky="w")
    profile = ttk.Combobox(
        frame,
        values=["General assistant", "Cook", "Football player", "Interview candidate"],
        state="readonly",
        width=28,
    )
    profile.current(0)
    profile.grid(row=0, column=1, pady=5)

    ttk.Label(frame, text="Name / Identity").grid(row=1, column=0, sticky="w")
    name = ttk.Entry(frame, width=30)
    name.grid(row=1, column=1, pady=5)

    ttk.Label(frame, text="Language").grid(row=2, column=0, sticky="w")
    language = ttk.Combobox(
        frame,
        values=["Automatic", "Spanish", "English"],
        state="readonly",
        width=28,
    )
    language.current(0)
    language.grid(row=2, column=1, pady=5)

    ttk.Label(frame, text="Maximum words").grid(row=3, column=0, sticky="w")
    max_words = ttk.Spinbox(frame, from_=1, to=1000, width=8)
    max_words.set(150)
    max_words.grid(row=3, column=1, sticky="w", pady=5)

    ttk.Label(frame, text="Additional instructions").grid(
        row=4, column=0, columnspan=2, sticky="w"
    )
    instructions = tk.Text(frame, width=45, height=5)
    instructions.grid(row=5, column=0, columnspan=2, pady=5)

    def start_session():
        nonlocal result

        try:
            word_limit = int(max_words.get())
            if word_limit < 1:
                raise ValueError
        except ValueError:
            return

        result = SessionOptions(
            profile=profile.get(),
            name=name.get().strip(),
            language=language.get(),
            max_words=word_limit,
            extra_instructions=instructions.get("1.0", "end-1c").strip(),
        )
        root.destroy()

    def cancel():
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(10, 0))

    ttk.Button(buttons, text="Cancel", command=cancel).grid(row=0, column=0, padx=5)
    ttk.Button(buttons, text="Start", command=start_session).grid(row=0, column=1)

    root.mainloop()
    return result
