"""MailMind - AI email assistant. This file is the window; the logic lives in backend/."""
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from tkinter import messagebox

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from backend import ai, gmail
from backend import database as db

# ---------------- look ----------------
BG, CARD, CARD2 = "#0B0D10", "#15181E", "#20242C"
GOLD, GOLD_DARK, DARK = "#D4AF37", "#8C7324", "#111111"
TEXT, MUTED, RED, TEAL, PURPLE = "#FFFFFF", "#9AA3B2", "#E5484D", "#2FA37A", "#8B5CF6"
PRIORITY_COLOR = {"Urgent": RED, "Important": "#D4A72C", "Normal": "#3B82F6", "Low": "#8B93A1"}
FONT = "Segoe UI"
PAGES = ["Dashboard", "Inbox", "Analyzer", "Action Centre", "Settings"]
RANGES = {"Today": 1, "Last 3 days": 3, "Last 7 days": 7, "Last 30 days": 30}


def text(parent, value="", size=13, color=TEXT, bold=False, **options):
    return ctk.CTkLabel(parent, text=value, text_color=color,
                        font=(FONT, size, "bold" if bold else "normal"), **options)


def button(parent, label, command, kind="primary", **options):
    look = {"primary": dict(fg_color=GOLD, hover_color="#E6C55A", text_color=DARK),
            "ghost": dict(fg_color=CARD2, hover_color="#2C323C", text_color=TEXT),
            "danger": dict(fg_color="#7A2E2E", hover_color="#9C3A3A", text_color=TEXT)}[kind]
    options.setdefault("height", 36)
    return ctk.CTkButton(parent, text=label, command=command, corner_radius=8,
                         font=(FONT, 13, "bold"), **look, **options)


def card(parent, **options):
    return ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12, **options)


def on_click(widget, command):
    """Make a widget and everything inside it clickable."""
    widget.bind("<Button-1>", lambda event: command())
    for child in widget.winfo_children():
        on_click(child, command)


def short(value, length):
    value = " ".join((value or "").split())
    return value if len(value) <= length else value[:length - 1] + "…"


def when(seconds, full=False):
    moment = datetime.fromtimestamp(seconds or 0)
    if full:
        return moment.strftime("%d %b %Y, %I:%M %p")
    return moment.strftime("%I:%M %p" if moment.date() == date.today() else "%d %b")


def sender_name(email):
    name, address = parseaddr(email["sender"] or "")
    return name or address or "Unknown sender"


