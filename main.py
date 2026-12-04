import os
import re
import json
import base64
import threading
import datetime
import urllib.request
import urllib.parse
import flet as ft


THEMES = {
    "dark": {
        "BG_DARK": "#0a0a0f",
        "BG_PANEL": "#14151c",
        "BG_SIDE": "#101116",
        "BG_INPUT": "#1e1f29",
        "TEXT": "#e2e4f0",
        "TEXT_DIM": "#6e728a",
        "BG_USER": "#7c5cff",
        "BG_AI": "#1e1f29",
        "ACCENT": "#7c5cff",
        "BTN_BG": "#1e1f29",
        "BTN_FG": "#e2e4f0",
        "BTN_DANGER_BG": "#331a1e",
        "BTN_DANGER_FG": "#ff6b81",
        "BORDER": "#252633",
    },
    "light": {
        "BG_DARK": "#f0f0f0",
        "BG_PANEL": "#ffffff",
        "BG_SIDE": "#f5f5f5",
        "BG_INPUT": "#e8e8e8",
        "TEXT": "#1a1a1a",
        "TEXT_DIM": "#666666",
        "BG_USER": "#7c5cff",
        "BG_AI": "#e8e8e8",
        "ACCENT": "#7c5cff",
        "BTN_BG": "#e8e8e8",
        "BTN_FG": "#1a1a1a",
        "BTN_DANGER_BG": "#ffe0e3",
        "BTN_DANGER_FG": "#d63045",
        "BORDER": "#d8d8d8",
    }
}

MODE_NAMES = {
    "llmf": "Slark (Быстрый)",
    "smart": "Умный поиск"
}

MODE_COLORS = {
    "llmf": "#4ade80",
    "smart": "#facc15"
}


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', '', name)
    return name.replace("\n", " ").strip()[:40] or "Новый диалог"


def search_ddg(query: str) -> str:
    try:
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', html, re.S)
        titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', html, re.S)
        results = []
        for t, s in zip(titles[:5], snippets[:5]):
            clean_t = re.sub(r"<[^>]+>", "", t).strip()
            clean_s = re.sub(r"<[^>]+>", "", s).strip()
            if clean_t or clean_s:
                results.append(f"- {clean_t}: {clean_s}")
        if results:
            return "\n\n[Результаты поиска в интернете]:\n" + "\n".join(results)
    except Exception as e:
        return f"\n\n[Ошибка поиска: {e}]"
    return ""


