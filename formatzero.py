"""FormatZero — Universal Offline File Converter.

Clean, native-style desktop utility for batch converting images, PDFs, audio,
and video offline without ads, file-size limits, or cloud uploads.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image
from pypdf import PdfReader, PdfWriter

APP_NAME = "FormatZero"
APP_VERSION = "1.0.0"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".ico"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma", ".opus"}
PDF_EXTS = {".pdf"}

OUTPUT_FORMATS = [
    "JPG (Image)",
    "PNG (Image)",
    "WEBP (Image)",
    "BMP (Image)",
    "ICO (Image)",
    "PDF (from Image)",
    "PDF Compressed (from PDF)",
    "TXT (Extract PDF Text)",
    "MP4 (Video — requires FFmpeg)",
    "MP4 Small / WhatsApp (requires FFmpeg)",
    "MKV (Video — requires FFmpeg)",
    "WEBM (Video — requires FFmpeg)",
    "GIF (from Video — requires FFmpeg)",
    "MP3 (Audio — requires FFmpeg)",
    "WAV (Audio — requires FFmpeg)",
    "M4A (Audio — requires FFmpeg)",
]


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def fmt_size(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def unique_out_path(out_dir: Path, stem: str, ext: str) -> Path:
    candidate = out_dir / f"{stem}{ext}"
    if not candidate.exists():
        return candidate
    i = 1
    while True:
        alt = out_dir / f"{stem}_{i}{ext}"
        if not alt.exists():
            return alt
        i += 1


def convert_single_file(
    src: Path,
    out_dir: Path,
    target_label: str,
    quality: int = 85,
    max_width: int = 0,
    strip_exif: bool = True,
) -> Path:
    """Convert one file according to target_label and return the output Path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower()

    # Image conversions via Pillow
    if target_label in ("JPG (Image)", "PNG (Image)", "WEBP (Image)", "BMP (Image)", "ICO (Image)", "PDF (from Image)"):
        if ext not in IMAGE_EXTS:
            raise ValueError(f"{src.name} is not a supported image file.")
        fmt_map = {
            "JPG (Image)": (".jpg", "JPEG"),
            "PNG (Image)": (".png", "PNG"),
            "WEBP (Image)": (".webp", "WEBP"),
            "BMP (Image)": (".bmp", "BMP"),
            "ICO (Image)": (".ico", "ICO"),
            "PDF (from Image)": (".pdf", "PDF"),
        }
        out_ext, pil_fmt = fmt_map[target_label]
        dest = unique_out_path(out_dir, src.stem, out_ext)

        with Image.open(src) as img:
            if max_width > 0 and img.width > max_width:
                ratio = max_width / float(img.width)
                new_h = max(1, int(img.height * ratio))
                img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

            if pil_fmt in ("JPEG", "PDF", "BMP") and img.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[-1])
                img = bg
            elif pil_fmt in ("JPEG", "PDF", "BMP"):
                img = img.convert("RGB")

            if strip_exif:
                clean = Image.new(img.mode, img.size)
                clean.putdata(list(img.getdata()))
                img = clean

            save_kwargs = {}
            if pil_fmt in ("JPEG", "WEBP"):
                save_kwargs["quality"] = max(10, min(100, quality))
            if pil_fmt == "JPEG":
                save_kwargs["optimize"] = True
            img.save(str(dest), pil_fmt, **save_kwargs)
        return dest

    # PDF conversions via pypdf
    if target_label == "PDF Compressed (from PDF)":
        if ext not in PDF_EXTS:
            raise ValueError(f"{src.name} is not a PDF file.")
        dest = unique_out_path(out_dir, f"{src.stem}_compressed", ".pdf")
        reader = PdfReader(str(src))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        for page in writer.pages:
            page.compress_content_streams()
        writer.compress_identical_objects()
        with dest.open("wb") as fh:
            writer.write(fh)
        return dest

    if target_label == "TXT (Extract PDF Text)":
        if ext not in PDF_EXTS:
            raise ValueError(f"{src.name} is not a PDF file.")
        dest = unique_out_path(out_dir, src.stem, ".txt")
        reader = PdfReader(str(src))
        chunks = [page.extract_text() or "" for page in reader.pages]
        dest.write_text("\n\n".join(chunks), encoding="utf-8")
        return dest

    # Audio / Video conversions via FFmpeg
    if not has_ffmpeg():
        raise RuntimeError("FFmpeg was not found on PATH. Install FFmpeg to convert audio/video files.")

    if ext not in VIDEO_EXTS and ext not in AUDIO_EXTS:
        raise ValueError(f"{src.name} is not a supported audio/video file.")

    if target_label.startswith("MP4 Small"):
        dest = unique_out_path(out_dir, f"{src.stem}_small", ".mp4")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-vcodec", "libx264", "-crf", "28", "-preset", "fast", "-acodec", "aac", "-b:a", "128k", str(dest)]
    elif target_label.startswith("MP4"):
        dest = unique_out_path(out_dir, src.stem, ".mp4")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-c:v", "libx264", "-crf", "22", "-c:a", "aac", str(dest)]
    elif target_label.startswith("MKV"):
        dest = unique_out_path(out_dir, src.stem, ".mkv")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-c", "copy", str(dest)]
    elif target_label.startswith("WEBM"):
        dest = unique_out_path(out_dir, src.stem, ".webm")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-c:a", "libopus", str(dest)]
    elif target_label.startswith("GIF"):
        dest = unique_out_path(out_dir, src.stem, ".gif")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-vf", "fps=12,scale=480:-1:flags=lanczos", str(dest)]
    elif target_label.startswith("MP3"):
        dest = unique_out_path(out_dir, src.stem, ".mp3")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-vn", "-acodec", "libmp3lame", "-q:a", "2", str(dest)]
    elif target_label.startswith("WAV"):
        dest = unique_out_path(out_dir, src.stem, ".wav")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-vn", str(dest)]
    elif target_label.startswith("M4A"):
        dest = unique_out_path(out_dir, src.stem, ".m4a")
        cmd = ["ffmpeg", "-y", "-i", str(src), "-vn", "-c:a", "aac", "-b:a", "192k", str(dest)]
    else:
        raise ValueError(f"Unsupported target format: {target_label}")

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip().splitlines()[-1] if proc.stderr else "FFmpeg failed.")
    return dest


