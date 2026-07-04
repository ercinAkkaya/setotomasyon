#!/usr/bin/env python3
"""
Harmonik Miks — Grafik Arayuz
Ses analizi + harmonik siralama + crossfade + opsiyonel video set.
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from config import AppConfig, MixConfig, OutputConfig, VideoConfig
from modules.pipeline import run_pipeline

AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a")
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
APP_TITLE = "Harmonik Miks Otomasyonu"
BG = "#f0f0f0"
ACCENT = "#0078d4"


class HarmonicMixApp(tk.Tk):
    """Ana pencere."""

    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("960x780")
        self.minsize(820, 660)
        self.configure(bg=BG)

        self._track_paths: list[Path] = []
        self._video_paths: list[Path] = []
        self._running = False

        self._apply_theme()
        self._build_ui()

    def _apply_theme(self) -> None:
        style = ttk.Style(self)
        if sys.platform == "win32":
            try:
                style.theme_use("vista")
            except tk.TclError:
                style.theme_use("clam")
        elif sys.platform == "darwin":
            style.theme_use("aqua")
        else:
            style.theme_use("clam")

        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 9))
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=22)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=ACCENT, height=52)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="  Harmonik Miks Otomasyonu",
            bg=ACCENT, fg="white", font=("Segoe UI", 14, "bold"), anchor="w",
        ).pack(side="left", fill="y", padx=8)
        tk.Label(
            header,
            text="Ses miks + video fade gecisleri = tam set  ",
            bg=ACCENT, fg="#cce4f7", font=("Segoe UI", 9), anchor="e",
        ).pack(side="right", fill="y")

        main = ttk.Frame(self, padding=12)
        main.pack(fill="both", expand=True)

        # ── Sol panel ─────────────────────────────────────────────────────
        left = ttk.Frame(main)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        self._build_media_list(
            left, " Sarkilar ", AUDIO_EXT,
            "_track_paths", "track_tree", "track_count_var",
            self._add_audio_files, self._add_audio_folder,
            self._remove_selected_tracks, self._clear_tracks,
        )

        self._build_media_list(
            left, " Videolar (opsiyonel) ", VIDEO_EXT,
            "_video_paths", "video_tree", "video_count_var",
            self._add_video_files, self._add_video_folder,
            self._remove_selected_videos, self._clear_videos,
            pady=(8, 0),
        )

        # ── Sag panel ─────────────────────────────────────────────────────
        right = ttk.Frame(main, width=300)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        out_frame = ttk.LabelFrame(right, text=" Cikti ", padding=8)
        out_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(out_frame, text="Set adi:").grid(row=0, column=0, sticky="w")
        self.output_name_var = tk.StringVar(value="harmonic_mix_output")
        ttk.Entry(out_frame, textvariable=self.output_name_var).grid(row=0, column=1, sticky="ew")

        ttk.Label(out_frame, text="Klasor:").grid(row=1, column=0, sticky="w", pady=4)
        self.output_dir_var = tk.StringVar(value=str(Path("output").resolve()))
        ttk.Entry(out_frame, textvariable=self.output_dir_var).grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Button(out_frame, text="...", width=3, command=self._pick_output_dir).grid(row=1, column=2)

        self.export_audio_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            out_frame, text="Ayrica ses dosyasi (MP3/WAV) uret",
            variable=self.export_audio_var,
        ).grid(row=2, column=0, columnspan=2, sticky="w")

        ttk.Label(out_frame, text="Ses format:").grid(row=3, column=0, sticky="w", pady=2)
        self.format_var = tk.StringVar(value="mp3")
        ttk.Combobox(
            out_frame, textvariable=self.format_var,
            values=["mp3", "wav"], width=10, state="readonly",
        ).grid(row=3, column=1, sticky="w")
        out_frame.columnconfigure(1, weight=1)

        audio_mix = ttk.LabelFrame(right, text=" Ses Crossfade ", padding=8)
        audio_mix.pack(fill="x", pady=(0, 8))
        ttk.Label(audio_mix, text="Min (sn):").grid(row=0, column=0, sticky="w")
        self.cf_min_var = tk.DoubleVar(value=8.0)
        ttk.Spinbox(audio_mix, from_=1, to=30, increment=0.5, textvariable=self.cf_min_var, width=8).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(audio_mix, text="Max (sn):").grid(row=1, column=0, sticky="w", pady=4)
        self.cf_max_var = tk.DoubleVar(value=12.0)
        ttk.Spinbox(audio_mix, from_=1, to=60, increment=0.5, textvariable=self.cf_max_var, width=8).grid(row=1, column=1, sticky="w", padx=4, pady=4)

        video_frame = ttk.LabelFrame(right, text=" Video Gecisleri ", padding=8)
        video_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(video_frame, text="Fade (sn):").grid(row=0, column=0, sticky="w")
        self.vid_cf_var = tk.DoubleVar(value=2.0)
        ttk.Spinbox(video_frame, from_=0.5, to=10, increment=0.5, textvariable=self.vid_cf_var, width=8).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(video_frame, text="Cozunurluk:").grid(row=1, column=0, sticky="w", pady=4)
        self.resolution_var = tk.StringVar(value="1080p")
        ttk.Combobox(
            video_frame, textvariable=self.resolution_var,
            values=["1080p", "4k"], width=12, state="readonly",
        ).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(
            video_frame,
            text="1080p önerilir (hızlı, YouTube kalitesi)\n4K = 4x daha yavaş encode",
            font=("Segoe UI", 8),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        ttk.Label(video_frame, text="Video bitince:").grid(row=3, column=0, sticky="w", pady=4)
        self.video_loop_var = tk.StringVar(value="shuffle")
        ttk.Combobox(
            video_frame, textvariable=self.video_loop_var,
            values=["loop", "shuffle"], width=12, state="readonly",
        ).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(
            video_frame,
            text="Videolar yetmezse basa doner veya karistirilir.",
            font=("Segoe UI", 8),
        ).grid(row=4, column=0, columnspan=2, sticky="w")

        overlay_frame = ttk.LabelFrame(right, text=" Metin Katmani ", padding=8)
        overlay_frame.pack(fill="x", pady=(0, 8))
        self.overlay_enabled_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            overlay_frame, text="Ortada metin goster",
            variable=self.overlay_enabled_var,
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(overlay_frame, text="Metin:").grid(row=1, column=0, sticky="w", pady=4)
        self.overlay_text_var = tk.StringVar(value="AFRO HOUSE.")
        ttk.Entry(overlay_frame, textvariable=self.overlay_text_var, width=18).grid(
            row=1, column=1, sticky="ew", pady=4,
        )
        ttk.Label(
            overlay_frame,
            text="Buyuk beyaz bold, ekran ortasi (referans stili)",
            font=("Segoe UI", 8),
        ).grid(row=2, column=0, columnspan=2, sticky="w")
        overlay_frame.columnconfigure(1, weight=1)

        adv = ttk.LabelFrame(right, text=" Gelismis ", padding=8)
        adv.pack(fill="x")
        ttk.Label(adv, text="Seed:").grid(row=0, column=0, sticky="w")
        self.seed_var = tk.StringVar(value="")
        ttk.Entry(adv, textvariable=self.seed_var, width=12).grid(row=0, column=1, sticky="w", padx=4)

        # ── Alt ───────────────────────────────────────────────────────────
        bottom = ttk.Frame(self, padding=(12, 0, 12, 12))
        bottom.pack(fill="both", expand=False)

        row = ttk.Frame(bottom)
        row.pack(fill="x", pady=(0, 8))
        self.start_btn = ttk.Button(
            row, text="Set Olustur", style="Accent.TButton", command=self._start_mix,
        )
        self.start_btn.pack(side="left", padx=(0, 8))
        self.status_var = tk.StringVar(value="Sarki ekleyin. Video opsiyonel.")
        ttk.Label(row, textvariable=self.status_var).pack(side="left")

        self.progress = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 6))

        log_frame = ttk.LabelFrame(bottom, text=" Log ", padding=4)
        log_frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(
            log_frame, height=9, font=("Consolas", 9),
            bg="#1e1e1e", fg="#d4d4d4", wrap="word", state="disabled",
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        sb.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=sb.set)

    def _build_media_list(
        self, parent, title, extensions, paths_attr, tree_attr, count_attr,
        add_files_cmd, add_folder_cmd, remove_cmd, clear_cmd, pady=0,
    ) -> None:
        frame = ttk.LabelFrame(parent, text=title, padding=8)
        frame.pack(fill="both", expand=True, pady=pady)

        btns = ttk.Frame(frame)
        btns.pack(fill="x", pady=(0, 4))
        ttk.Button(btns, text="+ Dosya", command=add_files_cmd).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="Klasor", command=add_folder_cmd).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="Sil", command=remove_cmd).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="Temizle", command=clear_cmd).pack(side="left")

        tree = ttk.Treeview(frame, columns=("name", "path"), show="headings", height=6)
        tree.heading("name", text="Dosya")
        tree.heading("path", text="Konum")
        tree.column("name", width=180)
        tree.column("path", width=240)
        tree.pack(fill="both", expand=True)
        setattr(self, tree_attr, tree)

        count_var = tk.StringVar(value="0 dosya")
        setattr(self, count_attr, count_var)
        ttk.Label(frame, textvariable=count_var).pack(anchor="w", pady=(4, 0))

    # ── Dosya islemleri ─────────────────────────────────────────────────

    def _insert_paths(self, paths: list[Path], store: list[Path], tree: ttk.Treeview, count_var: tk.StringVar, extensions: tuple) -> None:
        added = 0
        for p in paths:
            if p.suffix.lower() not in extensions or p in store:
                continue
            store.append(p)
            tree.insert("", "end", values=(p.name, str(p.parent)))
            added += 1
        count_var.set(f"{len(store)} dosya")
        if added:
            self._log(f"{added} dosya eklendi.")

    def _add_audio_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="Sarki Sec",
            filetypes=[("Ses", "*.mp3 *.wav *.flac *.ogg *.m4a"), ("Tumu", "*.*")],
        )
        if files:
            self._insert_paths([Path(f) for f in files], self._track_paths, self.track_tree, self.track_count_var, AUDIO_EXT)

    def _add_audio_folder(self) -> None:
        folder = filedialog.askdirectory(title="Sarki Klasoru")
        if folder:
            paths = sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT)
            self._insert_paths(paths, self._track_paths, self.track_tree, self.track_count_var, AUDIO_EXT)

    def _remove_selected_tracks(self) -> None:
        self._remove_from_tree(self.track_tree, self._track_paths, self.track_count_var)

    def _clear_tracks(self) -> None:
        self._clear_tree(self.track_tree, self._track_paths, self.track_count_var)

    def _add_video_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="Video Sec",
            filetypes=[("Video", "*.mp4 *.mov *.avi *.mkv *.webm"), ("Tumu", "*.*")],
        )
        if files:
            self._insert_paths([Path(f) for f in files], self._video_paths, self.video_tree, self.video_count_var, VIDEO_EXT)

    def _add_video_folder(self) -> None:
        folder = filedialog.askdirectory(title="Video Klasoru")
        if folder:
            paths = sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT)
            self._insert_paths(paths, self._video_paths, self.video_tree, self.video_count_var, VIDEO_EXT)

    def _remove_selected_videos(self) -> None:
        self._remove_from_tree(self.video_tree, self._video_paths, self.video_count_var)

    def _clear_videos(self) -> None:
        self._clear_tree(self.video_tree, self._video_paths, self.video_count_var)

    def _remove_from_tree(self, tree: ttk.Treeview, store: list[Path], count_var: tk.StringVar) -> None:
        for item in tree.selection():
            name, parent = tree.item(item, "values")
            full = Path(parent) / name
            if full in store:
                store.remove(full)
            tree.delete(item)
        count_var.set(f"{len(store)} dosya")

    def _clear_tree(self, tree: ttk.Treeview, store: list[Path], count_var: tk.StringVar) -> None:
        store.clear()
        for item in tree.get_children():
            tree.delete(item)
        count_var.set("0 dosya")

    def _pick_output_dir(self) -> None:
        folder = filedialog.askdirectory(title="Cikti Klasoru")
        if folder:
            self.output_dir_var.set(folder)

    def _build_config(self) -> AppConfig:
        seed_str = self.seed_var.get().strip()
        seed = int(seed_str) if seed_str.isdigit() else None
        return AppConfig(
            output_dir=Path(self.output_dir_var.get()),
            mix=MixConfig(
                crossfade_min_seconds=self.cf_min_var.get(),
                crossfade_max_seconds=self.cf_max_var.get(),
            ),
            output=OutputConfig(
                format=self.format_var.get(),  # type: ignore[arg-type]
                output_filename=self.output_name_var.get().strip() or "harmonic_mix_output",
                export_audio=self.export_audio_var.get(),
            ),
            video=VideoConfig.for_resolution(
                self.resolution_var.get(),  # type: ignore[arg-type]
                crossfade_seconds=self.vid_cf_var.get(),
                loop_mode=self.video_loop_var.get(),  # type: ignore[arg-type]
                overlay_enabled=self.overlay_enabled_var.get(),
                overlay_text=self.overlay_text_var.get(),
            ),
            random_seed=seed,
        )

    def _start_mix(self) -> None:
        if self._running:
            return
        if not self._track_paths:
            messagebox.showwarning("Uyari", "En az bir sarki ekleyin.")
            return
        if self.cf_min_var.get() > self.cf_max_var.get():
            messagebox.showwarning("Uyari", "Ses crossfade min, max'tan buyuk olamaz.")
            return

        self._running = True
        self.start_btn.configure(state="disabled")
        self.progress["value"] = 0
        self._clear_log()
        self._log("Set olusturuluyor...")
        self.status_var.set("Isleniyor...")

        config = self._build_config()
        thread = threading.Thread(
            target=self._run_pipeline_thread,
            args=(config, list(self._track_paths), list(self._video_paths) or None),
            daemon=True,
        )
        thread.start()

    def _run_pipeline_thread(self, config: AppConfig, tracks: list[Path], videos: list[Path] | None) -> None:
        try:
            result = run_pipeline(
                config,
                file_paths=tracks,
                video_paths=videos,
                log=lambda msg: self.after(0, self._log, msg),
                on_progress=lambda pct, msg: self.after(0, self._set_progress, pct, msg),
            )
            self.after(0, self._on_success, result)
        except Exception as exc:
            self.after(0, self._on_error, str(exc))

    def _on_success(self, result) -> None:
        self._running = False
        self.start_btn.configure(state="normal")
        self.status_var.set("Tamamlandi!")
        msg = f"Set hazir!\n\nSure: {result.duration_str}\n"
        if result.video_output_path:
            msg += f"\nVideo set:\n{result.video_output_path}"
        if result.audio_output_path:
            msg += f"\n\nSes:\n{result.audio_output_path}"
        messagebox.showinfo("Basarili", msg)

    def _on_error(self, error: str) -> None:
        self._running = False
        self.start_btn.configure(state="normal")
        self.progress["value"] = 0
        self.status_var.set("Hata.")
        self._log(f"HATA: {error}")
        messagebox.showerror("Hata", error)

    def _set_progress(self, pct: int, msg: str) -> None:
        self.progress["value"] = pct
        self.status_var.set(msg)

    def _log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")


def main() -> None:
    HarmonicMixApp().mainloop()


if __name__ == "__main__":
    main()