def call_ai_api(system_prompt: str, history: list, user_text: str, image_path: str = None) -> str:
    messages = [{"role": "system", "content": system_prompt}] + history[-10:]

    if image_path and os.path.exists(image_path):
        ext = os.path.splitext(image_path)[1].lower().lstrip(".")
        mime = "image/png" if ext == "png" else "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ],
        })
    else:
        messages.append({"role": "user", "content": user_text})

    payload = json.dumps({
        "model": "openai",
        "messages": messages,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://text.pollinations.ai/openai",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def main(page: ft.Page):
    page.title = "Slark AI"
    page.padding = 0
    page.theme_mode = ft.ThemeMode.DARK

    app_data_dir = os.getenv("FLET_APP_STORAGE_DATA") or os.path.join(os.path.expanduser("~"), "slarkai")
    log_dir = os.path.join(app_data_dir, "slark_logs")
    os.makedirs(log_dir, exist_ok=True)

    for f in os.listdir(log_dir):
        if f.startswith("temp_") and f.endswith(".txt"):
            try:
                os.remove(os.path.join(log_dir, f))
            except Exception:
                pass

    state = {
        "theme": "dark",
        "ai_mode": "llmf",
        "log_file": None,
        "chat_history": [],
        "first_message_sent": False,
        "is_busy": False,
        "selected_image": None,
        "session_id": 0,
    }

    def colors():
        return THEMES[state["theme"]]

    def show_snack(msg: str):
        page.snack_bar = ft.SnackBar(ft.Text(msg), duration=1500)
        page.snack_bar.open = True
        page.update()

    # ---------- ЭКРАН 1: ГЛАВНОЕ МЕНЮ ----------
    def show_main_menu(e=None):
        state["session_id"] += 1
        c = colors()
        page.bgcolor = c["BG_PANEL"]
        page.controls.clear()

        avatar_widget = (
            ft.Image(src="avatar.png", width=120, height=120, border_radius=60)
            if os.path.exists("avatar.png")
            else ft.Icon(ft.Icons.AUTO_AWESOME, size=80, color=c["ACCENT"])
        )

        menu_col = ft.Column(
            [
                avatar_widget,
                ft.Text("Slark AI", size=32, weight=ft.FontWeight.BOLD, color=c["TEXT"]),
                ft.Text("Ваш персональный ИИ-ассистент", size=14, color=c["TEXT_DIM"]),
                ft.Container(height=20),
                ft.ElevatedButton(
                    "Войти в чат",
                    icon=ft.Icons.CHAT_BUBBLE_OUTLINE,
                    bgcolor=c["ACCENT"],
                    color="white",
                    width=260,
                    height=48,
                    on_click=lambda _: open_new_chat(),
                ),
                ft.ElevatedButton(
                    "История диалогов",
                    icon=ft.Icons.HISTORY,
                    bgcolor=c["BTN_BG"],
                    color=c["BTN_FG"],
                    width=260,
                    height=48,
                    on_click=lambda _: show_history(),
                ),
                ft.ElevatedButton(
                    "Сменить тему",
                    icon=ft.Icons.BRIGHTNESS_6,
                    bgcolor=c["BTN_BG"],
                    color=c["TEXT_DIM"],
                    width=260,
                    height=48,
                    on_click=toggle_theme,
                ),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        )

        page.add(
            ft.SafeArea(
                ft.Container(
                    content=menu_col,
                    expand=True,
                    alignment=ft.alignment.center,
                    padding=20,
                ),
                expand=True,
            )
        )
        page.update()

    def toggle_theme(e=None):
        state["theme"] = "light" if state["theme"] == "dark" else "dark"
        page.theme_mode = ft.ThemeMode.DARK if state["theme"] == "dark" else ft.ThemeMode.LIGHT
        show_main_menu()

    # ---------- ЭКРАН 2: ИСТОРИЯ ----------
    def show_history():
        state["session_id"] += 1
        c = colors()
        page.bgcolor = c["BG_PANEL"]
        page.controls.clear()

        files = sorted(
            [f for f in os.listdir(log_dir) if f.endswith(".txt") and not f.startswith("temp_")],
            reverse=True,
        )

        items_list = ft.ListView(expand=True, spacing=8, padding=15)
        if not files:
            items_list.controls.append(
                ft.Container(
                    content=ft.Text("Тут пока пусто...", color=c["TEXT_DIM"], size=16),
                    alignment=ft.alignment.center,
                    padding=40,
                )
            )
        else:
            for f in files:
                name = f.replace(".txt", "")
                fp = os.path.join(log_dir, f)
                items_list.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(ft.Icons.CHAT_OUTLINED, color=c["ACCENT"], size=20),
                                ft.Text(name, color=c["TEXT"], size=15, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=c["TEXT_DIM"]),
                            ]
                        ),
                        bgcolor=c["BG_INPUT"],
                        padding=15,
                        border_radius=12,
                        on_click=lambda _, path=fp: open_existing_chat(path),
                    )
                )

        header = ft.Container(
            content=ft.Row(
                [
                    ft.IconButton(ft.Icons.ARROW_BACK, icon_color=c["TEXT"], on_click=show_main_menu),
                    ft.Text("История диалогов", size=18, weight=ft.FontWeight.BOLD, color=c["TEXT"]),
                ]
            ),
            padding=ft.padding.symmetric(horizontal=8, vertical=6),
            border=ft.border.only(bottom=ft.BorderSide(1, c["BORDER"])),
        )

        page.add(ft.SafeArea(ft.Column([header, items_list], expand=True, spacing=0), expand=True))
        page.update()

    # ---------- ЭКРАН 3: ЧАТ ----------
    def open_new_chat():
        state["log_file"] = None
        state["chat_history"] = []
        state["first_message_sent"] = False
        state["is_busy"] = False
        state["selected_image"] = None
        setup_chat_ui()

    def open_existing_chat(filepath: str):
        state["log_file"] = filepath
        state["chat_history"] = []
        state["first_message_sent"] = True
        state["is_busy"] = False
        state["selected_image"] = None
        setup_chat_ui()

    def setup_chat_ui():
        state["session_id"] += 1
        c = colors()
        page.bgcolor = c["BG_PANEL"]
        page.controls.clear()

        title_text = ft.Text(
            os.path.basename(state["log_file"]).replace(".txt", "") if state["log_file"] else "Новый диалог",
            size=16,
            weight=ft.FontWeight.BOLD,
            color=c["TEXT"],
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
        )
        status_text = ft.Text("● онлайн", size=12, color="#4ade80")

        mode_label = ft.Text(
            MODE_NAMES[state["ai_mode"]],
            size=12,
            weight=ft.FontWeight.BOLD,
            color=MODE_COLORS[state["ai_mode"]],
        )

        def cycle_mode(e):
            state["ai_mode"] = "smart" if state["ai_mode"] == "llmf" else "llmf"
            mode_label.value = MODE_NAMES[state["ai_mode"]]
            mode_label.color = MODE_COLORS[state["ai_mode"]]
            page.update()

        chat_list = ft.ListView(expand=True, spacing=10, padding=15, auto_scroll=True)

        def copy_message(text_to_copy: str):
            page.set_clipboard(text_to_copy)
            show_snack("Скопировано в буфер обмена")

        def add_bubble(text: str, sender: str = "user", img_path: str = None):
            is_user = sender == "user"
            bubble_controls = []

            if img_path and os.path.exists(img_path):
                bubble_controls.append(
                    ft.Image(src=img_path, width=220, height=220, fit=ft.ImageFit.CONTAIN, border_radius=8)
                )

            bubble_controls.append(
                ft.Text(
                    text,
                    color="white" if is_user else c["TEXT"],
                    size=15,
                    selectable=True,
                )
            )

            bubble = ft.Container(
                content=ft.Column(bubble_controls, spacing=6, tight=True),
                bgcolor=c["BG_USER"] if is_user else c["BG_AI"],
                padding=ft.padding.symmetric(horizontal=14, vertical=10),
                border_radius=16,
                width=280 if len(text) > 35 or img_path else None,
                on_click=lambda _: copy_message(text),
            )

            row = ft.Row(
                [bubble],
                alignment=ft.MainAxisAlignment.END if is_user else ft.MainAxisAlignment.START,
            )
            chat_list.controls.append(row)
            page.update()

        attach_preview_img = ft.Image(src="", width=44, height=44, fit=ft.ImageFit.COVER, border_radius=6)
        attach_preview_name = ft.Text("", size=12, color=c["ACCENT"], expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

        def clear_attachment(e=None):
            state["selected_image"] = None
            attach_bar.visible = False
            page.update()

        attach_bar = ft.Container(
            visible=False,
            bgcolor=c["BG_SIDE"],
            padding=ft.padding.symmetric(horizontal=12, vertical=6),
            content=ft.Row(
                [
                    attach_preview_img,
                    attach_preview_name,
                    ft.IconButton(ft.Icons.CLOSE, icon_size=18, icon_color=c["BTN_DANGER_FG"], on_click=clear_attachment),
                ]
            ),
        )

        def on_file_picked(e: ft.FilePickerResultEvent):
            if e.files and len(e.files) > 0:
                picked = e.files[0].path
                state["selected_image"] = picked
                attach_preview_img.src = picked
                attach_preview_name.value = os.path.basename(picked)
                attach_bar.visible = True
                page.update()

        file_picker = ft.FilePicker(on_result=on_file_picked)
        page.overlay.clear()
        page.overlay.append(file_picker)

        msg_input = ft.TextField(
            hint_text="Напишите сообщение...",
            hint_style=ft.TextStyle(color=c["TEXT_DIM"]),
            text_style=ft.TextStyle(color=c["TEXT"], size=15),
            bgcolor=c["BG_INPUT"],
            border_radius=20,
            border_color="transparent",
            focused_border_color=c["ACCENT"],
            content_padding=ft.padding.symmetric(horizontal=16, vertical=10),
            multiline=True,
            min_lines=1,
            max_lines=4,
            expand=True,
            on_submit=lambda _: send_message(),
        )

        def clear_chat_action(e):
            if not state["log_file"] or not os.path.exists(state["log_file"]):
                return
            state["session_id"] += 1
            state["is_busy"] = False
            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                with open(state["log_file"], "w", encoding="utf-8") as f:
                    f.write(f"--- Диалог очищен: {now} ---\n\n")
            except Exception:
                pass
            chat_list.controls.clear()
            state["chat_history"] = []
            state["first_message_sent"] = True
            add_bubble("Диалог очищен. Чем могу помочь?", "ai")
            status_text.value = "● онлайн"
            status_text.color = "#4ade80"
            page.update()

        def delete_chat_action(e):
            state["session_id"] += 1
            state["is_busy"] = False
            if state["log_file"] and os.path.exists(state["log_file"]):
                try:
                    os.remove(state["log_file"])
                except Exception:
                    pass
            state["log_file"] = None
            state["chat_history"] = []
            state["first_message_sent"] = False
            show_main_menu()

        def send_message(e=None):
            if state["is_busy"]:
                return
            text = (msg_input.value or "").strip()
            img_path = state["selected_image"]
            if not text and not img_path:
                return

            if not state["log_file"] or not os.path.exists(state["log_file"]):
                now = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                state["log_file"] = os.path.join(log_dir, f"temp_{now}.txt")
                with open(state["log_file"], "w", encoding="utf-8") as f:
                    f.write(f"--- Диалог создан: {now} ---\n\n")
                state["first_message_sent"] = False

            if not state["first_message_sent"]:
                new_base = sanitize_filename(text if text else "Фото")
                new_name = f"{new_base}.txt"
                new_path = os.path.join(log_dir, new_name)
                counter = 1
                while os.path.exists(new_path):
                    new_name = f"{new_base}_{counter}.txt"
                    new_path = os.path.join(log_dir, new_name)
                    counter += 1
                try:
                    os.rename(state["log_file"], new_path)
                    state["log_file"] = new_path
                    title_text.value = new_base
                except Exception:
                    pass
                state["first_message_sent"] = True

            display_text = text if text else "Реши задачу на фото"
            add_bubble(display_text, "user", img_path=img_path)

            try:
                with open(state["log_file"], "a", encoding="utf-8") as f:
                    if img_path:
                        f.write(f"Вы: [IMG:{img_path}] {text}\n")
                    else:
                        f.write(f"Вы: {text}\n")
            except Exception:
                pass

            msg_input.value = ""
            clear_attachment()

            prompt_for_ai = text if text else "Реши задачу на этом изображении. Напиши подробное решение."
            request_ai(prompt_for_ai, img_path)

        def request_ai(user_text: str, image_path: str):
            state["is_busy"] = True
            status_text.value = "● Slark AI думает..."
            status_text.color = "#facc15"

            thinking_row = ft.Row(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.ProgressRing(width=16, height=16, stroke_width=2, color=c["ACCENT"]),
                                ft.Text("Slark AI думает...", color=c["TEXT_DIM"], italic=True, size=14),
                            ],
                            spacing=10,
                            tight=True,
                        ),
                        bgcolor=c["BG_AI"],
                        padding=12,
                        border_radius=16,
                    )
                ],
                alignment=ft.MainAxisAlignment.START,
            )
            chat_list.controls.append(thinking_row)
            page.update()

            session_at_start = state["session_id"]

            def worker():
                try:
                    system_prompt = (
                        "Ты — Slark AI, умный ИИ-ассистент. Если тебя спросят, как тебя зовут, "
                        "ответь 'Slark AI'. Если пользователь присылает фото с задачей (математика, "
                        "физика и т.д.), твоя задача — ВНИМАТЕЛЬНО прочитать текст задачи на изображении, "
                        "составить уравнение, ПОДРОБНО расписать шаги решения и выдать точный ответ. "
                        "Не отвечай общими фразами, а решай задачу по шагам."
                    )

                    if state["ai_mode"] == "smart" and not image_path:
                        status_text.value = "● Ищу в интернете..."
                        status_text.color = "#60a5fa"
                        page.update()

                        web_context = search_ddg(user_text)
                        if web_context:
                            system_prompt += web_context

                        reply = call_ai_api(system_prompt, state["chat_history"], user_text)
                        reply = f"🔎 {reply}"
                    else:
                        reply = call_ai_api(system_prompt, state["chat_history"], user_text, image_path)

                    if session_at_start != state["session_id"]:
                        return

                    state["chat_history"].append({"role": "user", "content": user_text})
                    state["chat_history"].append({"role": "assistant", "content": reply})

                    try:
                        if state["log_file"] and os.path.exists(state["log_file"]):
                            with open(state["log_file"], "a", encoding="utf-8") as f:
                                f.write(f"Slark AI: {reply}\n\n")
                    except Exception:
                        pass

                    if thinking_row in chat_list.controls:
                        chat_list.controls.remove(thinking_row)
                    add_bubble(reply, "ai")

                except Exception as err:
                    if session_at_start != state["session_id"]:
                        return
                    if thinking_row in chat_list.controls:
                        chat_list.controls.remove(thinking_row)
                    add_bubble(f"Ошибка сети или сервера: {err}", "ai")
                finally:
                    if session_at_start == state["session_id"]:
                        state["is_busy"] = False
                        status_text.value = "● онлайн"
                        status_text.color = "#4ade80"
                        page.update()

            threading.Thread(target=worker, daemon=True).start()

        if state["log_file"] and os.path.exists(state["log_file"]):
            try:
                with open(state["log_file"], "r", encoding="utf-8") as f:
                    for line in f.readlines()[2:]:
                        line = line.rstrip("\n")
                        if line.startswith("Вы: "):
                            content = line[4:].strip()
                            img_p = None
                            m = re.match(r"\[IMG:(.+?)\] ?(.*)", content)
                            if m:
                                img_p = m.group(1)
                                content = m.group(2).strip()
                            add_bubble(content if content else "[фото]", "user", img_path=img_p)
                            state["chat_history"].append({"role": "user", "content": content if content else "[фото]"})
                        elif line.startswith("Slark AI: "):
                            content = line[10:].strip()
                            add_bubble(content, "ai")
                            state["chat_history"].append({"role": "assistant", "content": content})
            except Exception:
                pass
        else:
            now = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            state["log_file"] = os.path.join(log_dir, f"temp_{now}.txt")
            with open(state["log_file"], "w", encoding="utf-8") as f:
                f.write(f"--- Диалог создан: {now} ---\n\n")

        if len(state["chat_history"]) == 0:
            add_bubble(
                "Здравствуйте! Я Slark AI. Могу решать задачки по фото, искать в интернете и просто общаться.",
                "ai",
            )

        header = ft.Container(
            content=ft.Row(
                [
                    ft.IconButton(ft.Icons.ARROW_BACK, icon_color=c["TEXT"], on_click=show_main_menu),
                    ft.Column([title_text, status_text], spacing=1, expand=True),
                    ft.Container(
                        content=mode_label,
                        bgcolor=c["BTN_BG"],
                        padding=ft.padding.symmetric(horizontal=10, vertical=6),
                        border_radius=12,
                        on_click=cycle_mode,
                    ),
                    ft.PopupMenuButton(
                        icon=ft.Icons.MORE_VERT,
                        icon_color=c["TEXT"],
                        items=[
                            ft.PopupMenuItem(text="Очистить диалог", on_click=clear_chat_action),
                            ft.PopupMenuItem(text="Удалить диалог", on_click=delete_chat_action),
                        ],
                    ),
                ],
                spacing=4,
            ),
            padding=ft.padding.symmetric(horizontal=4, vertical=4),
            border=ft.border.only(bottom=ft.BorderSide(1, c["BORDER"])),
        )

        bottom_bar = ft.Container(
            content=ft.Column(
                [
                    attach_bar,
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.IMAGE_OUTLINED,
                                icon_color=c["TEXT_DIM"],
                                on_click=lambda _: file_picker.pick_files(
                                    allow_multiple=False,
                                    file_type=ft.FilePickerFileType.IMAGE,
                                ),
                            ),
                            msg_input,
                            ft.IconButton(
                                ft.Icons.SEND_ROUNDED,
                                icon_color=c["ACCENT"],
                                on_click=send_message,
                            ),
                        ],
                        spacing=4,
                    ),
                ],
                spacing=0,
            ),
            padding=ft.padding.symmetric(horizontal=8, vertical=6),
            border=ft.border.only(top=ft.BorderSide(1, c["BORDER"])),
        )

        page.add(ft.SafeArea(ft.Column([header, chat_list, bottom_bar], expand=True, spacing=0), expand=True))
        page.update()

    show_main_menu()


ft.app(target=main)
