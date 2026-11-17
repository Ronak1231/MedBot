import os
import sys
import threading
import time
from pathlib import Path
from tkinter import Canvas, Tk, filedialog, messagebox, StringVar, ttk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.ingestion import MAX_UPLOAD_BYTES, index_pdf


def format_elapsed(seconds):
    total_seconds = max(0, int(seconds))
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}"
    return f"{minutes:02}:{seconds:02}"


def upload_pdf_to_neon(pdf_path, database_url):
    if not database_url.strip():
        raise ValueError("Enter your Neon database connection string.")
    if not pdf_path:
        raise ValueError("Choose a PDF file.")

    path = Path(pdf_path)
    if path.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("PDF must be 20 MB or smaller.")
    os.environ["DATABASE_URL"] = database_url.strip()
    return index_pdf(path.name, path.read_bytes())


class PdfUploader:
    def __init__(self, root):
        self.root = root
        self.root.title("Clarity Local PDF Uploader")
        self.root.geometry("680x520")
        self.root.minsize(600, 480)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.started_at = None
        self.timer_after_id = None
        self.database_url = StringVar()
        self.pdf_path = StringVar()
        self.progress_title = StringVar(value="Ready to index")
        self.progress_detail = StringVar(
            value="Choose a PDF to get started. Processing time depends on the file and model setup."
        )
        self.elapsed = StringVar(value="Elapsed 00:00")

        self._configure_styles()
        frame = ttk.Frame(root, style="App.TFrame", padding=28)
        frame.pack(fill="both", expand=True)

        header = ttk.Frame(frame, style="App.TFrame")
        header.pack(fill="x", pady=(0, 22))
        self.orb = Canvas(
            header,
            width=44,
            height=44,
            highlightthickness=0,
            background="#F4F7F4",
        )
        self.orb.pack(side="left", padx=(0, 12))
        self._draw_orb(False)
        heading = ttk.Frame(header, style="App.TFrame")
        heading.pack(side="left", fill="x", expand=True)
        ttk.Label(heading, text="CLARITY  /  LOCAL LIBRARY", style="Eyebrow.TLabel").pack(anchor="w")
        ttk.Label(heading, text="Add a PDF to Clarity", style="Title.TLabel").pack(anchor="w", pady=(3, 0))
        ttk.Label(
            heading,
            text="The PDF stays on this computer; its extracted text and embeddings are saved to Neon.",
            style="Subtitle.TLabel",
            wraplength=555,
        ).pack(anchor="w", pady=(5, 0))

        form = ttk.Frame(frame, style="Card.TFrame", padding=20)
        form.pack(fill="x")
        ttk.Label(form, text="NEON DATABASE CONNECTION STRING", style="Field.TLabel").pack(anchor="w")
        self.database_entry = ttk.Entry(
            form,
            textvariable=self.database_url,
            show="*",
            style="App.TEntry",
        )
        self.database_entry.pack(fill="x", pady=(7, 17), ipady=5)

        ttk.Label(form, text="PDF DOCUMENT", style="Field.TLabel").pack(anchor="w")
        file_row = ttk.Frame(form, style="Card.TFrame")
        file_row.pack(fill="x", pady=(7, 0))
        ttk.Entry(file_row, textvariable=self.pdf_path, state="readonly", style="App.TEntry").pack(
            side="left", fill="x", expand=True, ipady=5
        )
        ttk.Button(file_row, text="Choose PDF", command=self.choose_pdf, style="Secondary.TButton").pack(
            side="left", padx=(9, 0), ipady=3
        )

        self.upload_button = ttk.Button(
            frame,
            text="Embed locally and upload",
            command=self.start_upload,
            style="Primary.TButton",
        )
        self.upload_button.pack(anchor="e", pady=(14, 16), ipadx=12, ipady=5)

        progress = ttk.Frame(frame, style="Progress.TFrame", padding=(17, 15))
        progress.pack(fill="x")
        progress_top = ttk.Frame(progress, style="Progress.TFrame")
        progress_top.pack(fill="x")
        progress_copy = ttk.Frame(progress_top, style="Progress.TFrame")
        progress_copy.pack(side="left", fill="x", expand=True)
        ttk.Label(progress_copy, textvariable=self.progress_title, style="ProgressTitle.TLabel").pack(anchor="w")
        ttk.Label(
            progress_copy,
            textvariable=self.progress_detail,
            style="ProgressDetail.TLabel",
            wraplength=430,
        ).pack(anchor="w", pady=(4, 0))
        ttk.Label(progress_top, textvariable=self.elapsed, style="Elapsed.TLabel").pack(
            side="right", padx=(12, 0), anchor="n"
        )
        self.progress_bar = ttk.Progressbar(
            progress,
            mode="indeterminate",
            style="App.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill="x", pady=(13, 0))

        ttk.Label(
            frame,
            text="The connection string is used only while this app is open. Do not share it.",
            style="Footnote.TLabel",
            wraplength=600,
        ).pack(anchor="w", pady=(15, 0))

    def _configure_styles(self):
        self.root.configure(background="#F4F7F4")
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("App.TFrame", background="#F4F7F4")
        style.configure("Card.TFrame", background="#FFFFFF")
        style.configure("Progress.TFrame", background="#EAF4ED")
        style.configure("Title.TLabel", background="#F4F7F4", foreground="#20352F", font=("Segoe UI", 20, "bold"))
        style.configure("Eyebrow.TLabel", background="#F4F7F4", foreground="#648874", font=("Segoe UI", 8, "bold"))
        style.configure("Subtitle.TLabel", background="#F4F7F4", foreground="#78877E", font=("Segoe UI", 9))
        style.configure("Field.TLabel", background="#FFFFFF", foreground="#496052", font=("Segoe UI", 8, "bold"))
        style.configure("Footnote.TLabel", background="#F4F7F4", foreground="#8A978E", font=("Segoe UI", 8))
        style.configure(
            "ProgressTitle.TLabel",
            background="#EAF4ED",
            foreground="#365B49",
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "ProgressDetail.TLabel",
            background="#EAF4ED",
            foreground="#708579",
            font=("Segoe UI", 8),
        )
        style.configure(
            "Elapsed.TLabel",
            background="#EAF4ED",
            foreground="#3F7258",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "App.TEntry",
            fieldbackground="#FFFFFF",
            foreground="#344A40",
            bordercolor="#DCE6DD",
            lightcolor="#DCE6DD",
            darkcolor="#DCE6DD",
            padding=8,
        )
        style.configure(
            "Secondary.TButton",
            background="#FFFFFF",
            foreground="#456A54",
            bordercolor="#DCE6DD",
            font=("Segoe UI", 8, "bold"),
            padding=(12, 7),
        )
        style.map("Secondary.TButton", background=[("active", "#F5FAF6")])
        style.configure(
            "Primary.TButton",
            background="#397A60",
            foreground="#FFFFFF",
            bordercolor="#397A60",
            font=("Segoe UI", 9, "bold"),
            padding=(14, 8),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#2F684F"), ("disabled", "#A9BFB0")],
            bordercolor=[("active", "#2F684F"), ("disabled", "#A9BFB0")],
        )
        style.configure(
            "App.Horizontal.TProgressbar",
            background="#4C9871",
            troughcolor="#D6E8DA",
            bordercolor="#D6E8DA",
            lightcolor="#4C9871",
            darkcolor="#4C9871",
        )

    def _draw_orb(self, active):
        self.orb.delete("all")
        color = "#4B9872" if active else "#7BA88A"
        self.orb.create_oval(5, 5, 39, 39, outline="#CDE3D3", width=1)
        self.orb.create_oval(10, 10, 34, 34, fill="#E5F2E8", outline="")
        self.orb.create_oval(16, 16, 28, 28, fill=color, outline="")

    def choose_pdf(self):
        path = filedialog.askopenfilename(
            title="Choose a PDF",
            filetypes=[("PDF files", "*.pdf")],
        )
        if path:
            self.pdf_path.set(path)

    def close(self):
        if self.upload_button.instate(["disabled"]):
            messagebox.showwarning(
                "Upload in progress",
                "Wait for indexing to finish before closing this window.",
                parent=self.root,
            )
            return
        self.root.destroy()

    def start_upload(self):
        if self.upload_button.instate(["disabled"]):
            return
        database_url = self.database_url.get().strip()
        pdf_path = self.pdf_path.get()
        if not database_url or not pdf_path:
            messagebox.showwarning(
                "Missing information",
                "Enter the Neon connection string and choose a PDF.",
                parent=self.root,
            )
            return
        self.upload_button.state(["disabled"])
        self.progress_title.set("Embedding and uploading")
        self.progress_detail.set(
            "Extracting text, creating embeddings on this computer, and saving them to Neon. "
            "The first run may download the model."
        )
        self.started_at = time.monotonic()
        self.elapsed.set("Elapsed 00:00")
        self._draw_orb(True)
        self.progress_bar.start(12)
        self._update_elapsed()
        threading.Thread(
            target=self._upload,
            args=(pdf_path, database_url),
            daemon=True,
        ).start()

    def _update_elapsed(self):
        if self.started_at is None:
            return
        self.elapsed.set(f"Elapsed {format_elapsed(time.monotonic() - self.started_at)}")
        self.timer_after_id = self.root.after(250, self._update_elapsed)

    def _stop_progress(self):
        if self.started_at is not None:
            self.elapsed.set(f"Elapsed {format_elapsed(time.monotonic() - self.started_at)}")
        self.started_at = None
        if self.timer_after_id is not None:
            self.root.after_cancel(self.timer_after_id)
            self.timer_after_id = None
        self.progress_bar.stop()
        self._draw_orb(False)

    def _upload(self, pdf_path, database_url):
        try:
            result = upload_pdf_to_neon(pdf_path, database_url)
        except Exception as error:
            safe_error = str(error)
            if database_url:
                safe_error = safe_error.replace(database_url, "[connection string redacted]")
            self.root.after(0, self._show_error, safe_error)
        else:
            self.root.after(0, self._show_success, result)

    def _show_error(self, error):
        self._stop_progress()
        self.upload_button.state(["!disabled"])
        self.progress_title.set("Indexing failed")
        self.progress_detail.set("The document was not added. Check the error details and try again.")
        messagebox.showerror("Could not index PDF", error, parent=self.root)

    def _show_success(self, result):
        self._stop_progress()
        self.upload_button.state(["!disabled"])
        self.progress_title.set("Indexing complete")
        self.progress_detail.set(
            f"Added {result['chunks_added']} chunks and skipped "
            f"{result['chunks_skipped']} already indexed chunks."
        )
        messagebox.showinfo("PDF indexed", self.progress_detail.get(), parent=self.root)


def main():
    root = Tk()
    PdfUploader(root)
    root.mainloop()


if __name__ == "__main__":
    main()