class FormatZeroApp:
    BG = "#f3f3f3"
    SURFACE = "#ffffff"
    BORDER = "#d1d5db"
    TEXT = "#111827"
    MUTED = "#4b5563"
    ACCENT = "#0067c0"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{APP_NAME} {APP_VERSION}")
        self.root.geometry("820x560")
        self.root.minsize(720, 480)
        self.root.configure(bg=self.BG)

        self.files: list[Path] = []
        self.out_dir = Path.home() / "Downloads" / "FormatZero"
        self.converting = False

        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            style.theme_use("clam")

        style.configure("TFrame", background=self.BG)
        style.configure("TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 9))
        style.configure("Primary.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 5))
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 9))

        # Top toolbar
        toolbar = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Add Files...", command=self._add_files).pack(side="left")
        ttk.Button(toolbar, text="Remove Selected", command=self._remove_selected).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Clear List", command=self._clear_all).pack(side="left")

        ff_text = "FFmpeg: Detected" if has_ffmpeg() else "FFmpeg: Not installed (Images & PDFs work)"
        ttk.Label(toolbar, text=ff_text, foreground=self.MUTED).pack(side="right")

        # File queue table
        table_frame = ttk.Frame(self.root, padding=(12, 4))
        table_frame.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(table_frame, columns=("name", "size", "type", "status"), show="headings")
        self.tree.heading("name", text="File Name")
        self.tree.heading("size", text="Size")
        self.tree.heading("type", text="Type")
        self.tree.heading("status", text="Status")
        self.tree.column("name", width=340)
        self.tree.column("size", width=90, anchor="e")
        self.tree.column("type", width=80, anchor="center")
        self.tree.column("status", width=230)

        sb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # Conversion settings panel
        settings = ttk.LabelFrame(self.root, text="Output Settings", padding=10)
        settings.pack(fill="x", padx=12, pady=8)

        row1 = ttk.Frame(settings)
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="Convert to:").pack(side="left")
        self.fmt_var = tk.StringVar(value=OUTPUT_FORMATS[0])
        ttk.Combobox(row1, textvariable=self.fmt_var, values=OUTPUT_FORMATS, state="readonly", width=36).pack(side="left", padx=8)

        ttk.Label(row1, text="Quality:").pack(side="left", padx=(12, 4))
        self.quality_var = tk.IntVar(value=85)
        ttk.Spinbox(row1, from_=10, to=100, textvariable=self.quality_var, width=5).pack(side="left")

        ttk.Label(row1, text="Max Width (px, 0=keep):").pack(side="left", padx=(12, 4))
        self.maxw_var = tk.IntVar(value=0)
        ttk.Entry(row1, textvariable=self.maxw_var, width=6).pack(side="left")

        self.exif_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row1, text="Strip EXIF", variable=self.exif_var).pack(side="right")

        row2 = ttk.Frame(settings)
        row2.pack(fill="x")
        ttk.Label(row2, text="Output folder:").pack(side="left")
        self.out_var = tk.StringVar(value=str(self.out_dir))
        ttk.Entry(row2, textvariable=self.out_var).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row2, text="Browse...", command=self._choose_out_dir).pack(side="left")

        # Bottom action bar
        bottom = ttk.Frame(self.root, padding=(12, 4, 12, 10))
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.convert_btn = ttk.Button(bottom, text="Convert All", style="Primary.TButton", command=self._start_convert)
        self.convert_btn.pack(side="right")

        self.status_var = tk.StringVar(value="Ready.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w", padding=(10, 3))
        status_bar.pack(fill="x", side="bottom")

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(title="Select files to convert")
        for p_str in paths:
            p = Path(p_str)
            if p in self.files:
                continue
            self.files.append(p)
            self.tree.insert("", "end", iid=str(p), values=(p.name, fmt_size(p.stat().st_size), p.suffix.upper().lstrip("."), "Queued"))
        self.status_var.set(f"{len(self.files)} file(s) in queue.")

    def _remove_selected(self) -> None:
        for iid in self.tree.selection():
            p = Path(iid)
            if p in self.files:
                self.files.remove(p)
            self.tree.delete(iid)
        self.status_var.set(f"{len(self.files)} file(s) in queue.")

    def _clear_all(self) -> None:
        self.files.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.progress["value"] = 0
        self.status_var.set("Queue cleared.")

    def _choose_out_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(self.out_dir))
        if chosen:
            self.out_dir = Path(chosen)
            self.out_var.set(chosen)

    def _start_convert(self) -> None:
        if self.converting:
            return
        if not self.files:
            messagebox.showinfo(APP_NAME, "Add at least one file to convert.")
            return
        self.out_dir = Path(self.out_var.get().strip())
        self.converting = True
        self.convert_btn.configure(state="disabled")
        self.progress["maximum"] = len(self.files)
        self.progress["value"] = 0

        threading.Thread(target=self._run_batch, daemon=True).start()

    def _run_batch(self) -> None:
        target = self.fmt_var.get()
        quality = int(self.quality_var.get() or 85)
        max_w = int(self.maxw_var.get() or 0)
        strip_exif = self.exif_var.get()
        ok_count = 0

        for idx, path in enumerate(list(self.files), start=1):
            self.root.after(0, lambda p=path: self.tree.set(str(p), "status", "Converting..."))
            try:
                out = convert_single_file(path, self.out_dir, target, quality, max_w, strip_exif)
                ok_count += 1
                self.root.after(0, lambda p=path, o=out: self.tree.set(str(p), "status", f"Done -> {o.name}"))
            except Exception as exc:
                self.root.after(0, lambda p=path, e=str(exc): self.tree.set(str(p), "status", f"Error: {e[:45]}"))
            self.root.after(0, lambda v=idx: self.progress.configure(value=v))

        def finish() -> None:
            self.converting = False
            self.convert_btn.configure(state="normal")
            self.status_var.set(f"Finished: {ok_count} of {len(self.files)} file(s) converted to {self.out_dir}")

        self.root.after(0, finish)


def main() -> None:
    root = tk.Tk()
    FormatZeroApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
