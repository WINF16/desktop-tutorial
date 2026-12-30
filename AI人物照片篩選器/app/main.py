import os
import sys
import shutil
import threading
import queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, UnidentifiedImageError

APP_NAME = "AI 人物照片篩選器"
SUPPORTED = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
MODEL_NAME = "yolo11n.pt"


def resource_path(name):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def person_is_main_subject(boxes, image_width, image_height, min_area=0.025,
                           min_height=0.18, center_radius=0.38):
    """Strict-mode geometric heuristic; not semantic subject understanding."""
    image_area = max(1, image_width * image_height)
    cx_img, cy_img = image_width / 2, image_height / 2
    diagonal = max(1.0, (image_width ** 2 + image_height ** 2) ** 0.5)
    for box in boxes:
        coords = box.xyxy[0]
        if hasattr(coords, "tolist"):
            coords = coords.tolist()
        x1, y1, x2, y2 = [float(v) for v in coords]
        w, h = max(0, x2 - x1), max(0, y2 - y1)
        area_ratio = (w * h) / image_area
        height_ratio = h / max(1, image_height)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        center_distance = (((cx - cx_img) ** 2 + (cy - cy_img) ** 2) ** 0.5) / diagonal
        if (area_ratio >= min_area or height_ratio >= min_height) and center_distance <= center_radius:
            return True
    return False


def unique_destination(path):
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
        i += 1


class PhotoFilterApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("720x510")
        self.root.minsize(650, 470)
        self.events = queue.Queue()
        self.stop_requested = False
        self.source_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="normal")
        self.status_var = tk.StringVar(value="請選擇照片來源與輸出資料夾。")
        self.progress_var = tk.DoubleVar(value=0)
        self.total_var = tk.StringVar(value="已掃描 0 / 0")
        self.keep_var = tk.StringVar(value="保留 0 張")
        self.error_var = tk.StringVar(value="錯誤 0 張")
        self._build_ui()
        self.root.after(150, self._poll_events)

    def _build_ui(self):
        pad = {"padx": 12, "pady": 7}
        frame = ttk.Frame(self.root, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="AI 人物照片篩選器", font=("Microsoft JhengHei UI", 18, "bold")).pack(anchor="w")
        ttk.Label(frame, text="自動找出人物照片，原始檔案不會被刪除或修改。").pack(anchor="w", pady=(2, 12))
        for label, var in (("照片來源資料夾", self.source_var), ("輸出資料夾", self.output_var)):
            row = ttk.Frame(frame)
            row.pack(fill="x", **pad)
            ttk.Label(row, text=label, width=16).pack(side="left")
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True, padx=6)
            ttk.Button(row, text="瀏覽…", command=lambda v=var: self._choose_folder(v)).pack(side="right")
        mode = ttk.LabelFrame(frame, text="篩選模式", padding=10)
        mode.pack(fill="x", **pad)
        ttk.Radiobutton(mode, text="一般模式：只要辨識到人物就保留", variable=self.mode_var, value="normal").pack(anchor="w")
        ttk.Radiobutton(mode, text="嚴格模式：人物需為主要拍攝對象，排除背景小路人", variable=self.mode_var, value="strict").pack(anchor="w")
        stats = ttk.Frame(frame)
        stats.pack(fill="x", **pad)
        ttk.Label(stats, textvariable=self.total_var).pack(side="left")
        ttk.Label(stats, textvariable=self.keep_var).pack(side="left", padx=22)
        ttk.Label(stats, textvariable=self.error_var).pack(side="left")
        self.progress = ttk.Progressbar(frame, variable=self.progress_var, maximum=100)
        self.progress.pack(fill="x", **pad)
        ttk.Label(frame, textvariable=self.status_var, wraplength=660).pack(anchor="w", **pad)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=12)
        self.start_button = ttk.Button(buttons, text="開始掃描", command=self.start_scan)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(buttons, text="停止掃描", command=self.stop_scan, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        ttk.Button(buttons, text="結束程式", command=self.root.destroy).pack(side="right")
        note = ("支援 JPG、JPEG、PNG、WEBP、BMP、TIFF。會自動掃描子資料夾並保留資料夾結構。\n"
                "首次使用需連線下載 AI 模型；發佈包會將模型一併打包。")
        ttk.Label(frame, text=note, foreground="#555", wraplength=660).pack(anchor="w", pady=(12, 0))

    def _choose_folder(self, var):
        folder = filedialog.askdirectory()
        if folder:
            var.set(folder)

    def start_scan(self):
        source = Path(self.source_var.get()).expanduser()
        output_text = self.output_var.get().strip()
        if not source.is_dir():
            messagebox.showerror("資料夾錯誤", "請選擇有效的照片來源資料夾。")
            return
        if not output_text:
            messagebox.showerror("資料夾錯誤", "請選擇輸出資料夾。")
            return
        output = Path(output_text).expanduser()
        try:
            source_real, output_real = source.resolve(), output.resolve()
            if source_real == output_real or source_real in output_real.parents:
                messagebox.showerror("資料夾設定錯誤", "輸出資料夾不可與來源資料夾相同，也不可放在來源資料夾內。")
                return
        except OSError as exc:
            messagebox.showerror("資料夾錯誤", str(exc))
            return
        files = [p for p in source.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED]
        if not files:
            messagebox.showinfo("沒有照片", "來源資料夾內找不到支援的照片格式。")
            return
        self.stop_requested = False
        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")
        self.progress_var.set(0)
        self.total_var.set(f"已掃描 0 / {len(files)}")
        self.keep_var.set("保留 0 張")
        self.error_var.set("錯誤 0 張")
        self.status_var.set("正在載入 AI 模型…")
        threading.Thread(target=self._scan_worker, args=(source, output, files, self.mode_var.get()), daemon=True).start()

    def stop_scan(self):
        self.stop_requested = True
        self.status_var.set("正在停止，會先完成目前照片…")

    def _scan_worker(self, source, output, files, mode):
        kept = errors = done = 0
        try:
            model_path = resource_path(MODEL_NAME)
            if not model_path.exists():
                raise FileNotFoundError(f"找不到模型檔 {MODEL_NAME}。請使用完整發佈版。")
            from ultralytics import YOLO
            model = YOLO(str(model_path))
            output.mkdir(parents=True, exist_ok=True)
            for photo in files:
                if self.stop_requested:
                    break
                try:
                    with Image.open(photo) as im:
                        width, height = im.size
                        im.verify()
                    result = model.predict(source=str(photo), classes=[0], conf=0.35, verbose=False)[0]
                    boxes = result.boxes
                    has_person = boxes is not None and len(boxes) > 0
                    keep = has_person if mode == "normal" else (has_person and person_is_main_subject(boxes, width, height))
                    if keep:
                        target = output / photo.relative_to(source)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(photo, unique_destination(target))
                        kept += 1
                except (UnidentifiedImageError, OSError, ValueError, RuntimeError):
                    errors += 1
                except Exception:
                    errors += 1
                done += 1
                self.events.put(("progress", done, len(files), kept, errors, photo.name))
        except Exception as exc:
            self.events.put(("fatal", str(exc)))
            return
        self.events.put(("finished", done, len(files), kept, errors, self.stop_requested))

    def _poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress":
                    _, done, total, kept, errors, name = event
                    self.progress_var.set(done * 100 / max(1, total))
                    self.total_var.set(f"已掃描 {done} / {total}")
                    self.keep_var.set(f"保留 {kept} 張")
                    self.error_var.set(f"錯誤 {errors} 張")
                    self.status_var.set(f"正在處理：{name}")
                elif event[0] == "fatal":
                    self._finish_ui()
                    messagebox.showerror("無法開始掃描", event[1])
                    self.status_var.set("掃描未完成。")
                elif event[0] == "finished":
                    _, done, total, kept, errors, stopped = event
                    self._finish_ui()
                    self.progress_var.set(done * 100 / max(1, total))
                    self.total_var.set(f"已掃描 {done} / {total}")
                    self.keep_var.set(f"保留 {kept} 張")
                    self.error_var.set(f"錯誤 {errors} 張")
                    self.status_var.set("已停止掃描。" if stopped else "掃描完成！")
                    messagebox.showinfo("作業完成", f"已掃描：{done} 張\n保留：{kept} 張\n錯誤：{errors} 張")
        except queue.Empty:
            pass
        self.root.after(150, self._poll_events)

    def _finish_ui(self):
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    PhotoFilterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
