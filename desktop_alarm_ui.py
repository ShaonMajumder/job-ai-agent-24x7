import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

import alert_engine
import db

# Palette aligned with the Gov Job Circular AI Agent dark-slate web UI
BG_CANVAS = "#0B1120"
BG_CARD = "#131C31"
BG_CARD_ALT = "#182238"
BG_INPUT = "#0F172A"
BG_ROW_EVEN = "#111A2E"
BG_ROW_ODD = "#152036"
BG_SELECT = "#1D4ED8"

BORDER_SUBTLE = "#24324D"
BORDER_ACCENT = "#33476B"

TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

ACCENT_CYAN = "#38BDF8"
ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"
ACCENT_GREEN_BG = "#064E3B"
ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_BG = "#451A03"
ACCENT_RED = "#EF4444"
ACCENT_RED_DARK = "#B91C1C"
ACCENT_RED_BG = "#450A0A"


class JobOfferAlarmDesktopWindow:
    """
    Modern dark-slate desktop command center (Tkinter/ttk) showing active & recent
    inbox alerts with live KPI cards, filtering, and explicit 'Accept / Stop Alarm' control.
    """

    def __init__(
        self,
        db_path: Path | str = Path("data") / "circulars.db",
        *,
        refresh_interval_ms: int = 1500,
        alarm_manager: alert_engine.JobOfferAlarmManager | None = None,
        play_audio: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.refresh_interval_ms = max(400, int(refresh_interval_ms))
        self.play_audio = play_audio
        self._owns_alarm_manager = alarm_manager is None
        self._alarm_manager = alarm_manager or alert_engine.JobOfferAlarmManager(
            self.db_path,
            play_audio=self.play_audio,
        )
        self._selected_message_id: str | None = None
        self._rows_by_id: dict[str, dict[str, Any]] = {}
        self._after_id: str | None = None
        self._closing = False

        db.init_db(self.db_path)

        self.root = tk.Tk()
        self.root.title("Inbox Job Offer & Alert Command Center")
        self.root.geometry("1120x680")
        self.root.minsize(900, 560)
        self.root.configure(bg=BG_CANVAS)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._configure_styles()
        self._build_ui()
        self._alarm_manager.start()
        self.refresh_alerts()
        self._schedule_refresh()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_CARD_ALT,
            foreground=TEXT_PRIMARY,
            arrowcolor=ACCENT_CYAN,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            padding=(8, 5),
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRIMARY)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
        )

        style.configure(
            "Dark.Treeview",
            background=BG_ROW_EVEN,
            foreground=TEXT_PRIMARY,
            fieldbackground=BG_ROW_EVEN,
            borderwidth=0,
            rowheight=32,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Dark.Treeview.Heading",
            background=BG_CARD_ALT,
            foreground=TEXT_SECONDARY,
            relief="flat",
            borderwidth=0,
            padding=(10, 8),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Dark.Treeview.Heading",
            background=[("active", BORDER_SUBTLE)],
            foreground=[("active", TEXT_PRIMARY)],
        )
        style.map(
            "Dark.Treeview",
            background=[("selected", BG_SELECT)],
            foreground=[("selected", "#FFFFFF")],
        )

        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BG_CARD_ALT,
            troughcolor=BG_CANVAS,
            bordercolor=BG_CANVAS,
            arrowcolor=TEXT_SECONDARY,
        )
        style.configure(
            "Dark.Horizontal.TScrollbar",
            background=BG_CARD_ALT,
            troughcolor=BG_CANVAS,
            bordercolor=BG_CANVAS,
            arrowcolor=TEXT_SECONDARY,
        )

    def _make_pill_button(
        self,
        parent: tk.Widget,
        *,
        text: str,
        command: Any,
        bg: str = BG_CARD_ALT,
        fg: str = TEXT_PRIMARY,
        active_bg: str = BORDER_SUBTLE,
        border_color: str = BORDER_ACCENT,
        font: tuple[str, int, str] = ("Segoe UI", 9, "bold"),
        padx: int = 14,
        pady: int = 6,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground="#FFFFFF",
            font=font,
            padx=padx,
            pady=pady,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground=border_color,
            highlightcolor=ACCENT_CYAN,
            cursor="hand2",
        )

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=BG_CANVAS)
        container.pack(fill=tk.BOTH, expand=True, padx=18, pady=14)

        # --- Top Brand Header ---
        header = tk.Frame(container, bg=BG_CANVAS)
        header.pack(fill=tk.X, pady=(0, 12))

        title_col = tk.Frame(header, bg=BG_CANVAS)
        title_col.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            title_col,
            text="24/7 AUTONOMOUS INBOX WATCHER  •  100% LOCALLY HOSTED",
            bg=BG_CANVAS,
            fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor=tk.W)

        tk.Label(
            title_col,
            text="Inbox Job Offer & Alert Command Center",
            bg=BG_CANVAS,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor=tk.W, pady=(2, 1))

        tk.Label(
            title_col,
            text="Real-time IMAP triage, local Qwen3 classification, persistent job-offer alarms & reply tracking",
            bg=BG_CANVAS,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 9),
        ).pack(anchor=tk.W)

        right_controls = tk.Frame(header, bg=BG_CANVAS)
        right_controls.pack(side=tk.RIGHT, anchor=tk.N, pady=(4, 0))

        self.status_pill_var = tk.StringVar(value="● Alarm Engine Ready")
        self.status_pill = tk.Label(
            right_controls,
            textvariable=self.status_pill_var,
            bg=BG_CARD,
            fg=ACCENT_GREEN,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        self.status_pill.pack(side=tk.LEFT, padx=(0, 8))

        self.host_pill = tk.Label(
            right_controls,
            text="Local SQLite + TTS",
            bg="#0C243C",
            fg=ACCENT_CYAN,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            highlightthickness=1,
            highlightbackground="#1E4976",
        )
        self.host_pill.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_test_voice = self._make_pill_button(
            right_controls,
            text="Test Voice",
            command=self.on_test_voice,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
        )
        self.btn_test_voice.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_refresh = self._make_pill_button(
            right_controls,
            text="Refresh Now",
            command=self.refresh_alerts,
            bg="#F8FAFC",
            fg="#0F172A",
            active_bg="#E2E8F0",
            border_color="#F8FAFC",
        )
        self.btn_refresh.pack(side=tk.LEFT)

        # --- 4 KPI Stat Cards (Matching Web UI Metric Strip) ---
        kpi_row = tk.Frame(container, bg=BG_CANVAS)
        kpi_row.pack(fill=tk.X, pady=(0, 12))
        for col_idx in range(4):
            kpi_row.columnconfigure(col_idx, weight=1, uniform="kpi")

        self.kpi_total_var = tk.StringVar(value="0")
        self.kpi_active_offers_var = tk.StringVar(value="0")
        self.kpi_opportunities_var = tk.StringVar(value="0")
        self.kpi_acknowledged_var = tk.StringVar(value="0")

        self._create_kpi_card(kpi_row, 0, "TOTAL INBOX ALERTS", self.kpi_total_var, TEXT_PRIMARY, (0, 6))
        self._create_kpi_card(kpi_row, 1, "ACTIVE OFFER ALARMS", self.kpi_active_offers_var, ACCENT_RED, (6, 6))
        self._create_kpi_card(kpi_row, 2, "OFFERS & INTERVIEWS", self.kpi_opportunities_var, ACCENT_CYAN, (6, 6))
        self._create_kpi_card(kpi_row, 3, "ACCEPTED / REPLIED", self.kpi_acknowledged_var, ACCENT_GREEN, (6, 0))

        # --- Active Alarm Banner & Action Controls ---
        self.banner_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            padx=14,
            pady=10,
        )
        self.banner_card.pack(fill=tk.X, pady=(0, 10))

        banner_left = tk.Frame(self.banner_card, bg=BG_CARD)
        banner_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.banner_badge_var = tk.StringVar(value="STANDBY")
        self.banner_badge = tk.Label(
            banner_left,
            textvariable=self.banner_badge_var,
            bg=ACCENT_GREEN_BG,
            fg=ACCENT_GREEN,
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=3,
        )
        self.banner_badge.pack(side=tk.LEFT, padx=(0, 10))

        self.banner_var = tk.StringVar(value="No active job offer alarm. All job offer alarms acknowledged.")
        self.banner_label = tk.Label(
            banner_left,
            textvariable=self.banner_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 10, "bold"),
            anchor=tk.W,
        )
        self.banner_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        banner_actions = tk.Frame(self.banner_card, bg=BG_CARD)
        banner_actions.pack(side=tk.RIGHT)

        self.btn_accept_alarm = self._make_pill_button(
            banner_actions,
            text="Accept / Stop Alarm",
            command=self.on_accept_selected_alarm,
            bg=ACCENT_RED_DARK,
            fg="#FFFFFF",
            active_bg="#991B1B",
            border_color=ACCENT_RED,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=6,
        )
        self.btn_accept_alarm.pack(side=tk.LEFT)

        self.btn_mark_replied = self._make_pill_button(
            banner_actions,
            text="Mark Replied",
            command=self.on_mark_replied,
            bg=BG_CARD_ALT,
            fg=TEXT_PRIMARY,
        )
        self.btn_mark_replied.pack(side=tk.LEFT, padx=(8, 0))

        self.btn_dismiss = self._make_pill_button(
            banner_actions,
            text="Dismiss",
            command=self.on_dismiss,
            bg=BG_CARD_ALT,
            fg=TEXT_SECONDARY,
        )
        self.btn_dismiss.pack(side=tk.LEFT, padx=(8, 0))

        # --- Search & Category Filter Bar ---
        filter_bar = tk.Frame(container, bg=BG_CANVAS)
        filter_bar.pack(fill=tk.X, pady=(0, 10))

        search_wrap = tk.Frame(
            filter_bar,
            bg=BG_INPUT,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            padx=10,
            pady=5,
        )
        search_wrap.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        tk.Label(
            search_wrap,
            text="⌕",
            bg=BG_INPUT,
            fg=TEXT_MUTED,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.search_var = tk.StringVar(value="")
        self.search_var.trace_add("write", lambda *_: self.refresh_alerts())
        self.search_entry = tk.Entry(
            search_wrap,
            textvariable=self.search_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=ACCENT_CYAN,
            relief=tk.FLAT,
            font=("Segoe UI", 9),
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.category_filter_var = tk.StringVar(value="All Categories")
        self.category_combo = ttk.Combobox(
            filter_bar,
            textvariable=self.category_filter_var,
            state="readonly",
            style="Dark.TCombobox",
            width=22,
            values=[
                "All Categories",
                "job_offer",
                "business_offer",
                "scheduling_request",
                "scheduled_interview",
                "other",
            ],
        )
        self.category_combo.pack(side=tk.RIGHT)
        self.category_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_alerts())

        # --- Data Table Card ---
        table_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        table_card.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        columns = ("category", "alarm_state", "reply_status", "sender", "subject", "summary")
        self.tree = ttk.Treeview(
            table_card,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Dark.Treeview",
        )
        self.tree.heading("category", text="CATEGORY")
        self.tree.heading("alarm_state", text="ALARM STATE")
        self.tree.heading("reply_status", text="REPLY STATUS")
        self.tree.heading("sender", text="SENDER")
        self.tree.heading("subject", text="SUBJECT")
        self.tree.heading("summary", text="ROLE / OFFER SUMMARY")

        self.tree.column("category", width=140, anchor=tk.W)
        self.tree.column("alarm_state", width=125, anchor=tk.W)
        self.tree.column("reply_status", width=105, anchor=tk.W)
        self.tree.column("sender", width=215, anchor=tk.W)
        self.tree.column("subject", width=250, anchor=tk.W)
        self.tree.column("summary", width=240, anchor=tk.W)

        self.tree.tag_configure("even", background=BG_ROW_EVEN, foreground=TEXT_PRIMARY)
        self.tree.tag_configure("odd", background=BG_ROW_ODD, foreground=TEXT_PRIMARY)
        self.tree.tag_configure("active_offer", background="#3B1219", foreground="#FECACA")
        self.tree.tag_configure("offer_ack", background="#0D2E26", foreground="#A7F3D0")
        self.tree.tag_configure("interview", background="#172A46", foreground="#BAE6FD")
        self.tree.tag_configure("noise", background=BG_ROW_EVEN, foreground=TEXT_SECONDARY)

        vsb = ttk.Scrollbar(table_card, orient=tk.VERTICAL, command=self.tree.yview, style="Dark.Vertical.TScrollbar")
        hsb = ttk.Scrollbar(table_card, orient=tk.HORIZONTAL, command=self.tree.xview, style="Dark.Horizontal.TScrollbar")
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_card.rowconfigure(0, weight=1)
        table_card.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        # --- Selected Message Inspector Card ---
        detail_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            padx=14,
            pady=10,
        )
        detail_card.pack(fill=tk.X)

        detail_header = tk.Frame(detail_card, bg=BG_CARD)
        detail_header.pack(fill=tk.X, pady=(0, 4))

        tk.Label(
            detail_header,
            text="SELECTED MESSAGE INSPECTOR",
            bg=BG_CARD,
            fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)

        self.detail_meta_var = tk.StringVar(value="")
        tk.Label(
            detail_header,
            textvariable=self.detail_meta_var,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Consolas", 8),
        ).pack(side=tk.RIGHT)

        self.detail_var = tk.StringVar(
            value="Select any row above to inspect classification reasoning, spoken phrase, and alarm controls."
        )
        tk.Label(
            detail_card,
            textvariable=self.detail_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            wraplength=1050,
            justify=tk.LEFT,
            anchor=tk.W,
        ).pack(fill=tk.X)

    def _create_kpi_card(
        self,
        parent: tk.Widget,
        col: int,
        label: str,
        value_var: tk.StringVar,
        value_color: str,
        padx: tuple[int, int],
    ) -> None:
        card = tk.Frame(
            parent,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            padx=14,
            pady=10,
        )
        card.grid(row=0, column=col, sticky="nsew", padx=padx)

        tk.Label(
            card,
            text=label,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor=tk.W)

        tk.Label(
            card,
            textvariable=value_var,
            bg=BG_CARD,
            fg=value_color,
            font=("Segoe UI", 20, "bold"),
        ).pack(anchor=tk.W, pady=(2, 0))

    def _on_tree_select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        if not selection:
            self._selected_message_id = None
            return
        msg_id = selection[0]
        self._selected_message_id = msg_id
        row = self._rows_by_id.get(msg_id)
        if row:
            self._update_detail_text(row)

    def _update_detail_text(self, row: dict[str, Any]) -> None:
        summary = row.get("offer_summary") or row.get("role_summary") or row.get("proposed_times") or "-"
        phrase = row.get("spoken_phrase") or alert_engine.resolve_spoken_phrase(row.get("category", "")) or "-"
        accepted_label = (
            "ACCEPTED (Silenced)"
            if int(row.get("alarm_accepted") or 0) == 1
            else ("ACTIVE LOOP" if row.get("category") == "job_offer" else "Alerted / Logged")
        )
        self.detail_meta_var.set(f"ID: {row.get('message_id') or '-'}")
        self.detail_var.set(
            f"Category: {row.get('category')}   •   Alarm: {accepted_label}   •   "
            f"Voice Phrase: \"{phrase}\"   •   Summary: {summary}"
        )

    def _get_active_job_offer_ids(self) -> list[str]:
        """Return message_ids for all currently unaccepted job_offer rows in SQLite."""
        ids: list[str] = []
        try:
            for row in db.get_unaccepted_job_offers(self.db_path) or []:
                mid = str(row.get("message_id") or "").strip()
                if mid and mid not in ids:
                    ids.append(mid)
        except Exception:
            pass

        try:
            import sqlite3

            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            try:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(email_alerts)").fetchall()}
                if "message_id" in cols:
                    where = ["category = 'job_offer'", "COALESCE(alarm_accepted, 0) != 1"]
                    if "dismissed" in cols:
                        where.append("COALESCE(dismissed, 0) != 1")
                    if "is_dismissed" in cols:
                        where.append("COALESCE(is_dismissed, 0) != 1")
                    cur = conn.execute(f"SELECT message_id FROM email_alerts WHERE {' AND '.join(where)}")
                    for (mid,) in cur.fetchall():
                        s = str(mid or "").strip()
                        if s and s not in ids:
                            ids.append(s)
            finally:
                conn.close()
        except Exception:
            pass

        return ids

    def refresh_alerts(self) -> None:
        """Reload rows from SQLite and update KPI cards, alarm banner & table."""
        if self._closing:
            return
        try:
            unaccepted_offers = db.get_unaccepted_job_offers(self.db_path)
            recent_rows = db.get_recent_email_alerts(self.db_path, limit=150)
        except Exception as exc:
            self.banner_var.set(f"DB read error: {exc}")
            return

        total_count = len(recent_rows)
        active_count = len(unaccepted_offers)
        opportunities_count = sum(
            1
            for r in recent_rows
            if str(r.get("category") or "")
            in {"job_offer", "business_offer", "scheduling_request", "scheduled_interview"}
        )
        ack_count = sum(
            1
            for r in recent_rows
            if int(r.get("alarm_accepted") or 0) == 1
            or str(r.get("reply_status") or "") in {"replied", "dismissed"}
        )

        self.kpi_total_var.set(str(total_count))
        self.kpi_active_offers_var.set(str(active_count))
        self.kpi_opportunities_var.set(str(opportunities_count))
        self.kpi_acknowledged_var.set(str(ack_count))

        if active_count > 0:
            first_offer = unaccepted_offers[0]
            self.status_pill_var.set(f"● ACTIVE ALARM ({active_count})")
            self.status_pill.configure(fg=ACCENT_RED, bg=ACCENT_RED_BG, highlightbackground=ACCENT_RED)
            self.banner_card.configure(bg="#2A0E14", highlightbackground=ACCENT_RED)
            self.banner_badge_var.set("URGENT OFFER")
            self.banner_badge.configure(bg=ACCENT_RED, fg="#FFFFFF")
            self.banner_label.configure(bg="#2A0E14", fg="#FECACA")
            self.banner_var.set(
                f"ACTIVE JOB OFFER ALARM ({active_count}): "
                f"{first_offer.get('subject') or '(no subject)'}  —  {first_offer.get('sender') or 'unknown'}"
            )
            self.btn_accept_alarm.configure(
                text=f"Accept / Stop Alarm ({active_count})",
                bg=ACCENT_RED,
                fg="#FFFFFF",
                state=tk.NORMAL,
            )
            if not self._alarm_manager.is_running:
                self._alarm_manager.start()
        else:
            self.status_pill_var.set("● Alarm Loop Armed")
            self.status_pill.configure(fg=ACCENT_GREEN, bg=BG_CARD, highlightbackground=BORDER_SUBTLE)
            self.banner_card.configure(bg=BG_CARD, highlightbackground=BORDER_SUBTLE)
            self.banner_badge_var.set("ALL CLEAR")
            self.banner_badge.configure(bg=ACCENT_GREEN_BG, fg=ACCENT_GREEN)
            self.banner_label.configure(bg=BG_CARD, fg=TEXT_PRIMARY)
            self.banner_var.set("No active job offer alarm. All job offer alarms acknowledged.")
            self.btn_accept_alarm.configure(
                text="Accept / Stop Alarm",
                bg=BG_CARD_ALT,
                fg=TEXT_SECONDARY,
                state=tk.NORMAL,
            )

        query = self.search_var.get().strip().lower()
        selected_cat = self.category_filter_var.get().strip()

        prev_selected = self._selected_message_id
        self._rows_by_id = {}

        for item in self.tree.get_children():
            self.tree.delete(item)

        visible_idx = 0
        for row in recent_rows:
            msg_id = str(row.get("message_id") or "")
            if not msg_id:
                continue

            cat = str(row.get("category") or "other")
            if selected_cat and selected_cat != "All Categories" and cat != selected_cat:
                continue

            sender_str = str(row.get("sender") or "")
            subject_str = str(row.get("subject") or "")
            summary = str(
                row.get("offer_summary")
                or row.get("role_summary")
                or row.get("proposed_times")
                or ""
            )

            if query:
                haystack = f"{cat} {sender_str} {subject_str} {summary}".lower()
                if query not in haystack:
                    continue

            self._rows_by_id[msg_id] = row
            accepted = int(row.get("alarm_accepted") or 0) == 1
            if cat == "job_offer" and not accepted:
                alarm_state = "ACTIVE ALARM"
                row_tag = "active_offer"
            elif accepted:
                alarm_state = "ACCEPTED"
                row_tag = "offer_ack" if cat == "job_offer" else ("even" if visible_idx % 2 == 0 else "odd")
            elif int(row.get("alarm_spoken") or 0) == 1:
                alarm_state = "SPOKEN"
                row_tag = "interview"
            elif cat in {"business_offer", "scheduling_request", "scheduled_interview"}:
                alarm_state = "ALERTED"
                row_tag = "interview"
            else:
                alarm_state = "FILTERED"
                row_tag = "noise" if visible_idx % 2 == 0 else "odd"

            self.tree.insert(
                "",
                tk.END,
                iid=msg_id,
                tags=(row_tag,),
                values=(
                    cat,
                    alarm_state,
                    row.get("reply_status") or "none",
                    sender_str,
                    subject_str,
                    summary,
                ),
            )
            visible_idx += 1

        target_id = None
        if prev_selected and prev_selected in self._rows_by_id:
            target_id = prev_selected
        elif unaccepted_offers:
            cand = str(unaccepted_offers[0].get("message_id") or "")
            if cand in self._rows_by_id:
                target_id = cand

        if target_id:
            self._selected_message_id = target_id
            self.tree.selection_set(target_id)
            self.tree.focus(target_id)
            self._update_detail_text(self._rows_by_id[target_id])

    def _resolve_target_message_id(self) -> str | None:
        if self._selected_message_id and self._selected_message_id in self._rows_by_id:
            return self._selected_message_id
        unaccepted = db.get_unaccepted_job_offers(self.db_path)
        if unaccepted:
            return str(unaccepted[0].get("message_id") or "")
        return None

    def on_accept_selected_alarm(self) -> None:
        """Accept/stop active job offer alarm(s) and immediately silence audio loop."""
        active_ids = self._get_active_job_offer_ids()
        target_id = self._resolve_target_message_id()

        if target_id and target_id not in active_ids:
            active_ids.insert(0, target_id)

        if not active_ids:
            alert_engine.stop_alarm_playback()
            if hasattr(self._alarm_manager, "stop_all_alarms"):
                self._alarm_manager.stop_all_alarms()
            self.refresh_alerts()
            messagebox.showinfo("Alarm Control", "There is no active job offer alarm to accept.")
            return

        # Stop playback immediately before/during DB update so there is zero delay
        alert_engine.stop_alarm_playback()
        if hasattr(self._alarm_manager, "stop_all_alarms"):
            self._alarm_manager.stop_all_alarms()

        for mid in active_ids:
            self._alarm_manager.accept_offer(mid)

        # Ensure audio stays stopped after DB commit
        alert_engine.stop_alarm_playback()
        self.refresh_alerts()

    def on_mark_replied(self) -> None:
        target_id = self._resolve_target_message_id()
        if not target_id:
            return
        db.update_email_reply_status(self.db_path, target_id, "replied")
        self.refresh_alerts()

    def on_dismiss(self) -> None:
        target_id = self._resolve_target_message_id()
        if not target_id:
            return
        db.accept_email_alarm(self.db_path, target_id)
        db.update_email_reply_status(self.db_path, target_id, "dismissed")
        self.refresh_alerts()

    def on_test_voice(self) -> None:
        if not self.play_audio:
            return
        threading.Thread(
            target=alert_engine.speak_phrase,
            args=("New job offer",),
            daemon=True,
        ).start()

    def _schedule_refresh(self) -> None:
        if self._closing:
            return
        self._after_id = self.root.after(self.refresh_interval_ms, self._tick)

    def _tick(self) -> None:
        if self._closing:
            return
        self.refresh_alerts()
        self._schedule_refresh()

    def on_close(self) -> None:
        self._closing = True
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self._owns_alarm_manager:
            self._alarm_manager.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def launch_desktop_alarm_window(
    db_path: Path | str = Path("data") / "circulars.db",
    *,
    refresh_interval_ms: int = 1500,
    play_audio: bool = True,
) -> None:
    """Entry point to launch the desktop job-offer alarm control window."""
    app = JobOfferAlarmDesktopWindow(
        db_path=db_path,
        refresh_interval_ms=refresh_interval_ms,
        play_audio=play_audio,
    )
    app.run()


if __name__ == "__main__":
    default_db = Path("data") / "circulars.db"
    try:
        import config as cfg  # type: ignore

        if hasattr(cfg, "DB_PATH"):
            default_db = Path(cfg.DB_PATH)
    except ImportError:
        pass
    launch_desktop_alarm_window(db_path=default_db)
