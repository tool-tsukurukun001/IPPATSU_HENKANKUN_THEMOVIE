# -*- coding: utf-8 -*-
"""
フォルダツリーをミラーしつつ、動画を AVI に揃える。
同一フォルダ内の動画がすべて AVI のときはその動画はコピーのみ。
FFmpeg が PATH に必要。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Sequence, Tuple

# 動画とみなす拡張子（小文字）
VIDEO_EXTENSIONS = frozenset(
    {
        ".mp4",
        ".m4v",
        ".mov",
        ".mkv",
        ".webm",
        ".wmv",
        ".flv",
        ".mpg",
        ".mpeg",
        ".m2v",
        ".ts",
        ".mts",
        ".m2ts",
        ".asf",
        ".3gp",
        ".ogv",
        ".avi",
    }
)


def is_video_file(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def find_ffmpeg() -> Optional[str]:
    return shutil.which("ffmpeg")


def run_ffmpeg(
    ffmpeg: str,
    src: Path,
    dst: Path,
    log: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    """
    映像: 30fps 固定・MJPEG（見やすい程度の画質）。音声は出力しない（-an）。
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(src),
        "-vf",
        "fps=30",
        "-c:v",
        "mjpeg",
        "-q:v",
        "4",
        "-an",
        str(dst),
    ]
    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as e:
        return False, str(e)
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip() or f"exit {p.returncode}"
        return False, err
    if log:
        log(f"変換: {src} -> {dst}")
    return True, ""


