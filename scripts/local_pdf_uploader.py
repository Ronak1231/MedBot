import os
import sys
import threading
from pathlib import Path
from tkinter import Tk, filedialog, messagebox, StringVar, ttk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.ingestion import MAX_UPLOAD_BYTES, index_pdf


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
        self.root.geometry("620x330")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.database_url = StringVar()
        self.pdf_path = StringVar()
        self.status = StringVar(value="Select a PDF and enter your Neon connection string.")

        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Add a PDF to Clarity", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(
            frame,
            text="The PDF is embedded on this computer and its text and vectors are sent to Neon.",
            wraplength=565,
        ).pack(anchor="w", pady=(5, 16))

        ttk.Label(frame, text="Neon database connection string").pack(anchor="w")
        self.database_entry = ttk.Entry(frame, textvariable=self.database_url, show="*", width=82)
        self.database_entry.pack(fill="x", pady=(4, 12))

        ttk.Label(frame, text="PDF file").pack(anchor="w")
        file_row = ttk.Frame(frame)
        file_row.pack(fill="x", pady=(4, 14))
        ttk.Entry(file_row, textvariable=self.pdf_path, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Button(file_row, text="Choose PDF…", command=self.choose_pdf).pack(side="left", padx=(8, 0))

        self.upload_button = ttk.Button(frame, text="Embed locally and upload to Neon", command=self.start_upload)
        self.upload_button.pack(anchor="e")
        ttk.Label(frame, textvariable=self.status, wraplength=565).pack(anchor="w", pady=(14, 0))
        ttk.Label(
            frame,
            text="The connection string is used only while this app is open. Do not share it.",
            wraplength=565,
        ).pack(anchor="w", pady=(10, 0))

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
        self.status.set("Extracting text and creating local embeddings. The first run may download the model.")
        threading.Thread(
            target=self._upload,
            args=(pdf_path, database_url),
            daemon=True,
        ).start()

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
        self.upload_button.state(["!disabled"])
        self.status.set("Upload failed.")
        messagebox.showerror("Could not index PDF", error, parent=self.root)

    def _show_success(self, result):
        self.upload_button.state(["!disabled"])
        self.status.set(
            f"Added {result['chunks_added']} chunks; skipped "
            f"{result['chunks_skipped']} already indexed chunks."
        )
        messagebox.showinfo("PDF indexed", self.status.get(), parent=self.root)


def main():
    root = Tk()
    PdfUploader(root)
    root.mainloop()


if __name__ == "__main__":
    main()
