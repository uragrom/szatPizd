from __future__ import annotations

import json
import os
import queue
import threading
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core.encode import build_ffmpeg_encode_args, default_output_path, ensure_dir
from core.ffmpeg_runner import CancelToken, FfmpegNotFoundError, ffprobe_duration_seconds, run_ffmpeg_with_progress
from core.jobs import EncodeOptions, Job, SplitOptions
from core.presets import AAC_BITRATES_K, FPS_PRESETS, QUALITY_PRESETS, RESOLUTION_PRESETS, X26X_SPEED_PRESETS, pick_preset
from core.splitter import split_by_size_mb, split_by_time


class MainWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Video Toolkit (FFmpeg)")
        self.minsize(980, 620)

        self._events: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._cancel: CancelToken | None = None

        self._settings_path = Path(__file__).resolve().parents[1] / "settings.json"
        self._build_ui()
        self._load_settings()
        self.after(100, self._drain_events)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=10)
        root.pack(fill=tk.BOTH, expand=True)

        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=2)
        root.rowconfigure(0, weight=1)
        root.rowconfigure(1, weight=0)

        left = ttk.LabelFrame(root, text="Очередь файлов", padding=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)

        self.queue_list = tk.Listbox(left, height=12)
        self.queue_list.grid(row=0, column=0, sticky="nsew")

        btns = ttk.Frame(left)
        btns.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        btns.columnconfigure(0, weight=1)
        btns.columnconfigure(1, weight=1)
        btns.columnconfigure(2, weight=1)

        ttk.Button(btns, text="Добавить…", command=self._add_files).grid(row=0, column=0, sticky="ew")
        ttk.Button(btns, text="Удалить", command=self._remove_selected).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(btns, text="Очистить", command=self._clear_queue).grid(row=0, column=2, sticky="ew")

        right = ttk.LabelFrame(root, text="Настройки", padding=10)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)

        # --- variables ---
        # режим работы: encode / split_only
        self.var_job_mode = tk.StringVar(value="encode")

        self.var_codec = tk.StringVar(value="libx264")
        self.var_quality_label = tk.StringVar(value="Среднее")
        self.var_quality_mode = tk.StringVar(value="crf")  # crf|bitrate
        self.var_crf = tk.StringVar(value="23")
        self.var_bitrate_k = tk.StringVar(value="2500")
        self.var_speed = tk.StringVar(value="medium")

        self.var_resolution = tk.StringVar(value="Не менять")
        self.var_custom_w = tk.StringVar(value="")
        self.var_custom_h = tk.StringVar(value="")
        self.var_keep_aspect = tk.BooleanVar(value=True)

        self.var_fps = tk.StringVar(value="Не менять")
        self.var_fps_custom = tk.StringVar(value="")

        self.var_audio_mode = tk.StringVar(value="aac")  # aac|copy|none
        self.var_audio_bitrate = tk.StringVar(value="128 kbps")
        self.var_faststart = tk.BooleanVar(value=True)

        self.var_split_mode = tk.StringVar(value="off")  # off|time|size
        self.var_split_time_s = tk.StringVar(value="600")
        self.var_split_size_mb = tk.StringVar(value="100")

        self.var_output_dir = tk.StringVar(value="")

        # --- layout ---
        row = 0
        grid = ttk.Frame(right)
        grid.grid(row=row, column=0, sticky="nsew")
        grid.columnconfigure(1, weight=1)

        def add_row(label: str, widget: tk.Widget) -> None:
            nonlocal row
            ttk.Label(grid, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))
            widget.grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

        # режим работы
        mode_frame = ttk.Frame(grid)
        ttk.Radiobutton(
            mode_frame,
            text="Сжать (сжатие, опц. разрезать)",
            value="encode",
            variable=self.var_job_mode,
        ).pack(side="top", anchor="w")
        ttk.Radiobutton(
            mode_frame,
            text="Только разделить (без перекодирования)",
            value="split_only",
            variable=self.var_job_mode,
        ).pack(side="top", anchor="w", pady=(2, 0))
        add_row("Режим работы", mode_frame)

        codec_cb = ttk.Combobox(grid, textvariable=self.var_codec, values=["libx264", "libx265"], state="readonly")
        add_row("Кодек", codec_cb)

        quality_cb = ttk.Combobox(
            grid, textvariable=self.var_quality_label, values=list(QUALITY_PRESETS.keys()), state="readonly"
        )
        add_row("Пресет качества", quality_cb)

        mode_frame = ttk.Frame(grid)
        ttk.Radiobutton(mode_frame, text="CRF", value="crf", variable=self.var_quality_mode, command=self._sync_quality_ui).pack(
            side="left"
        )
        ttk.Radiobutton(
            mode_frame, text="Bitrate (kbps)", value="bitrate", variable=self.var_quality_mode, command=self._sync_quality_ui
        ).pack(side="left", padx=(10, 0))
        add_row("Режим качества", mode_frame)

        crf_entry = ttk.Entry(grid, textvariable=self.var_crf, width=8)
        add_row("CRF (меньше=лучше)", crf_entry)

        br_entry = ttk.Entry(grid, textvariable=self.var_bitrate_k, width=10)
        add_row("Битрейт видео, kbps", br_entry)

        speed_cb = ttk.Combobox(grid, textvariable=self.var_speed, values=X26X_SPEED_PRESETS, state="readonly")
        add_row("Скорость (preset)", speed_cb)

        res_cb = ttk.Combobox(grid, textvariable=self.var_resolution, values=list(RESOLUTION_PRESETS.keys()), state="readonly")
        add_row("Разрешение", res_cb)

        custom_frame = ttk.Frame(grid)
        ttk.Entry(custom_frame, textvariable=self.var_custom_w, width=7).pack(side="left")
        ttk.Label(custom_frame, text="x").pack(side="left", padx=4)
        ttk.Entry(custom_frame, textvariable=self.var_custom_h, width=7).pack(side="left")
        ttk.Checkbutton(custom_frame, text="Сохр. пропорции", variable=self.var_keep_aspect).pack(side="left", padx=(12, 0))
        add_row("Своё WxH (опц.)", custom_frame)

        fps_frame = ttk.Frame(grid)
        fps_cb = ttk.Combobox(fps_frame, textvariable=self.var_fps, values=FPS_PRESETS, state="readonly", width=10)
        fps_cb.pack(side="left")
        ttk.Label(fps_frame, text="или").pack(side="left", padx=6)
        ttk.Entry(fps_frame, textvariable=self.var_fps_custom, width=8).pack(side="left")
        ttk.Label(fps_frame, text="FPS").pack(side="left", padx=6)
        add_row("FPS", fps_frame)

        audio_cb = ttk.Combobox(grid, textvariable=self.var_audio_mode, values=["aac", "copy", "none"], state="readonly")
        add_row("Аудио", audio_cb)

        audio_br_cb = ttk.Combobox(
            grid, textvariable=self.var_audio_bitrate, values=list(AAC_BITRATES_K.keys()), state="readonly"
        )
        add_row("AAC битрейт", audio_br_cb)

        add_row("MP4 faststart", ttk.Checkbutton(grid, variable=self.var_faststart))

        split_cb = ttk.Combobox(grid, textvariable=self.var_split_mode, values=["off", "time", "size"], state="readonly")
        add_row("Разделение (off/time/size)", split_cb)

        split_time = ttk.Entry(grid, textvariable=self.var_split_time_s, width=10)
        add_row("Интервал (сек)", split_time)

        split_size = ttk.Entry(grid, textvariable=self.var_split_size_mb, width=10)
        add_row("Размер части (MB)", split_size)

        out_frame = ttk.Frame(grid)
        ttk.Entry(out_frame, textvariable=self.var_output_dir).pack(side="left", fill="x", expand=True)
        ttk.Button(out_frame, text="…", width=3, command=self._pick_output_dir).pack(side="left", padx=(6, 0))
        add_row("Папка вывода", out_frame)

        actions = ttk.Frame(right)
        actions.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.columnconfigure(2, weight=1)

        self.btn_start = ttk.Button(actions, text="Старт", command=self._start)
        self.btn_start.grid(row=0, column=0, sticky="ew")
        self.btn_cancel = ttk.Button(actions, text="Отмена", command=self._cancel_current, state="disabled")
        self.btn_cancel.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(actions, text="Сохранить настройки", command=self._save_settings).grid(row=0, column=2, sticky="ew")

        bottom = ttk.LabelFrame(root, text="Лог", padding=10)
        bottom.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        bottom.columnconfigure(0, weight=1)

        bottom.rowconfigure(0, weight=0)
        bottom.rowconfigure(1, weight=1)
        self.progress = ttk.Progressbar(bottom, maximum=100, mode="determinate")
        self.progress.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.log = tk.Text(bottom, height=10, wrap="word", state="disabled")
        self.log.grid(row=1, column=0, sticky="nsew")

        self._sync_quality_ui()
        self._append_log(
            "Готово. Добавьте файл(ы) в очередь, выберите режим работы (сжать или только разделить) и нажмите Старт.\n"
        )

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Выберите видеофайлы",
            filetypes=[
                ("Видео", "*.mp4 *.mkv *.mov *.avi *.webm *.m4v"),
                ("Все файлы", "*.*"),
            ],
        )
        if not paths:
            return
        for p in paths:
            self.queue_list.insert("end", os.path.normpath(p))
        self._append_log(f"Добавлено файлов: {len(paths)}\n")

    def _remove_selected(self) -> None:
        sel = list(self.queue_list.curselection())
        if not sel:
            return
        for idx in reversed(sel):
            self.queue_list.delete(idx)
        self._append_log("Удалены выбранные элементы очереди.\n")

    def _clear_queue(self) -> None:
        if self.queue_list.size() == 0:
            return
        if not messagebox.askyesno("Очистить очередь", "Удалить все элементы из очереди?"):
            return
        self.queue_list.delete(0, "end")
        self._append_log("Очередь очищена.\n")

    def _pick_output_dir(self) -> None:
        d = filedialog.askdirectory(title="Выберите папку для вывода")
        if d:
            self.var_output_dir.set(os.path.normpath(d))

    def _sync_quality_ui(self) -> None:
        # Simple UX: when using CRF, preset label can auto-fill CRF and speed.
        if self.var_quality_mode.get() == "crf":
            try:
                preset = pick_preset(self.var_quality_label.get(), self.var_codec.get())  # type: ignore[arg-type]
                self.var_crf.set(str(preset.crf))
                self.var_speed.set(preset.preset)
            except Exception:
                pass

    def _collect_encode_options(self) -> EncodeOptions:
        codec = self.var_codec.get()
        quality_mode = self.var_quality_mode.get()

        preset_label = self.var_quality_label.get()
        speed = self.var_speed.get()

        crf = int(self.var_crf.get().strip() or "23")
        bitrate_k = int(self.var_bitrate_k.get().strip() or "2500")

        # Resolution
        w = h = None
        if self.var_custom_w.get().strip() or self.var_custom_h.get().strip():
            w = int(self.var_custom_w.get().strip() or "0") or None
            h = int(self.var_custom_h.get().strip() or "0") or None
        else:
            res = RESOLUTION_PRESETS.get(self.var_resolution.get())
            if res:
                w, h = res

        # FPS
        fps = None
        if self.var_fps_custom.get().strip():
            fps = int(self.var_fps_custom.get().strip())
        else:
            if self.var_fps.get() != "Не менять":
                fps = int(self.var_fps.get())

        audio_mode = self.var_audio_mode.get()
        audio_br_k = AAC_BITRATES_K.get(self.var_audio_bitrate.get(), 128)

        opts = EncodeOptions(
            codec=codec,  # type: ignore[arg-type]
            quality_mode=quality_mode,  # type: ignore[arg-type]
            preset_label=preset_label,
            crf=crf,
            speed_preset=speed,
            video_bitrate_k=bitrate_k if quality_mode == "bitrate" else None,
            resize_width=w,
            resize_height=h,
            keep_aspect=bool(self.var_keep_aspect.get()),
            fps=fps,
            audio_mode=audio_mode,  # type: ignore[arg-type]
            audio_bitrate_k=int(audio_br_k),
            faststart=bool(self.var_faststart.get()),
            container="mp4",
        )
        return opts

    def _collect_split_options(self) -> SplitOptions:
        mode = self.var_split_mode.get()
        return SplitOptions(
            mode=mode,  # type: ignore[arg-type]
            segment_time_s=int(self.var_split_time_s.get().strip() or "600"),
            target_size_mb=int(self.var_split_size_mb.get().strip() or "100"),
        )

    def _start(self) -> None:
        if self._worker and self._worker.is_alive():
            messagebox.showwarning("Уже запущено", "Обработка уже идёт.")
            return
        if self.queue_list.size() == 0:
            messagebox.showwarning("Нет файлов", "Добавьте хотя бы один файл в очередь.")
            return

        job_mode = self.var_job_mode.get()

        try:
            # При split_only настройки кодирования можно не трогать,
            # но мы всё равно собираем их для единообразия Job-модели.
            encode_opts = self._collect_encode_options()
            split_opts = self._collect_split_options()
        except Exception as e:
            messagebox.showerror("Неверные параметры", str(e))
            return

        if job_mode == "split_only" and split_opts.mode == "off":
            messagebox.showwarning("Разделение отключено", "Для режима 'Только разделить' выберите time или size.")
            return

        output_dir = self.var_output_dir.get().strip()

        jobs: list[Job] = []
        for i in range(self.queue_list.size()):
            in_path = self.queue_list.get(i)
            in_p = Path(in_path)
            out_dir = output_dir or str(in_p.parent)
            base = in_p.stem + ("_compressed" if job_mode == "encode" else "_split")
            jobs.append(
                Job(
                    input_path=in_path,
                    output_dir=out_dir,
                    output_basename=base,
                    mode=job_mode,  # type: ignore[arg-type]
                    encode=encode_opts,
                    split=split_opts,
                )
            )

        self.progress.configure(value=0)
        self.btn_start.configure(state="disabled")
        self.btn_cancel.configure(state="normal")

        self._cancel = CancelToken()
        self._worker = threading.Thread(target=self._run_jobs, args=(jobs, self._cancel), daemon=True)
        self._worker.start()
        self._append_log(f"Старт. Заданий в очереди: {len(jobs)}\n")

    def _cancel_current(self) -> None:
        if self._cancel:
            self._cancel.cancel()
            self._append_log("Запрошена отмена…\n")

    def _emit(self, kind: str, payload: object) -> None:
        self._events.put((kind, payload))

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "progress":
                    self.progress.configure(value=float(payload))
                elif kind == "done":
                    self.btn_start.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    self._cancel = None
                elif kind == "error":
                    self.btn_start.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    self._cancel = None
                    messagebox.showerror("Ошибка", str(payload))
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _run_jobs(self, jobs: list[Job], cancel: CancelToken) -> None:
        try:
            # validate ffmpeg existence early
            from core.ffmpeg_runner import find_ffmpeg_bin

            find_ffmpeg_bin("ffmpeg")
            find_ffmpeg_bin("ffprobe")

            total = len(jobs)
            for idx, job in enumerate(jobs, start=1):
                if cancel.cancelled():
                    self._emit("log", "Отменено пользователем.\n")
                    break

                self._emit("log", f"\n[{idx}/{total}] {job.input_path}\n")
                ensure_dir(job.output_dir)

                # --- режим только разделения (без перекодирования) ---
                if job.mode == "split_only":
                    if job.split.mode == "off":
                        self._emit("log", "Разделение отключено, пропуск.\n")
                        continue
                    base = job.output_basename
                    src = job.input_path
                    ext = Path(src).suffix.lstrip(".") or "mp4"
                    self._emit("log", f"Разделение исходного файла ({job.split.mode})…\n")
                    if job.split.mode == "time":
                        parts = split_by_time(
                            input_path=src,
                            output_dir=job.output_dir,
                            base_name=base,
                            segment_time_s=job.split.segment_time_s,
                            ext=ext,
                        )
                    else:
                        parts = split_by_size_mb(
                            input_path=src,
                            output_dir=job.output_dir,
                            base_name=base,
                            target_size_mb=job.split.target_size_mb,
                            ext=ext,
                        )
                    self._emit("log", f"Готово, частей: {len(parts)}\n")
                    continue

                # --- режим сжатия (как раньше) ---
                out_path = default_output_path(job.input_path, job.output_dir, job.encode.container)

                duration = ffprobe_duration_seconds(job.input_path)

                def on_progress(p) -> None:
                    # progress bar shows current file progress only
                    self._emit("progress", p.ratio * 100.0)
                    if p.speed:
                        self._emit("log", f"  speed={p.speed}\n" if p.raw and p.raw.get("progress") == "end" else "")

                def on_log(line: str) -> None:
                    # stderr can be chatty; keep it short
                    if "Error" in line or "error" in line:
                        self._emit("log", line)

                args = build_ffmpeg_encode_args(
                    input_path=job.input_path,
                    output_path=out_path,
                    options=job.encode,
                )

                res = run_ffmpeg_with_progress(
                    args,
                    duration_seconds=duration,
                    on_progress=on_progress,
                    on_log=on_log,
                    cancel=cancel,
                )
                if cancel.cancelled():
                    self._emit("log", "Отменено.\n")
                    break
                if res.returncode != 0:
                    raise RuntimeError(f"FFmpeg завершился с кодом {res.returncode}\n{res.stderr_tail[-4000:]}")

                self._emit("progress", 100.0)
                self._emit("log", f"Готово: {out_path}\n")

                # Split (optional) уже по сжатому файлу
                if job.split.mode != "off":
                    base = Path(out_path).stem
                    ext = Path(out_path).suffix.lstrip(".") or "mp4"
                    self._emit("log", f"Разрезание сжатого файла ({job.split.mode})…\n")
                    if job.split.mode == "time":
                        parts = split_by_time(
                            input_path=out_path,
                            output_dir=job.output_dir,
                            base_name=base,
                            segment_time_s=job.split.segment_time_s,
                            ext=ext,
                        )
                    else:
                        parts = split_by_size_mb(
                            input_path=out_path,
                            output_dir=job.output_dir,
                            base_name=base,
                            target_size_mb=job.split.target_size_mb,
                            ext=ext,
                        )
                    self._emit("log", f"Частей: {len(parts)}\n")

            self._emit("done", None)
        except FfmpegNotFoundError as e:
            self._emit("error", str(e))
        except Exception as e:
            self._emit("error", str(e))

    def _load_settings(self) -> None:
        if not self._settings_path.exists():
            return
        try:
            data = json.loads(self._settings_path.read_text(encoding="utf-8"))
        except Exception:
            return
        # best-effort
        self.var_job_mode.set(data.get("job_mode", self.var_job_mode.get()))
        self.var_codec.set(data.get("codec", self.var_codec.get()))
        self.var_quality_label.set(data.get("quality_label", self.var_quality_label.get()))
        self.var_quality_mode.set(data.get("quality_mode", self.var_quality_mode.get()))
        self.var_crf.set(str(data.get("crf", self.var_crf.get())))
        self.var_bitrate_k.set(str(data.get("bitrate_k", self.var_bitrate_k.get())))
        self.var_speed.set(data.get("speed", self.var_speed.get()))
        self.var_resolution.set(data.get("resolution", self.var_resolution.get()))
        self.var_custom_w.set(str(data.get("custom_w", self.var_custom_w.get()) or ""))
        self.var_custom_h.set(str(data.get("custom_h", self.var_custom_h.get()) or ""))
        self.var_keep_aspect.set(bool(data.get("keep_aspect", self.var_keep_aspect.get())))
        self.var_fps.set(data.get("fps", self.var_fps.get()))
        self.var_fps_custom.set(str(data.get("fps_custom", self.var_fps_custom.get()) or ""))
        self.var_audio_mode.set(data.get("audio_mode", self.var_audio_mode.get()))
        self.var_audio_bitrate.set(data.get("audio_bitrate", self.var_audio_bitrate.get()))
        self.var_faststart.set(bool(data.get("faststart", self.var_faststart.get())))
        self.var_split_mode.set(data.get("split_mode", self.var_split_mode.get()))
        self.var_split_time_s.set(str(data.get("split_time_s", self.var_split_time_s.get())))
        self.var_split_size_mb.set(str(data.get("split_size_mb", self.var_split_size_mb.get())))
        self.var_output_dir.set(data.get("output_dir", self.var_output_dir.get()))
        self._sync_quality_ui()

    def _save_settings(self) -> None:
        data = {
            "codec": self.var_codec.get(),
            "quality_label": self.var_quality_label.get(),
            "quality_mode": self.var_quality_mode.get(),
            "crf": int(self.var_crf.get().strip() or "23"),
            "bitrate_k": int(self.var_bitrate_k.get().strip() or "2500"),
            "speed": self.var_speed.get(),
            "resolution": self.var_resolution.get(),
            "custom_w": self.var_custom_w.get().strip(),
            "custom_h": self.var_custom_h.get().strip(),
            "keep_aspect": bool(self.var_keep_aspect.get()),
            "fps": self.var_fps.get(),
            "fps_custom": self.var_fps_custom.get().strip(),
            "audio_mode": self.var_audio_mode.get(),
            "audio_bitrate": self.var_audio_bitrate.get(),
            "faststart": bool(self.var_faststart.get()),
            "split_mode": self.var_split_mode.get(),
            "split_time_s": int(self.var_split_time_s.get().strip() or "600"),
            "split_size_mb": int(self.var_split_size_mb.get().strip() or "100"),
            "output_dir": self.var_output_dir.get().strip(),
            "job_mode": self.var_job_mode.get(),
        }
        try:
            self._settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self._append_log("Настройки сохранены.\n")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить settings.json: {e}")


def run_app() -> None:
    try:
        import tkinter  # noqa: F401
    except Exception as e:  # pragma: no cover
        raise RuntimeError("Tkinter недоступен в вашей установке Python.") from e

    app = MainWindow()
    app.mainloop()