class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        ctk.set_appearance_mode("dark")
        self.title("MailMind - AI Email Assistant")
        self.geometry("1200x700")
        self.minsize(1000, 600)
        db.initialize_database()

        self.accounts = {}          # email address -> label
        self.account = ""           # the selected address
        self.page = "Dashboard"
        self.filter = "All"         # Inbox priority filter
        self.selected = None        # email open in the Inbox
        self.busy = False           # a fetch is running
        self.clutter_free = False   # Inbox hides promotions and low-priority mail
        self.search = ""            # Inbox search text
        self.status = ctk.StringVar()
        self.date_from = ctk.StringVar(value=date.today().isoformat())   # date range on the Dashboard
        self.date_to = ctk.StringVar(value=date.today().isoformat())
        self.progress = ctk.DoubleVar()

        self.build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True)
        self.reload_accounts()

    # ---------------- navigation ----------------

    def build_sidebar(self):
        bar = ctk.CTkFrame(self, width=210, fg_color=CARD, corner_radius=0)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)
        text(bar, "MAIL MIND", 22, GOLD, bold=True).pack(pady=(28, 24))
        self.nav = {}
        for name in PAGES:
            self.nav[name] = ctk.CTkButton(
                bar, text=name, anchor="w", height=40, corner_radius=8, font=(FONT, 14),
                fg_color="transparent", hover_color=CARD2, command=lambda page=name: self.show(page))
            self.nav[name].pack(fill="x", padx=12, pady=3)
        button(bar, "+ Add account", self.add_account, "ghost").pack(side="bottom", fill="x", padx=12, pady=(8, 18))
        self.account_menu = ctk.CTkOptionMenu(
            bar, command=self.select_account, dynamic_resizing=False, font=(FONT, 12),
            fg_color=CARD2, button_color=CARD2, button_hover_color=GOLD_DARK)
        self.account_menu.pack(side="bottom", fill="x", padx=12)
        text(bar, "ACCOUNT", 11, MUTED).pack(side="bottom", anchor="w", padx=14)

    def show(self, page=None):
        """Clear the content area and draw a page (the current one again if none is given)."""
        self.page = page or self.page
        for name, nav_button in self.nav.items():
            active = name == self.page
            nav_button.configure(fg_color=GOLD if active else "transparent",
                                 text_color=DARK if active else TEXT)
        for widget in self.content.winfo_children():
            widget.destroy()
        if not self.account and self.page != "Settings":
            self.header(self.page, "No Gmail account connected yet")
            button(self.content, "+ Add a Gmail account", self.add_account).pack(pady=60)
            return
        getattr(self, "page_" + self.page.lower().replace(" ", "_"))()

    def header(self, title, subtitle=""):
        head = ctk.CTkFrame(self.content, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(24, 12))
        left = ctk.CTkFrame(head, fg_color="transparent")
        left.pack(side="left")
        text(left, title, 26, bold=True).pack(anchor="w")
        text(left, subtitle, 13, MUTED).pack(anchor="w")
        return head

    # ---------------- accounts ----------------

    def reload_accounts(self, select=None):
        self.accounts = {a["email"]: a["label"] for a in db.get_accounts()}
        addresses = list(self.accounts)
        if select in self.accounts:
            self.account = select
        elif self.account not in self.accounts:
            self.account = addresses[0] if addresses else ""
        self.account_menu.configure(values=addresses or ["No account"])
        self.account_menu.set(self.account or "No account")
        self.show()

    def select_account(self, address):
        if address in self.accounts:
            self.account, self.selected = address, None
            self.show()

    def add_account(self):
        label = ctk.CTkInputDialog(title="Add Gmail account",
                                   text="Short name for this account (for example: personal)").get_input()
        if not label:
            return
        label = label.strip()
        if not gmail.valid_label(label):
            messagebox.showerror("Invalid name", "Use only letters, numbers, - and _.", parent=self)
            return

        def work():     # runs in the background so the window stays responsive
            try:
                _, address = gmail.connect(label)
                db.save_account(address, label)
                self.after(0, lambda: self.reload_accounts(address))
            except Exception as error:
                self.after(0, lambda m=str(error): messagebox.showerror("Sign-in failed", m, parent=self))

        threading.Thread(target=work, daemon=True).start()

    def remove_account(self, address):
        if messagebox.askyesno(
                "Remove account",
                f"Remove {address} from MailMind?\n\nIts saved emails and tasks will be deleted "
                "from this app. Nothing is changed in Gmail.", parent=self):
            gmail.remove_token(self.accounts[address])
            db.delete_account(address)
            self.reload_accounts()

    # ---------------- fetching mail ----------------

    def set_range(self, name):
        """A preset fills in the two date boxes; they can still be edited by hand."""
        self.date_from.set((date.today() - timedelta(days=RANGES[name] - 1)).isoformat())
        self.date_to.set(date.today().isoformat())

    def fetch_range(self):
        """Fetch every email received from the From date to the To date, both included."""
        try:
            first, last = date.fromisoformat(self.date_from.get().strip()), date.fromisoformat(self.date_to.get().strip())
        except ValueError:
            messagebox.showerror("Invalid date", "Write both dates as YYYY-MM-DD, for example 2026-11-30.", parent=self)
            return
        if last < first:
            messagebox.showerror("Invalid range", "The To date is earlier than the From date.", parent=self)
            return
        midnight = datetime.min.time()
        self.fetch(datetime.combine(first, midnight).timestamp(),
                   datetime.combine(last + timedelta(days=1), midnight).timestamp())

    def fetch(self, since=None, until=None):
        """Analyse mail between two times; with no times, sync mail newer than the latest saved email."""
        if self.busy:
            return
        account, label = self.account, self.accounts[self.account]
        if since is None:
            saved = db.get_emails(account)
            since = saved[0]["received_at"] if saved else time.time() - 7 * 86400

        def progress(done, total, provider):
            via = f"  ·  via {provider}" if provider else ""
            self.after(0, lambda: (self.progress.set(done / total if total else 1),
                                   self.status.set(f"Analysing {done} of {total}{via}")))

        def work():
            try:
                service, _ = gmail.connect(label)
                analysed, failed = gmail.fetch_emails(
                    service, since, until, db.get_saved_ids(account),
                    lambda email: db.save_email(account, email), progress)
                message = f"Done: {analysed} new email(s) analysed" if analysed or failed else "No new emails."
                message += f", {failed} failed." if failed else ""
            except Exception as error:
                message = f"Fetch failed: {error}"
            self.after(0, lambda: self.fetch_finished(message))

        self.busy = True
        self.progress.set(0)
        self.status.set("Connecting to Gmail...")
        self.show()
        threading.Thread(target=work, daemon=True).start()

    def fetch_finished(self, message):
        self.busy = False
        self.status.set(message)
        self.show()

    # ---------------- shared pieces ----------------

    def email_row(self, parent, email):
        """One email in a list: sender, time, subject, priority and category."""
        row = ctk.CTkFrame(parent, fg_color=CARD2, corner_radius=8, cursor="hand2")
        row.pack(fill="x", pady=3, padx=2)
        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(6, 0))
        text(top, short(sender_name(email), 28), 13, bold=True, height=20).pack(side="left")
        text(top, when(email["received_at"]), 11, MUTED, height=20).pack(side="right")
        text(row, short(email["subject"], 44), 12, height=20, anchor="w").pack(fill="x", padx=12)
        tags = ctk.CTkFrame(row, fg_color="transparent")
        tags.pack(fill="x", padx=12, pady=(0, 6))
        text(tags, "●", 11, PRIORITY_COLOR[email["priority"]], height=18).pack(side="left")
        text(tags, f" {email['priority']}  ·  {email['category']}", 11, MUTED, height=18).pack(side="left")
        on_click(row, lambda: self.open_email(email["email_id"]))

    def open_email(self, email_id):
        self.selected = email_id
        if self.page == "Inbox":
            self.read()
        else:
            self.filter = "All"
            self.show("Inbox")

    # ---------------- Dashboard ----------------

    def page_dashboard(self):
        emails = db.get_emails(self.account)
        open_tasks = [task for task in db.get_tasks(self.account) if not task["done"]]
        self.header("Dashboard", self.account)

        stats = ctk.CTkFrame(self.content, fg_color="transparent")
        stats.pack(fill="x", padx=22)
        for column, (name, value) in enumerate([
                ("EMAILS", len(emails)),
                ("URGENT", sum(e["priority"] == "Urgent" for e in emails)),
                ("IMPORTANT", sum(e["priority"] == "Important" for e in emails)),
                ("OPEN TASKS", len(open_tasks))]):
            box = card(stats)
            box.grid(row=0, column=column, padx=6, sticky="ew")
            stats.grid_columnconfigure(column, weight=1, uniform="stat")
            text(box, name, 11, MUTED, bold=True).pack(anchor="w", padx=18, pady=(14, 0))
            text(box, str(value), 30, bold=True).pack(anchor="w", padx=18, pady=(0, 12))

        box = card(self.content)
        box.pack(fill="x", padx=28, pady=14)
        text(box, "Get mail", 16, bold=True).pack(anchor="w", padx=18, pady=(14, 0))
        text(box, "Only emails that are not saved yet are analysed.", 12, MUTED).pack(anchor="w", padx=18)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=10)
        state = "disabled" if self.busy else "normal"
        button(row, "Sync new mail", self.fetch, state=state).pack(side="left")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 10))
        text(row, "Or a date range:", 12, MUTED).pack(side="left")
        for name, variable in (("From", self.date_from), ("To", self.date_to)):
            text(row, name, 12, MUTED).pack(side="left", padx=(12, 6))
            ctk.CTkEntry(row, textvariable=variable, width=110, fg_color=CARD2, border_color=GOLD_DARK).pack(side="left")
        period = ctk.CTkOptionMenu(row, values=list(RANGES), width=130, fg_color=CARD2, button_color=CARD2,
                                   button_hover_color=GOLD_DARK, command=self.set_range)
        period.set("Quick pick")
        period.pack(side="left", padx=12)
        button(row, "Fetch range", self.fetch_range, "ghost", width=110, state=state).pack(side="left")
        ctk.CTkProgressBar(box, variable=self.progress, progress_color=GOLD, fg_color=CARD2).pack(fill="x", padx=18)
        text(box, textvariable=self.status, size=12, color=MUTED).pack(anchor="w", padx=18, pady=(2, 12))

        box = card(self.content)
        box.pack(fill="both", expand=True, padx=28, pady=(0, 20))
        text(box, "Needs your attention", 16, bold=True).pack(anchor="w", padx=18, pady=(14, 6))
        attention = [e for e in emails if e["priority"] in ("Urgent", "Important")][:6]
        holder = ctk.CTkScrollableFrame(box, fg_color="transparent")
        holder.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        for email in attention:
            self.email_row(holder, email)
        if not attention:
            text(holder, "Nothing urgent or important right now.", 13, MUTED).pack(pady=20)

    # ---------------- Inbox ----------------

    def page_inbox(self):
        head = self.header("Inbox", self.account)
        button(head, "Clear inbox", self.clear_inbox, "danger", width=110).pack(side="right")
        choose = ctk.CTkSegmentedButton(
            head, values=["All"] + ai.PRIORITIES, command=self.set_filter, font=(FONT, 12),
            fg_color=CARD, unselected_color=CARD, selected_color=GOLD_DARK, selected_hover_color=GOLD_DARK)
        choose.set(self.filter)
        choose.pack(side="right", padx=12)

        body = ctk.CTkFrame(self.content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=28, pady=(0, 20))
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.pack(side="left", fill="y", padx=(0, 14))
        tools = ctk.CTkFrame(left, fg_color="transparent")
        tools.pack(fill="x", pady=(0, 8))
        find = ctk.CTkEntry(tools, placeholder_text="Search sender, subject or summary", fg_color=CARD,
                            border_color=CARD2, height=36)
        find.pack(side="left", fill="x", expand=True, padx=(0, 8))
        if self.search:
            find.insert(0, self.search)
        find.bind("<KeyRelease>", lambda event: self.fill_list(find.get()))
        on = self.clutter_free
        ctk.CTkButton(tools, text="✓ Clutter-free on" if on else "✨ Clutter-free mode", width=160, height=36,
                      corner_radius=18, font=(FONT, 13, "bold"), text_color=TEXT, command=self.toggle_clutter,
                      fg_color=TEAL if on else PURPLE, hover_color="#258463" if on else "#7C3AED").pack(side="left")
        self.count = text(left, "", 12, MUTED)
        self.count.pack(anchor="w", padx=4)
        self.listing = ctk.CTkScrollableFrame(left, width=360, fg_color=CARD, corner_radius=12)
        self.listing.pack(fill="both", expand=True)
        self.fill_list()
        self.reader = card(body)
        self.reader.pack(side="left", fill="both", expand=True)
        self.read()

    def fill_list(self, search=None):
        """Draw the email list, applying the priority filter, clutter-free mode and the search text."""
        for widget in self.listing.winfo_children():
            widget.destroy()
        emails = db.get_emails(self.account, None if self.filter == "All" else self.filter)
        total = len(emails)
        if self.clutter_free:
            emails = [e for e in emails if e["category"] != "Promotions" and e["priority"] != "Low"]
        if search is not None:
            self.search = search
        words = self.search.lower().strip()
        if words:
            emails = [e for e in emails if words in f"{e['sender']} {e['subject']} {e['summary']}".lower()]
        self.count.configure(text=f"Showing {min(len(emails), 200)} of {total} email(s)")
        for email in emails[:200]:                      # drawing more rows than this gets slow
            self.email_row(self.listing, email)
        if not emails:
            text(self.listing, "No emails match.", 13, MUTED).pack(pady=30)

    def set_filter(self, value):
        self.filter = value
        self.show()

    def toggle_clutter(self):
        self.clutter_free = not self.clutter_free
        self.show()

    def read(self):
        """Show the selected email in the reading pane."""
        for widget in self.reader.winfo_children():
            widget.destroy()
        email = db.get_email(self.selected) if self.selected else None
        if not email:
            text(self.reader, "Select an email to read it.", 14, MUTED).pack(expand=True)
            return
        name, address = parseaddr(email["sender"] or "")
        text(self.reader, email["subject"], 19, bold=True, wraplength=480, justify="left").pack(
            anchor="w", padx=22, pady=(20, 2))
        text(self.reader, f"{name or address}  <{address}>", 12, MUTED).pack(anchor="w", padx=22)
        text(self.reader, when(email["received_at"], full=True), 12, MUTED).pack(anchor="w", padx=22)

        box = ctk.CTkFrame(self.reader, fg_color=CARD2, corner_radius=10)
        box.pack(fill="x", padx=22, pady=14)
        tags = ctk.CTkFrame(box, fg_color="transparent")
        tags.pack(anchor="w", padx=14, pady=(10, 0))
        text(tags, "●", 13, PRIORITY_COLOR[email["priority"]]).pack(side="left")
        text(tags, " AI summary", 12, MUTED, bold=True).pack(side="left", padx=(0, 10))
        # The two labels are menus, so a wrong AI answer can be corrected by hand.
        for field, choices in (("priority", ai.PRIORITIES), ("category", ai.CATEGORIES)):
            menu = ctk.CTkOptionMenu(tags, values=choices, width=120, height=26, font=(FONT, 12), fg_color=CARD,
                                     button_color=CARD, button_hover_color=GOLD_DARK,
                                     command=lambda value, field=field: self.correct(field, value))
            menu.set(email[field])
            menu.pack(side="left", padx=3)
        text(box, email["summary"], 13, wraplength=430, justify="left").pack(anchor="w", padx=14, pady=(2, 10))
        if email["action"]:
            due = f"   (due {email['deadline']})" if email["deadline"] else ""
            text(box, f"To do: {email['action']}{due}", 13, GOLD, bold=True, wraplength=430,
                 justify="left").pack(anchor="w", padx=14, pady=(0, 10))

        button(self.reader, "Draft a reply", lambda: self.draft_reply(email), "ghost", width=130,
               height=30).pack(anchor="w", padx=22)
        body = ctk.CTkTextbox(self.reader, fg_color=CARD, text_color=TEXT, wrap="word", font=(FONT, 13))
        body.insert("1.0", email["body"] or "This email has no readable text.")
        body.configure(state="disabled")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 14))

    def correct(self, field, value):
        db.correct_email(self.selected, field, value)
        self.fill_list()
        self.read()

    def draft_reply(self, email):
        """Open a window, ask the model for a reply in the background, and let the user copy it."""
        window = ctk.CTkToplevel(self, fg_color=CARD)
        window.title("Suggested reply")
        window.geometry("560x420")
        window.transient(self)
        box = ctk.CTkTextbox(window, fg_color=CARD2, text_color=TEXT, wrap="word", font=(FONT, 13))
        box.insert("1.0", "Writing a reply...")
        box.pack(fill="both", expand=True, padx=16, pady=(16, 8))

        def copy():
            self.clipboard_clear()
            self.clipboard_append(box.get("1.0", "end").strip())

        button(window, "Copy", copy, width=100).pack(pady=(0, 14))

        def work():
            try:
                reply = ai.draft_reply(email["sender"], email["subject"], email["body"])
            except Exception as error:
                reply = f"Could not write a reply: {error}"
            self.after(0, lambda: box.winfo_exists() and (box.delete("1.0", "end"), box.insert("1.0", reply)))

        threading.Thread(target=work, daemon=True).start()

    def clear_inbox(self):
        if messagebox.askyesno("Clear inbox", f"Delete all saved emails for {self.account} from MailMind?\n\n"
                               "Nothing is changed in Gmail.", parent=self):
            db.clear_inbox(self.account)
            self.selected = None
            self.show()

    # ---------------- Analyzer ----------------

    def page_analyzer(self):
        emails = db.get_emails(self.account)
        self.header("Analyzer", f"{len(emails)} email(s) analysed")
        if not emails:
            text(self.content, "Fetch some mail on the Dashboard to see charts here.", 14, MUTED).pack(pady=60)
            return
        counts = [sum(e["priority"] == p for e in emails) for p in ai.PRIORITIES]
        categories = Counter(e["category"] for e in emails).most_common()[::-1]   # largest drawn on top

        figure = Figure(facecolor=CARD, dpi=100 * ctk.ScalingTracker.get_window_scaling(self))
        donut, bars = figure.subplots(1, 2)

        wedges, _ = donut.pie(counts, colors=[PRIORITY_COLOR[p] for p in ai.PRIORITIES], startangle=90,
                              counterclock=False, wedgeprops={"width": 0.3, "edgecolor": CARD, "linewidth": 3})
        donut.text(0, 0.06, str(len(emails)), ha="center", va="center", color=TEXT, fontsize=30, fontweight="bold")
        donut.text(0, -0.22, "emails", ha="center", va="center", color=MUTED, fontsize=11)
        donut.legend(wedges, [f"{p}  {n}" for p, n in zip(ai.PRIORITIES, counts)], loc="upper center",
                     bbox_to_anchor=(0.5, 0.02), ncol=4, frameon=False, labelcolor=TEXT, fontsize=9,
                     handlelength=1, columnspacing=1.0)
        donut.set_title("Emails by priority", color=TEXT, fontsize=13, fontweight="bold", loc="left")

        drawn = bars.barh([name for name, _ in categories], [n for _, n in categories], color=TEAL, height=0.55)
        bars.bar_label(drawn, padding=5, color=TEXT, fontsize=10)
        bars.set_facecolor(CARD)
        bars.set_title("Emails by category", color=TEXT, fontsize=13, fontweight="bold", loc="left")
        bars.tick_params(colors=TEXT, length=0, labelsize=10)
        bars.xaxis.set_visible(False)
        bars.margins(x=0.12)
        for side in bars.spines.values():
            side.set_visible(False)
        figure.subplots_adjust(left=0.04, right=0.96, top=0.88, bottom=0.14, wspace=0.45)

        box = card(self.content)
        box.pack(fill="both", expand=True, padx=28, pady=(0, 20))
        canvas = FigureCanvasTkAgg(figure, master=box)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=12, pady=12)

    # ---------------- Action Centre ----------------

    def page_action_centre(self):
        tasks, today = db.get_tasks(self.account), date.today().isoformat()
        done = [t for t in tasks if t["done"]]
        overdue = [t for t in tasks if not t["done"] and t["deadline"] and t["deadline"] < today]
        pending = [t for t in tasks if not t["done"] and t not in overdue]
        head = self.header("Action Centre",
                           f"{len(overdue)} overdue  ·  {len(pending)} pending  ·  {len(done)} completed")
        button(head, "+ Add task", self.add_task, width=110).pack(side="right")

        area = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        area.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        for title, color, items in (("Overdue", RED, overdue), ("Pending", GOLD, pending), ("Completed", MUTED, done)):
            if items:
                text(area, f"{title} ({len(items)})", 15, color, bold=True).pack(anchor="w", padx=8, pady=(12, 4))
            for task in items:
                self.task_card(area, task)
        if not tasks:
            text(area, "No tasks yet. Emails that need an action appear here.", 14, MUTED).pack(pady=60)

    def task_card(self, parent, task):
        def change(action, *arguments):
            action(*arguments)
            self.show()

        box = card(parent)
        box.pack(fill="x", padx=6, pady=4)
        top = ctk.CTkFrame(box, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 0))
        check = ctk.CTkCheckBox(top, text="", width=28, fg_color=GOLD, hover_color=GOLD, checkmark_color=DARK,
                                command=lambda: change(db.set_task_done, task["task_id"], not task["done"]))
        if task["done"]:
            check.select()
        check.pack(side="left")
        text(top, task["description"], 14, MUTED if task["done"] else TEXT, bold=True, wraplength=640,
             justify="left").pack(side="left")
        button(top, "Delete", lambda: change(db.delete_task, task["task_id"]), "ghost", width=70,
               height=30).pack(side="right")
        if task["email_id"]:
            button(top, "View email", lambda: self.open_email(task["email_id"]), "ghost", width=96,
                   height=30).pack(side="right", padx=6)
        source = sender_name(task) if task["sender"] else "Personal task"
        text(box, f"{source}  ·  Due: {task['deadline'] or 'no deadline'}  ·  {task['priority']}", 12,
             MUTED).pack(anchor="w", padx=50, pady=(0, 12))

    def add_task(self):
        window = ctk.CTkToplevel(self, fg_color=CARD)
        window.title("Add task")
        window.geometry("400x210")
        window.transient(self)
        what = ctk.CTkEntry(window, width=350, placeholder_text="What do you need to do?")
        what.pack(pady=(24, 10))
        due = ctk.CTkEntry(window, width=350, placeholder_text="Deadline as YYYY-MM-DD (optional)")
        due.pack()

        def save():
            deadline = due.get().strip() or None
            try:
                if deadline:
                    date.fromisoformat(deadline)
            except ValueError:
                messagebox.showerror("Invalid date", "Use YYYY-MM-DD, for example 2026-11-30.", parent=window)
                return
            if what.get().strip():
                db.add_task(self.account, what.get().strip(), deadline)
                window.destroy()
                self.show()

        button(window, "Save task", save).pack(pady=20)

    # ---------------- Settings ----------------

    def page_settings(self):
        self.header("Settings", "AI model and Gmail accounts")
        area = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        area.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        settings = ai.load_settings()

        def save(**changes):
            settings.update(changes)
            ai.save_settings(settings)

        box = card(area)
        box.pack(fill="x", padx=8, pady=6)
        text(box, "AI model", 16, bold=True).pack(anchor="w", padx=18, pady=(14, 6))
        mode = ctk.CTkSegmentedButton(box, values=["Local", "Cloud"], font=(FONT, 13), width=220,
                                      selected_color=GOLD_DARK, selected_hover_color=GOLD_DARK,
                                      command=lambda value: save(mode=value.lower()))
        mode.set(settings["mode"].title())
        mode.pack(anchor="w", padx=18)
        order = " → ".join(provider["name"] for provider in ai.PROVIDERS)
        text(box, "Local runs on this computer through Ollama: private and unlimited, about 10 seconds per email.\n"
                  f"Cloud is faster and free but rate limited. Order tried: {order} → Local.",
             12, MUTED, justify="left").pack(anchor="w", padx=18, pady=(6, 10))

        text(box, "Local model", 13, bold=True).pack(anchor="w", padx=18)
        models = ai.list_local_models()
        if models:
            if settings["local_model"] not in models:
                save(local_model=models[0])
            menu = ctk.CTkOptionMenu(box, values=models, width=220, fg_color=CARD2, button_color=CARD2,
                                     button_hover_color=GOLD_DARK, command=lambda value: save(local_model=value))
            menu.set(settings["local_model"])
            menu.pack(anchor="w", padx=18, pady=(2, 12))
        else:
            text(box, f"Ollama is not running or has no model. Install one with:  ollama pull {ai.DEFAULT_LOCAL_MODEL}",
                 12, RED).pack(anchor="w", padx=18, pady=(2, 12))

        text(box, "Cloud API keys (free)", 13, bold=True).pack(anchor="w", padx=18)
        for provider in ai.PROVIDERS:
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=(6, 0))
            text(row, provider["name"], 13, width=70, anchor="w").pack(side="left")
            entry = ctk.CTkEntry(row, width=330, show="•", placeholder_text=f"Key from {provider['key_page']}")
            if settings["keys"].get(provider["name"]):
                entry.insert(0, settings["keys"][provider["name"]])
            entry.pack(side="left")
            result = text(row, "", 12, MUTED)
            button(row, "Save & test", lambda p=provider, e=entry, r=result: self.save_key(settings, p, e, r),
                   "ghost", width=100, height=30).pack(side="left", padx=8)
            result.pack(side="left")
            text(box, provider["limit"], 11, MUTED).pack(anchor="w", padx=90)
        text(box, "").pack(pady=2)

        box = card(area)
        box.pack(fill="x", padx=8, pady=6)
        text(box, "Gmail accounts", 16, bold=True).pack(anchor="w", padx=18, pady=(14, 6))
        for address, label in self.accounts.items():
            row = ctk.CTkFrame(box, fg_color=CARD2, corner_radius=8)
            row.pack(fill="x", padx=18, pady=3)
            text(row, address, 13).pack(side="left", padx=12, pady=8)
            text(row, label, 12, MUTED).pack(side="left")
            button(row, "Remove", lambda a=address: self.remove_account(a), "danger", width=80,
                   height=28).pack(side="right", padx=8)
        if not self.accounts:
            text(box, "No accounts connected.", 13, MUTED).pack(anchor="w", padx=18)
        button(box, "+ Add account", self.add_account, "ghost", width=140).pack(anchor="w", padx=18, pady=14)

    def save_key(self, settings, provider, entry, result):
        key = entry.get().strip()
        settings["keys"][provider["name"]] = key
        ai.save_settings(settings)
        ai.cooldown.pop(provider["name"], None)
        if not key:
            result.configure(text="Removed")
            return
        result.configure(text="Testing...")

        def work():
            outcome = ai.test_provider(provider, key)
            self.after(0, lambda: result.winfo_exists() and result.configure(text=outcome))

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