def copy_preserve(src: Path, dst: Path, log: Optional[Callable[[str], None]] = None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    if log:
        log(f"コピー: {src} -> {dst}")


def list_videos_in_names(filenames: Iterable[str]) -> List[str]:
    return [f for f in filenames if is_video_file(Path(f))]


def only_avi_videos(filenames: Sequence[str]) -> bool:
    vids = list_videos_in_names(filenames)
    if not vids:
        return False
    return all(Path(f).suffix.lower() == ".avi" for f in vids)


def dest_avi_path(src_file: Path) -> Path:
    return src_file.with_suffix(".avi")


def process_tree(
    source_root: Path,
    output_parent: Path,
    ffmpeg: str,
    log: Optional[Callable[[str], None]] = None,
    on_error: Optional[Callable[[str], None]] = None,
) -> Tuple[int, int]:
    """
    output_parent / source_root.name / ... にミラーする。
    Returns: (ok_count, fail_count) 動画ファイル単位（コピー・変換のみカウント、非動画は含まない）
    """
    if not source_root.is_dir():
        if on_error:
            on_error(f"ソースがフォルダではありません: {source_root}")
        return 0, 0

    mirror_root = output_parent / source_root.name
    ok = 0
    fail = 0

    for dirpath, dirnames, filenames in os.walk(source_root):
        rel = Path(dirpath).relative_to(source_root)
        dest_dir = mirror_root / rel
        dest_dir.mkdir(parents=True, exist_ok=True)

        names = list(filenames)
        folder_only_avi = only_avi_videos(names)

        for name in names:
            src_path = Path(dirpath) / name
            if not src_path.is_file():
                continue

            rel_file = rel / name
            dst_path = mirror_root / rel_file

            # 動画以外（.xlsx / .wav / 拡張子なしなど）はすべてコピー
            if not is_video_file(src_path):
                try:
                    copy_preserve(src_path, dst_path, log)
                except OSError as e:
                    if on_error:
                        on_error(f"コピー失敗 {src_path}: {e}")
                continue

            # 動画
            if folder_only_avi:
                try:
                    copy_preserve(src_path, dst_path, log)
                    ok += 1
                except OSError as e:
                    if on_error:
                        on_error(f"コピー失敗 {src_path}: {e}")
                    fail += 1
                continue

            if src_path.suffix.lower() == ".avi":
                try:
                    copy_preserve(src_path, dst_path, log)
                    ok += 1
                except OSError as e:
                    if on_error:
                        on_error(f"コピー失敗 {src_path}: {e}")
                    fail += 1
                continue

            out_avi = dest_dir / dest_avi_path(src_path).name
            good, msg = run_ffmpeg(ffmpeg, src_path, out_avi, log)
            if good:
                ok += 1
            else:
                fail += 1
                if on_error:
                    on_error(f"変換失敗 {src_path}\n{msg}")

    return ok, fail


def process_cli(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="フォルダツリーをミラーし動画を AVI に統一")
    p.add_argument(
        "-o",
        "--out",
        required=True,
        type=Path,
        help="出力先の親フォルダ（ここにソースフォルダ名ごとに作成される）",
    )
    p.add_argument(
        "sources",
        nargs="+",
        type=Path,
        help="処理するソースフォルダ（複数可）",
    )
    args = p.parse_args(argv)

    ff = find_ffmpeg()
    if not ff:
        print("エラー: ffmpeg が見つかりません。PATH に追加するかインストールしてください。", file=sys.stderr)
        return 2

    out_parent = args.out.resolve()
    out_parent.mkdir(parents=True, exist_ok=True)

    total_ok = total_fail = 0

    def err_print(msg: str) -> None:
        print(msg, file=sys.stderr)

    for src in args.sources:
        src = src.resolve()
        print(f"処理中: {src}")
        o, f = process_tree(src, out_parent, ff, log=print, on_error=err_print)
        total_ok += o
        total_fail += f

    print(f"完了 動画 OK={total_ok} 失敗={total_fail}")
    return 1 if total_fail else 0


def _parse_dnd_paths(tk_app: Any, data: str) -> List[Path]:
    """tkinterdnd2 の event.data をパス一覧にする（複数・スペース入り対応）。"""
    import tkinter as tk

    data = (data or "").strip()
    if not data:
        return []
    try:
        parts = tk_app.tk.splitlist(data)
    except tk.TclError:
        parts = [data]
    out: List[Path] = []
    for part in parts:
        p = Path(str(part).strip().strip("{}"))
        if p.is_dir():
            out.append(p)
    return out


def run_gui(prefill_sources: Optional[Sequence[Path]] = None) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD

        _use_dnd = True
    except ImportError:
        TkinterDnD = None  # type: ignore[misc, assignment]
        DND_FILES = None  # type: ignore[misc, assignment]
        _use_dnd = False

    ff = find_ffmpeg()
    if not ff:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "FFmpeg 未検出",
            "ffmpeg が PATH にありません。\nhttps://ffmpeg.org/ などから入れ、ターミナルで ffmpeg と打てる状態にしてください。",
        )
        root.destroy()
        return

    root = TkinterDnD.Tk() if _use_dnd else tk.Tk()
    root.title("フォルダ → AVI ミラー")
    root.minsize(640, 420)
    root.geometry("720x520")

    sources: List[Path] = []
    if prefill_sources:
        for p in prefill_sources:
            try:
                r = p.resolve()
                if r.is_dir() and r not in sources:
                    sources.append(r)
            except OSError:
                pass

    frm = ttk.Frame(root, padding=8)
    frm.pack(fill=tk.BOTH, expand=True)

    row_out = ttk.Frame(frm)
    row_out.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(row_out, text="出力先の親フォルダ:").pack(side=tk.LEFT)
    out_var = tk.StringVar()

    def browse_out() -> None:
        d = filedialog.askdirectory(title="出力先の親フォルダ")
        if d:
            out_var.set(d)

    ttk.Entry(row_out, textvariable=out_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
    ttk.Button(row_out, text="参照…", command=browse_out).pack(side=tk.LEFT)

    status_var = tk.StringVar(value="待機中")

    def set_status(s: str) -> None:
        status_var.set(s)
        root.update_idletasks()

    row_start = ttk.Frame(frm)
    row_start.pack(fill=tk.X, pady=(0, 8))

    def start() -> None:
        start_btn.configure(state=tk.DISABLED)
        append_log("--- 開始 ---")
        prog.start(8)
        set_status("処理中…")
        threading.Thread(target=worker, daemon=True).start()

    start_btn = ttk.Button(row_start, text="変換・コピーを開始", command=start)
    start_btn.pack(side=tk.LEFT, padx=(0, 12))
    ttk.Label(row_start, textvariable=status_var).pack(side=tk.LEFT, fill=tk.X, expand=True)
    prog = ttk.Progressbar(row_start, mode="indeterminate", length=100)
    prog.pack(side=tk.RIGHT)

    hint = (
        "動画は AVI に揃えます。Excel・wav など動画以外のファイルも、フォルダごとそのままコピーします。\n"
        "出る場所の例：出力先の親を E:\\変換後、ソースを D:\\2025撮影 にすると、"
        "D:\\2025撮影\\A\\clip.mp4 → E:\\変換後\\2025撮影\\A\\clip.avi（外側のフォルダ名がそのまま付きます）。"
    )
    ttk.Label(frm, text=hint, wraplength=680, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 6))

    dnd_note = (
        "下の一覧に、変換したいフォルダをまとめてドラッグ（複数可）"
        + ("" if _use_dnd else " ※ウィンドウへのドラッグは pip install tkinterdnd2 が必要。複数は BAT にまとめてドロップでも可。")
    )
    ttk.Label(frm, text=dnd_note, wraplength=680, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 4))

    row_src = ttk.Frame(frm)
    row_src.pack(fill=tk.X, pady=(0, 6))

    ttk.Label(row_src, text="ソースフォルダ:").pack(anchor=tk.W)
    lb_frame = ttk.Frame(row_src)
    lb_frame.pack(fill=tk.X, pady=4)
    scroll = ttk.Scrollbar(lb_frame)
    scroll.pack(side=tk.RIGHT, fill=tk.Y)
    listbox = tk.Listbox(lb_frame, yscrollcommand=scroll.set, height=6, selectmode=tk.EXTENDED)
    listbox.pack(side=tk.LEFT, fill=tk.X, expand=True)
    scroll.config(command=listbox.yview)

    def add_folder_paths(paths: Iterable[Path]) -> None:
        for p in paths:
            try:
                r = p.resolve()
            except OSError:
                continue
            if not r.is_dir():
                continue
            if r not in sources:
                sources.append(r)
                listbox.insert(tk.END, str(r))

    for p in sources:
        listbox.insert(tk.END, str(p))

    def add_sources() -> None:
        d = filedialog.askdirectory(title="フォルダを追加")
        if d:
            add_folder_paths([Path(d)])

    def remove_selected() -> None:
        sel = list(listbox.curselection())
        for i in reversed(sel):
            listbox.delete(i)
            del sources[i]

    btn_row = ttk.Frame(row_src)
    btn_row.pack(fill=tk.X, pady=(4, 0))
    ttk.Button(btn_row, text="フォルダを追加", command=add_sources).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(btn_row, text="選択を削除", command=remove_selected).pack(side=tk.LEFT)

    if _use_dnd:

        def on_drop(event: Any) -> None:
            add_folder_paths(_parse_dnd_paths(root, event.data))

        listbox.drop_target_register(DND_FILES)
        listbox.dnd_bind("<<Drop>>", on_drop)

    log_widget = scrolledtext.ScrolledText(frm, height=10, state=tk.DISABLED, wrap=tk.WORD)
    log_widget.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

    def append_log(line: str) -> None:
        log_widget.configure(state=tk.NORMAL)
        log_widget.insert(tk.END, line + "\n")
        log_widget.see(tk.END)
        log_widget.configure(state=tk.DISABLED)

    def worker() -> None:
        out = out_var.get().strip()
        def reenable_ui() -> None:
            prog.stop()
            start_btn.configure(state=tk.NORMAL)

        if not out:
            root.after(0, lambda: messagebox.showwarning("入力不足", "出力先の親フォルダを指定してください。"))
            root.after(0, reenable_ui)
            root.after(0, lambda: set_status("待機中"))
            return
        if not sources:
            root.after(0, lambda: messagebox.showwarning("入力不足", "ソースフォルダを1つ以上追加してください。"))
            root.after(0, reenable_ui)
            root.after(0, lambda: set_status("待機中"))
            return

        out_parent = Path(out)
        try:
            out_parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            root.after(0, lambda: messagebox.showerror("エラー", f"出力先を作成できません: {e}"))
            root.after(0, reenable_ui)
            root.after(0, lambda: set_status("待機中"))
            return

        errs: List[str] = []
        total_ok = total_fail = 0

        def on_log(msg: str) -> None:
            root.after(0, lambda m=msg: append_log(m))

        def on_err(msg: str) -> None:
            errs.append(msg)
            root.after(0, lambda m=msg: append_log(m))

        for src in sources:
            root.after(0, lambda s=src: set_status(f"処理中: {s.name}"))
            o, f = process_tree(src.resolve(), out_parent, ff, log=on_log, on_error=on_err)
            total_ok += o
            total_fail += f

        root.after(0, reenable_ui)
        root.after(0, lambda: set_status(f"完了 OK={total_ok} 失敗={total_fail}"))
        root.after(
            0,
            lambda: messagebox.showinfo(
                "完了",
                f"動画の処理が終わりました。\n成功: {total_ok}\n失敗: {total_fail}",
            )
            if not total_fail
            else messagebox.showwarning(
                "完了（一部失敗）",
                f"成功: {total_ok}\n失敗: {total_fail}\nログを確認してください。",
            ),
        )

    root.mainloop()


def main() -> None:
    argv = sys.argv[1:]
    if not argv:
        run_gui()
        return
    if "-h" in argv or "--help" in argv:
        raise SystemExit(process_cli(["-h"]))
    if "-o" in argv or "--out" in argv:
        raise SystemExit(process_cli(argv))
    pre: List[Path] = []
    for a in argv:
        if a.startswith("-"):
            continue
        pre.append(Path(a))
    run_gui(prefill_sources=pre)


if __name__ == "__main__":
    main()
