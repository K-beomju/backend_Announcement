import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from backend_announcement_runner import ProjectConfig, run_announcement

SETTINGS_PATH = Path(__file__).with_name("backend_announcement_ui.json")

class ProjectRow:
    def __init__(self, parent: tk.Widget, row_index: int):
        self.enabled_var = tk.BooleanVar(value=False)
        self.name_var = tk.StringVar(value="")
        self.match_var = tk.StringVar(value="")
        self.url_var = tk.StringVar(value="")

        ttk.Checkbutton(parent, variable=self.enabled_var).grid(row=row_index, column=0, padx=4, pady=2, sticky="w")
        ttk.Entry(parent, textvariable=self.name_var, width=20).grid(row=row_index, column=1, padx=4, pady=2, sticky="ew")
        ttk.Entry(parent, textvariable=self.match_var, width=20).grid(row=row_index, column=2, padx=4, pady=2, sticky="ew")
        ttk.Entry(parent, textvariable=self.url_var, width=45).grid(row=row_index, column=3, padx=4, pady=2, sticky="ew")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self.enabled_var.get()),
            "name": self.name_var.get().strip(),
            "match": self.match_var.get().strip(),
            "url": self.url_var.get().strip(),
        }

    def load(self, data: Dict[str, Any]) -> None:
        self.enabled_var.set(bool(data.get("enabled", True)))
        self.name_var.set(str(data.get("name", "")))
        self.match_var.set(str(data.get("match", "")))
        self.url_var.set(str(data.get("url", "")))


class AnnouncementApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("백엔드 공지 업로더")
        self.root.geometry("1080x760")

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.worker: Optional[threading.Thread] = None

        self.base_url_var = tk.StringVar(value="https://console.thebackend.io/ko")
        self.email_var = tk.StringVar(value="")
        self.password_var = tk.StringVar(value="")
        self.headless_var = tk.BooleanVar(value=False)
        self.dry_run_var = tk.BooleanVar(value=True)

        self.title_var = tk.StringVar(value="")
        self.ko_title_var = tk.StringVar(value="")
        self.link_button_var = tk.StringVar(value="")
        self.link_url_var = tk.StringVar(value="")
        self.image_path_var = tk.StringVar(value="")

        self.project_rows: List[ProjectRow] = []

        self._build_ui()
        self._load_settings_if_exists()
        self._poll_log_queue()

    def _build_ui(self) -> None:
        frm = ttk.Frame(self.root, padding=10)
        frm.pack(fill="both", expand=True)

        login_box = ttk.LabelFrame(frm, text="Console")
        login_box.pack(fill="x", padx=4, pady=4)
        ttk.Label(login_box, text="Base URL").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(login_box, textvariable=self.base_url_var, width=50).grid(row=0, column=1, padx=4, pady=4, sticky="ew")
        ttk.Label(login_box, text="Email").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        ttk.Entry(login_box, textvariable=self.email_var, width=30).grid(row=0, column=3, padx=4, pady=4, sticky="ew")
        ttk.Label(login_box, text="Password").grid(row=0, column=4, padx=4, pady=4, sticky="w")
        ttk.Entry(login_box, textvariable=self.password_var, width=20, show="*").grid(row=0, column=5, padx=4, pady=4, sticky="ew")
        ttk.Checkbutton(login_box, text="Headless", variable=self.headless_var).grid(row=0, column=6, padx=8, pady=4)
        login_box.columnconfigure(1, weight=2)
        login_box.columnconfigure(3, weight=1)
        login_box.columnconfigure(5, weight=1)

        notice_box = ttk.LabelFrame(frm, text="Notice")
        notice_box.pack(fill="x", padx=4, pady=4)
        ttk.Label(notice_box, text="Title").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(notice_box, textvariable=self.title_var).grid(row=0, column=1, columnspan=5, padx=4, pady=4, sticky="ew")
        ttk.Label(notice_box, text="Link Button").grid(row=1, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(notice_box, textvariable=self.link_button_var, width=18).grid(row=1, column=1, padx=4, pady=4, sticky="ew")
        ttk.Label(notice_box, text="Link URL").grid(row=1, column=2, padx=4, pady=4, sticky="w")
        ttk.Entry(notice_box, textvariable=self.link_url_var).grid(row=1, column=3, columnspan=3, padx=4, pady=4, sticky="ew")
        ttk.Label(notice_box, text="이미지").grid(row=2, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(notice_box, textvariable=self.image_path_var).grid(row=2, column=1, columnspan=4, padx=4, pady=4, sticky="ew")
        ttk.Button(notice_box, text="찾아보기", command=self.pick_image_file).grid(row=2, column=5, padx=4, pady=4, sticky="ew")
        ttk.Label(notice_box, text="Content").grid(row=3, column=0, padx=4, pady=4, sticky="nw")
        self.content_text = tk.Text(notice_box, height=8, wrap="word")
        self.content_text.grid(row=3, column=1, columnspan=5, padx=4, pady=4, sticky="nsew")
        ttk.Label(notice_box, text="한글 제목").grid(row=4, column=0, padx=4, pady=4, sticky="w")
        ttk.Entry(notice_box, textvariable=self.ko_title_var).grid(row=4, column=1, columnspan=5, padx=4, pady=4, sticky="ew")
        ttk.Label(notice_box, text="한글 내용").grid(row=5, column=0, padx=4, pady=4, sticky="nw")
        self.ko_content_text = tk.Text(notice_box, height=6, wrap="word")
        self.ko_content_text.grid(row=5, column=1, columnspan=5, padx=4, pady=4, sticky="nsew")
        notice_box.columnconfigure(1, weight=1)
        notice_box.columnconfigure(3, weight=2)

        project_box = ttk.LabelFrame(frm, text="Projects")
        project_box.pack(fill="x", padx=4, pady=4)
        headers = ["Use", "Project Name", "Match Text(optional)", "Project URL(optional)"]
        for i, header in enumerate(headers):
            ttk.Label(project_box, text=header).grid(row=0, column=i, padx=4, pady=2, sticky="w")
        for row_i in range(1, 5):
            self.project_rows.append(ProjectRow(project_box, row_i))
        project_box.columnconfigure(1, weight=1)
        project_box.columnconfigure(2, weight=1)
        project_box.columnconfigure(3, weight=2)

        btn_box = ttk.Frame(frm)
        btn_box.pack(fill="x", padx=4, pady=6)
        ttk.Button(btn_box, text="Save Settings", command=self.save_settings).pack(side="left", padx=3)
        ttk.Button(btn_box, text="Load Settings", command=self.load_settings).pack(side="left", padx=3)
        ttk.Checkbutton(btn_box, text="Dry Run", variable=self.dry_run_var).pack(side="left", padx=10)
        self.run_btn = ttk.Button(btn_box, text="업로드 실행", command=self.start_upload)
        self.run_btn.pack(side="right", padx=3)

        log_box = ttk.LabelFrame(frm, text="Log")
        log_box.pack(fill="both", expand=True, padx=4, pady=4)
        self.log_text = tk.Text(log_box, height=16, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=4, pady=4)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _poll_log_queue(self) -> None:
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(line)
        self.root.after(120, self._poll_log_queue)

    def _log(self, line: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_queue.put(f"[{timestamp}] {line}")

    def pick_image_file(self) -> None:
        path = filedialog.askopenfilename(
            title="이미지 선택",
            filetypes=[
                ("Image Files", "*.png;*.jpg;*.jpeg;*.gif;*.webp;*.bmp"),
                ("All Files", "*.*"),
            ],
        )
        if path:
            self.image_path_var.set(path)

    def collect_config(self) -> Dict[str, Any]:
        projects_raw = [r.to_dict() for r in self.project_rows]
        projects: List[ProjectConfig] = []
        for row in projects_raw:
            projects.append(
                ProjectConfig(
                    enabled=bool(row["enabled"]),
                    name=str(row["name"]).strip(),
                    match=str(row["match"]).strip(),
                    url=str(row["url"]).strip(),
                )
            )

        title = self.title_var.get().strip()
        content = self.content_text.get("1.0", "end").strip()
        ko_title = self.ko_title_var.get().strip()
        ko_content = self.ko_content_text.get("1.0", "end").strip()
        image_path = self.image_path_var.get().strip()

        if not self.email_var.get().strip():
            raise ValueError("이메일을 입력하세요.")
        if not self.password_var.get().strip():
            raise ValueError("비밀번호를 입력하세요.")
        if not title or not content:
            raise ValueError("공지 제목과 내용을 입력하세요.")
        if not any(p.enabled and (p.name or p.url) for p in projects):
            raise ValueError("프로젝트 행을 최소 1개 이상 체크하고 이름 또는 URL을 입력하세요.")

        return {
            "base_console_url": self.base_url_var.get().strip() or "https://console.thebackend.io/ko",
            "email": self.email_var.get().strip(),
            "password": self.password_var.get(),
            "headless": bool(self.headless_var.get()),
            "dry_run": bool(self.dry_run_var.get()),
            "notice": {
                "title": title,
                "content": content,
                "ko_title": ko_title,
                "ko_content": ko_content,
                "link_button_name": self.link_button_var.get().strip(),
                "link_url": self.link_url_var.get().strip(),
                "image_path": image_path,
            },
            "projects": projects,
        }

    def save_settings(self) -> None:
        data = {
            "base_console_url": self.base_url_var.get().strip(),
            "email": self.email_var.get().strip(),
            "password": self.password_var.get(),
            "headless": bool(self.headless_var.get()),
            "dry_run": bool(self.dry_run_var.get()),
            "notice": {
                "title": self.title_var.get().strip(),
                "content": self.content_text.get("1.0", "end").strip(),
                "ko_title": self.ko_title_var.get().strip(),
                "ko_content": self.ko_content_text.get("1.0", "end").strip(),
                "link_button_name": self.link_button_var.get().strip(),
                "link_url": self.link_url_var.get().strip(),
                "image_path": self.image_path_var.get().strip(),
            },
            "projects": [r.to_dict() for r in self.project_rows],
        }
        SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._log(f"설정 저장 완료: {SETTINGS_PATH}")

    def _load_settings_if_exists(self) -> None:
        if SETTINGS_PATH.exists():
            self.load_settings(silent=True)

    def load_settings(self, silent: bool = False) -> None:
        if not SETTINGS_PATH.exists():
            if not silent:
                messagebox.showwarning("경고", f"설정 파일을 찾을 수 없습니다:\n{SETTINGS_PATH}")
            return
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))

        self.base_url_var.set(str(data.get("base_console_url", "https://console.thebackend.io/ko")))
        self.email_var.set(str(data.get("email", "")))
        self.password_var.set(str(data.get("password", "")))
        self.headless_var.set(bool(data.get("headless", False)))
        self.dry_run_var.set(bool(data.get("dry_run", True)))

        notice = data.get("notice", {})
        self.title_var.set(str(notice.get("title", "")))
        self.ko_title_var.set(str(notice.get("ko_title", "")))
        self.link_button_var.set(str(notice.get("link_button_name", "")))
        self.link_url_var.set(str(notice.get("link_url", "")))
        self.image_path_var.set(str(notice.get("image_path", "")))
        self.content_text.delete("1.0", "end")
        self.content_text.insert("1.0", str(notice.get("content", "")))
        self.ko_content_text.delete("1.0", "end")
        self.ko_content_text.insert("1.0", str(notice.get("ko_content", "")))

        rows = data.get("projects", [])
        for i, row_ui in enumerate(self.project_rows):
            if i < len(rows):
                row_ui.load(rows[i])
            else:
                row_ui.load({})
        if not silent:
            self._log("설정 불러오기 완료")

    def start_upload(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("알림", "작업이 이미 실행 중입니다.")
            return

        try:
            config = self.collect_config()
        except Exception as exc:
            messagebox.showerror("입력 오류", str(exc))
            return

        self.run_btn.state(["disabled"])
        self._log("작업 시작")

        def worker_fn() -> None:
            try:
                run_announcement(config, self._log)
                self._log("모든 작업 완료")
            except Exception as exc:
                self._log(f"작업 실패: {exc}")
            finally:
                self.root.after(0, lambda: self.run_btn.state(["!disabled"]))

        self.worker = threading.Thread(target=worker_fn, daemon=True)
        self.worker.start()


def main() -> None:
    root = tk.Tk()
    app = AnnouncementApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
