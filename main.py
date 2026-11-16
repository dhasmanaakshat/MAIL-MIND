import tkinter as tk
import threading
import calendar as calendar_module

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from tkinter import ttk
from tkinter import simpledialog, messagebox

from backend.email_backend import (
    get_saved_accounts,
    get_gmail_service,
    validate_account_label,
    process_emails
)
from backend.database import (
    initialize_database,
    save_account,
    save_email,
    get_saved_emails,
    get_email_priority_counts,
    get_email_by_id,
    clear_inbox,
    get_tasks,
    sync_action_tasks,
    set_task_status,
    delete_task,
    add_manual_task
)

# MOUSE WHEEL ACTION LISTENER
def enable_mousewheel_scrolling(canvas):
    """Scroll a canvas when the pointer is over it or any of its children."""
    def on_mousewheel(event):
        widget = root.winfo_containing(event.x_root, event.y_root)
        current = widget
        while current is not None:
            if current == canvas:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
                return "break"
            parent_name = current.winfo_parent()
            if not parent_name:
                break
            try:
                current = current.nametowidget(parent_name)
            except KeyError:
                break

    root.bind_all("<MouseWheel>", on_mousewheel, add="+")


# ============================================================
# COLORS
# ============================================================


bgcolor = "#0B0D10"
sidebarcolor = "#15181E"
overlaycolor = "#050607"


buttoncolor = "#20242C"
sidebarbuttoncolor = "#15181E"


gold = "#D4AF37"
lightgold = "#FFD700"


white = "#FFFFFF"
dark = "#111111"


# ============================================================
# MAIN WINDOW
# ============================================================

root = tk.Tk()

root.title("MAILMIND - AI Email Assistant")
root.geometry("1200x750")
root.configure(bg=bgcolor)


# ============================================================
# ANIMATE BUTTON COLOURS
# ============================================================

def animate_color(
    button,
    start_color,
    end_color,
    steps=15,
    delay=15
):


    if hasattr(button, "color_job") and button.color_job is not None:

        root.after_cancel(button.color_job)


    start_rgb = root.winfo_rgb(start_color)
    end_rgb = root.winfo_rgb(end_color)

    # Define update_color
    def update_color(step):

        ratio = step / steps

        r = int(start_rgb[0] + (end_rgb[0] - start_rgb[0]) * ratio) // 256
        g = int(start_rgb[1] + (end_rgb[1] - start_rgb[1]) * ratio) // 256
        b = int(start_rgb[2] + (end_rgb[2] - start_rgb[2]) * ratio) // 256


        current_color = f"#{r:02x}{g:02x}{b:02x}"

        button.config(bg=current_color)


        if step < steps:

            button.color_job = root.after(
                delay,
                lambda: update_color(step + 1)
            )

        else:

            button.color_job = None

    update_color(0)


# ============================================================
# BUTTON HOVER FUNCTIONS
# ============================================================

def on_hover(event):

    button = event.widget

    button.config(fg=dark)

    animate_color(
        button,
        button.cget("bg"),
        lightgold
    )


# Handle button mouse leave
def on_leave(event):

    button = event.widget

    button.config(fg=button.default_text_color)

    animate_color(
        button,
        button.cget("bg"),
        button.default_color
    )


# ============================================================
# MAIN AREA
# ============================================================

main_area = tk.Frame(
    root,
    bg=bgcolor
)

main_area.pack(
    fill="both",
    expand=True
)


# Create the page container
page_container = tk.Frame(
    main_area,
    bg=bgcolor
)

page_container.pack(
    fill="both",
    expand=True
)


# Create individual pages
dashboard_frame = tk.Frame(
    page_container,
    bg=bgcolor
)

inbox_frame = tk.Frame(
    page_container,
    bg=bgcolor
)

analyzer_frame = tk.Frame(
    page_container,
    bg=bgcolor
)

todo_frame = tk.Frame(
    page_container,
    bg=bgcolor
)

# DISPLAY THE SELECTED PAGE

def show_page(page_name):

    dashboard_frame.pack_forget()
    inbox_frame.pack_forget()
    analyzer_frame.pack_forget()
    todo_frame.pack_forget()

    if page_name == "Dashboard":

        dashboard_frame.pack(
            fill="both",
            expand=True
        )

    elif page_name in ["Inbox", "Important", "Urgent"]:

        inbox_frame.pack(
            fill="both",
            expand=True
        )

        if page_name == "Important":
            # Important is the AI priority classification, independent of urgency.
            load_inbox(priority="Important")

        elif page_name == "Urgent":
            # Urgent contains every High-urgency email, regardless of priority.
            load_inbox(urgency="High")

        else:
            load_inbox()

    elif page_name == "Analyzer":

        analyzer_frame.pack(
            fill="both",
            expand=True
        )

        load_analyzer()

    elif page_name == "Action Centre":

        todo_frame.pack(
            fill="both",
            expand=True
        )

        load_todo()


# Fetch and analyze emails

def fetch_emails():
    selected_email = selected_account.get()
    if not selected_email:
        messagebox.showwarning("No Account Selected", "Please select a Gmail account first.", parent=root)
        return

    try:
        start_day = datetime.strptime(start_date_picker.get().strip(), "%d-%m-%Y").date()
        end_day = datetime.strptime(end_date_picker.get().strip(), "%d-%m-%Y").date()
        if end_day < start_day:
            raise ValueError("The end date cannot be earlier than the start date.")
    except ValueError as error:
        messagebox.showwarning(
            "Invalid Date Range",
            str(error) if "earlier" in str(error) else "Enter both dates in DD-MM-YYYY format.",
            parent=root
        )
        return

    fetch_button.config(state="disabled", text="Fetching...")
    today_button.config(state="disabled")
    account_status.config(text="Connecting and analyzing emails...", fg=gold)

    def worker():
        try:
            accounts = get_saved_accounts()
            account_label = next((a["label"] for a in accounts if a["email"] == selected_email), None)
            if account_label is None:
                raise ValueError("The selected Gmail account could not be found. Refresh connected accounts and try again.")
            service, actual_email = get_gmail_service(account_label)
            result = process_emails(service, start_day, end_day)
            if not isinstance(result, dict):
                raise TypeError("process_emails() did not return a results dictionary.")
            required_keys = ("total", "successful", "failed", "emails")
            missing_keys = [key for key in required_keys if key not in result]
            if missing_keys:
                raise KeyError("The backend result is missing: " + ", ".join(missing_keys))
            save_account(actual_email, account_label)
            for email_data in result["emails"]:
                save_email(actual_email, email_data)
            root.after(0, lambda: fetch_successfully(result, actual_email))
        except Exception as error:
            root.after(0, lambda message=str(error): fetch_failed(message))

    threading.Thread(target=worker, daemon=True).start()


# Display email processing results
def fetch_successfully(result, email):


    fetch_button.config(state="normal", text="Fetch Emails")
    today_button.config(state="normal")


    account_status.config(
        text=f"Last fetched: {email}",
        fg=white
    )

    load_inbox()

    messagebox.showinfo(
        "Email Fetch Complete",
        f"Email processing completed.\n\n"
        f"Account: {email}\n"
        f"Total Emails: {result['total']}\n"
        f"Successfully Analyzed: {result['successful']}\n"
        f"Failed: {result['failed']}",
        parent=root
    )


# Handle email fetching errors
def fetch_failed(error):


    fetch_button.config(state="normal", text="Fetch Emails")
    today_button.config(state="normal")


    account_status.config(
        text="Email fetching failed.",
        fg="red"
    )


    messagebox.showerror(
        "Fetch Error",
        f"An error occurred while fetching emails:\n\n{error}",
        parent=root
    )


# ============================================================
# TOP BAR
# ============================================================

top_bar = tk.Frame(
    dashboard_frame,
    bg=bgcolor
)

top_bar.pack(
    fill="x",
    padx=20,
    pady=15
)


# ============================================================
# MAIN SCREEN TITLE
# ============================================================

home_title = tk.Label(
    dashboard_frame,
    text="MAIL MIND",
    bg=bgcolor,
    fg=gold,
    font=("Arial", 42, "bold")
)

home_title.place(
    relx=0.5,
    y=100,
    anchor="n"
)


# ============================================================
# GMAIL ACCOUNT MANAGER
# ============================================================

account_frame = tk.Frame(
    dashboard_frame,
    bg=sidebarcolor,
    padx=25,
    pady=20
)

account_frame.place(
    relx=0.5,
    y=250,
    anchor="n",
    width=650
)


account_title = tk.Label(
    account_frame,
    text="GMAIL ACCOUNTS",
    bg=sidebarcolor,
    fg=gold,
    font=("Arial", 18, "bold")
)

account_title.pack(
    anchor="w",
    pady=(0, 15)
)


account_status = tk.Label(
    account_frame,
    text="Loading connected accounts...",
    bg=sidebarcolor,
    fg=white,
    font=("Arial", 11)
)

account_status.pack(
    anchor="w",
    pady=10
)


account_list = tk.Frame(
    account_frame,
    bg=sidebarcolor
)

account_list.pack(
    fill="x"
)


account_selection_label = tk.Label(
    account_frame,
    text="SELECT GMAIL ACCOUNT",
    bg=sidebarcolor,
    fg=gold,
    font=("Arial", 11, "bold")
)

account_selection_label.pack(
    anchor="w",
    pady=(20, 8)
)

selected_account = tk.StringVar()

style = ttk.Style()

style.theme_use("clam")

style.configure(
    "Custom.TCombobox",
    fieldbackground="#20242C",
    background="#20242C",
    foreground="#FFFFFF",
    arrowcolor="#D4AF37",
    bordercolor="#D4AF37",
    lightcolor="#D4AF37",
    darkcolor="#D4AF37"
)

style.map(
    "Custom.TCombobox",
    fieldbackground=[("readonly", "#20242C")],
    foreground=[("readonly", "#FFFFFF")],
    selectbackground=[("readonly", "#20242C")],
    selectforeground=[("readonly", "#FFFFFF")]
)

account_dropdown = ttk.Combobox(
    account_frame,
    textvariable=selected_account,
    state="readonly",
    font=("Arial", 11),
    width=45,
    style = "Custom.TCombobox"
)

account_dropdown.pack(
    fill="x",
    pady=(0, 15)
)


# DATE RANGE CONTROLS + REUSABLE THEMED CALENDAR

def open_calendar(entry, parent=root):
    """Open a reusable charcoal-and-gold calendar and write the chosen date."""
    current_text = entry.get().strip()
    try:
        selected = datetime.strptime(current_text, "%d-%m-%Y").date()
    except ValueError:
        selected = datetime.now().date()

    view_year, view_month = selected.year, selected.month
    popup = tk.Toplevel(parent)
    popup.title("Select Date")
    popup.configure(bg=sidebarcolor)
    popup.transient(parent)
    popup.resizable(False, False)
    popup.grab_set()

    header = tk.Frame(popup, bg=sidebarcolor)
    header.pack(fill="x", padx=12, pady=(12, 8))
    month_label = tk.Label(header, bg=sidebarcolor, fg=gold, font=("Arial", 12, "bold"), width=17)
    month_label.pack(side="left", expand=True)

    grid_frame = tk.Frame(popup, bg=sidebarcolor)
    grid_frame.pack(padx=12, pady=(0, 12))

    def change_month(delta):
        nonlocal view_year, view_month
        view_month += delta
        if view_month < 1:
            view_month, view_year = 12, view_year - 1
        elif view_month > 12:
            view_month, view_year = 1, view_year + 1
        draw_calendar()

    tk.Button(header, text="‹", bg=buttoncolor, fg=gold, relief="flat", width=3,
              activebackground=lightgold, command=lambda: change_month(-1)).pack(side="left")
    tk.Button(header, text="›", bg=buttoncolor, fg=gold, relief="flat", width=3,
              activebackground=lightgold, command=lambda: change_month(1)).pack(side="right")

    def choose_day(day):
        entry.delete(0, tk.END)
        entry.insert(0, day.strftime("%d-%m-%Y"))
        entry.config(fg=white)
        popup.destroy()

    def draw_calendar():
        for child in grid_frame.winfo_children():
            child.destroy()
        month_label.config(text=f"{calendar_module.month_name[view_month]} {view_year}")
        weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        for col, name in enumerate(weekdays):
            tk.Label(grid_frame, text=name, bg=sidebarcolor, fg="#AAAAAA",
                     font=("Arial", 9, "bold"), width=4).grid(row=0, column=col, padx=2, pady=4)
        today = datetime.now().date()
        for row, week in enumerate(calendar_module.monthcalendar(view_year, view_month), start=1):
            for col, day_number in enumerate(week):
                if not day_number:
                    tk.Label(grid_frame, text="", bg=sidebarcolor, width=4).grid(row=row, column=col, padx=2, pady=2)
                    continue
                day = datetime(view_year, view_month, day_number).date()
                is_selected = day == selected
                is_today = day == today
                base_bg = gold if is_selected else ("#34302A" if is_today else buttoncolor)
                base_fg = dark if is_selected else white
                cell = tk.Label(grid_frame, text=str(day_number), bg=base_bg, fg=base_fg,
                                font=("Arial", 9, "bold" if is_today or is_selected else "normal"),
                                width=4, pady=7, cursor="hand2")
                cell.grid(row=row, column=col, padx=2, pady=2)
                cell.bind("<Button-1>", lambda event, chosen=day: choose_day(chosen))
                cell.bind("<Enter>", lambda event, widget=cell: widget.config(bg=lightgold, fg=dark))
                cell.bind("<Leave>", lambda event, widget=cell, bg=base_bg, fg=base_fg: widget.config(bg=bg, fg=fg))
        footer = tk.Frame(grid_frame, bg=sidebarcolor)
        footer.grid(row=7, column=0, columnspan=7, sticky="ew", pady=(8, 0))
        tk.Button(footer, text="TODAY", bg=buttoncolor, fg=gold, relief="flat",
                  command=lambda: choose_day(today)).pack(side="left")
        tk.Button(footer, text="CLOSE", bg=buttoncolor, fg=white, relief="flat",
                  command=popup.destroy).pack(side="right")

    draw_calendar()
    popup.update_idletasks()
    popup.geometry(f"{popup.winfo_reqwidth()}x{popup.winfo_reqheight()}")


def set_today_and_fetch():
    today_text = datetime.now().strftime("%d-%m-%Y")
    for entry in (start_date_picker, end_date_picker):
        entry.delete(0, tk.END)
        entry.insert(0, today_text)
        entry.config(fg=white)
    fetch_emails()


date_label = tk.Label(account_frame, text="SELECT EMAIL DATE RANGE", bg=sidebarcolor, fg=gold,
                      font=("Arial", 11, "bold"))
date_label.pack(anchor="w", pady=(10, 8))

def make_date_entry(parent):
    entry = tk.Entry(parent, width=15, font=("Arial", 10), bg="#20242C", fg=white,
                     insertbackground=white, relief="flat", highlightthickness=1,
                     highlightbackground=gold, highlightcolor=lightgold)
    entry.insert(0, "DD-MM-YYYY")
    entry.config(fg="#888888")
    entry.bind("<FocusIn>", lambda event, field=entry: (
        field.delete(0, tk.END) if field.get() == "DD-MM-YYYY" else None,
        field.config(fg=white)
    ))
    entry.bind("<FocusOut>", lambda event, field=entry: (
        field.insert(0, "DD-MM-YYYY") if not field.get().strip() else None,
        field.config(fg="#888888") if field.get() == "DD-MM-YYYY" else None
    ))
    return entry

start_date_row = tk.Frame(account_frame, bg=sidebarcolor)
start_date_row.pack(fill="x", pady=(0, 6))
tk.Label(start_date_row, text="From", bg=sidebarcolor, fg=white, font=("Arial", 9)).pack(side="left", padx=(0, 8))
start_date_picker = make_date_entry(start_date_row)
start_date_picker.pack(side="left", ipady=5)
tk.Button(start_date_row, text="📅", bg=buttoncolor, fg=gold, relief="flat",
          activebackground=lightgold, command=lambda: open_calendar(start_date_picker)).pack(side="left", padx=(5, 12))

tk.Label(start_date_row, text="To", bg=sidebarcolor, fg=white, font=("Arial", 9)).pack(side="left", padx=(0, 8))
end_date_picker = make_date_entry(start_date_row)
end_date_picker.pack(side="left", ipady=5)
tk.Button(start_date_row, text="📅", bg=buttoncolor, fg=gold, relief="flat",
          activebackground=lightgold, command=lambda: open_calendar(end_date_picker)).pack(side="left", padx=(5, 0))

fetch_button = tk.Button(
    account_frame,
    text="Fetch Emails",
    bg=buttoncolor,
    fg=gold,
    activebackground=lightgold,
    activeforeground=dark,
    relief="flat",
    font=("Arial", 11, "bold"),
    command=fetch_emails
)

fetch_button.pack(
    anchor="w",
    pady=(5, 10)
)

today_button = tk.Button(
    account_frame, text="TODAY", bg=buttoncolor, fg=gold,
    activebackground=lightgold, activeforeground=dark, relief="flat",
    font=("Arial", 10, "bold"), command=set_today_and_fetch
)
today_button.pack(anchor="w", pady=(0, 5))


refresh_button = tk.Button(
    account_frame,
    text="Refresh Accounts",
    bg=buttoncolor,
    fg=gold,
    activebackground=lightgold,
    activeforeground=dark,
    relief="flat",
    font=("Arial", 10),
    command=lambda: load_accounts()
)

refresh_button.pack(
    anchor="e",
    pady=(15, 0)
)

#============================================================
# ADD GMAIL ACCOUNT BUTTON
#============================================================

add_account_button = tk.Button(
    account_frame,
    text = "+ Add Gmail Account",
    bg = buttoncolor,
    fg = gold,
    activebackground=lightgold,
    activeforeground=dark,
    relief = "flat",
    font = ("Arial", 10),
    command = lambda:add_gmail_account()
)

add_account_button.pack(
    anchor = "w",
    pady=(15,0)
)

# ============================================================
# LOAD GMAIL ACCOUNTS
# ============================================================

def load_accounts():


    account_status.config(
        text="Loading connected accounts...",
        fg=white
    )

    refresh_button.config(
        state="disabled"
    )


    for widget in account_list.winfo_children():

        widget.destroy()


    # Retrieve Gmail accounts in the background
    def fetch_accounts():

        try:

            accounts = get_saved_accounts()


            root.after(
                0,
                lambda: display_accounts(accounts)
            )

        except Exception as error:

            root.after(
                0,
                lambda error=error: account_loading_error(str(error))
            )

    threading.Thread(
        target=fetch_accounts,
        daemon=True
    ).start()


# ============================================================
# DISPLAY GMAIL ACCOUNTS
# ============================================================

def display_accounts(accounts):

    refresh_button.config(state="normal")

    if not accounts:

        account_status.config(
            text="No connected Gmail accounts found.",
            fg=white
        )

        account_dropdown["values"] = []
        selected_account.set("")

        return

    account_status.config(
        text=f"{len(accounts)} Gmail account(s) connected.",
        fg=white
    )


    for widget in account_list.winfo_children():
        widget.destroy()


    account_emails = []

    for account in accounts:

        account_email = account["email"]

        account_emails.append(account_email)

        account_label = tk.Label(
            account_list,
            text=f"●  {account_email}",
            bg=sidebarcolor,
            fg=white,
            font=("Arial", 11),
            anchor="w",
            padx=8,
            pady=8
        )

        account_label.pack(fill="x")


    account_dropdown["values"] = account_emails


    if account_emails:

        selected_account.set(account_emails[0])


# ============================================================
# ACCOUNT LOADING ERROR
# ============================================================

def account_loading_error(error):

    refresh_button.config(
        state="normal"
    )

    account_status.config(
        text=f"Error loading accounts: {error}",
        fg="red"
    )


# ============================================================
# ADD GMAIL ACCOUNT
# ============================================================

def add_gmail_account():


    account_name = simpledialog.askstring(
        "Add Gmail Account",
        "Enter an account label (e.g. personal2):",
        parent=root
    )


    if account_name is None:
        return

    account_name = account_name.strip()


    if not validate_account_label(account_name):

        messagebox.showerror(
            "Invalid Account Label",
            "Use only letters, numbers, underscores and hyphens.",
            parent=root
        )

        return


    add_account_button.config(
        state="disabled"
    )

    account_status.config(
        text="Connecting to Google...",
        fg=gold
    )


    # Authenticate the new Gmail account
    def authenticate_account():

        try:

            service, actual_email = get_gmail_service(
                account_name
            )


            root.after(
                0,
                lambda: account_added_successfully(actual_email)
            )

        except Exception as error:

            root.after(
                0,
                lambda error=error: account_added_error(str(error))
            )

    threading.Thread(
        target=authenticate_account,
        daemon=True
    ).start()


# ============================================================
# ACCOUNT ADDED SUCCESSFULLY
# ============================================================

def account_added_successfully(email):


    add_account_button.config(
        state="normal"
    )

    messagebox.showinfo(
        "Gmail Connected",
        f"Successfully connected:\n{email}",
        parent=root
    )


    load_accounts()


# ============================================================
# ACCOUNT AUTHENTICATION ERROR
# ============================================================

def account_added_error(error):

    add_account_button.config(
        state="normal"
    )

    account_status.config(
        text="Gmail authentication failed.",
        fg="red"
    )

    messagebox.showerror(
        "Authentication Error",
        error,
        parent=root
    ) 

# ============================================================
# INBOX PAGE
# ============================================================

def clear_current_inbox():

    account_email = selected_account.get()

    if not account_email:
        messagebox.showwarning(
            "No Account Selected",
            "Please select a Gmail account first.",
            parent=root
        )
        return

    confirm = messagebox.askyesno(
        "Clear Inbox",
        f"Are you sure you want to delete all saved emails "
        f"for {account_email}?\n\n"
        "This action cannot be undone.",
        parent=root
    )

    if not confirm:
        return

    deleted_count = clear_inbox(account_email)

    load_inbox()

    messagebox.showinfo(
        "Inbox Cleared",
        f"Successfully deleted {deleted_count} saved email(s).",
        parent=root
    )


inbox_header = tk.Frame(
    inbox_frame,
    bg=bgcolor
)

inbox_header.pack(
    fill="x",
    padx=30,
    pady=(25, 15)
)

inbox_header.grid_columnconfigure(0, weight=1)
inbox_header.grid_columnconfigure(1, weight=1)
inbox_header.grid_columnconfigure(2, weight=1)

inbox_title = tk.Label(
    inbox_header,
    text="INBOX",
    bg=bgcolor,
    fg=gold,
    font=("Arial", 24, "bold"),
    anchor="center",
    justify="center"
)

inbox_title.grid(
    row=0,
    column=1,
    sticky="ew"
)

clear_inbox_button = tk.Button(
    inbox_header,
    text="CLEAR INBOX",
    bg="#8B3030",
    fg="white",
    activebackground="#B84040",
    activeforeground="white",
    relief="flat",
    font=("Arial", 10, "bold"),
    padx=18,
    pady=9,
    command=lambda: clear_current_inbox()
)

clear_inbox_button.grid(
    row=0,
    column=2,
    sticky="e"
)

# Smooth hover feedback for the destructive action button.
clear_inbox_button.default_color = "#8B3030"
clear_inbox_button.default_text_color = "white"
clear_inbox_button.bind(
    "<Enter>",
    lambda event: (
        animate_color(clear_inbox_button, clear_inbox_button.cget("bg"), "#B84040"),
        clear_inbox_button.config(fg="white")
    )
)
clear_inbox_button.bind(
    "<Leave>",
    lambda event: (
        animate_color(clear_inbox_button, clear_inbox_button.cget("bg"), clear_inbox_button.default_color),
        clear_inbox_button.config(fg=clear_inbox_button.default_text_color)
    )
)

# ============================================================
# INBOX CONTENT AREA
# ============================================================

inbox_content = tk.Frame(
    inbox_frame,
    bg=bgcolor
)

inbox_content.pack(
    fill="both",
    expand=True,
    padx=25,
    pady=(0, 8)
)


# ============================================================
# EMAIL LIST PANEL
# ============================================================

email_list_frame = tk.Frame(
    inbox_content,
    bg=sidebarcolor,
    width=380
)

email_list_frame.pack(
    side="left",
    fill="both",
    padx=(0, 15)
)

email_list_frame.pack_propagate(False)


email_list_title = tk.Label(
    email_list_frame,
    text="SAVED EMAILS",
    bg=sidebarcolor,
    fg=gold,
    font=("Arial", 14, "bold")
)

email_list_title.pack(
    anchor="w",
    padx=15,
    pady=15
)


email_list_canvas = tk.Canvas(
    email_list_frame,
    bg=sidebarcolor,
    highlightthickness=0
)

email_list_scrollbar = ttk.Scrollbar(
    email_list_frame,
    orient="vertical",
    command=email_list_canvas.yview
)

email_list_inner = tk.Frame(
    email_list_canvas,
    bg=sidebarcolor
)

email_list_inner.bind(
    "<Configure>",
    lambda event: email_list_canvas.configure(
        scrollregion=email_list_canvas.bbox("all")
    )
)

email_list_canvas.create_window(
    (0, 0),
    window=email_list_inner,
    anchor="nw"
)

email_list_canvas.configure(
    yscrollcommand=email_list_scrollbar.set
)

email_list_canvas.pack(
    side="left",
    fill="both",
    expand=True
)

email_list_scrollbar.pack(
    side="right",
    fill="y"
)
enable_mousewheel_scrolling(email_list_canvas)


# ============================================================
# EMAIL DETAILS PANEL
# ============================================================

email_details_frame = tk.Frame(
    inbox_content,
    bg=sidebarcolor
)

email_details_frame.pack(
    side="right",
    fill="both",
    expand=True
)


# Scrollable reading pane

details_canvas = tk.Canvas(
    email_details_frame,
    bg=sidebarcolor,
    highlightthickness=0
)

details_scrollbar = ttk.Scrollbar(
    email_details_frame,
    orient="vertical",
    command=details_canvas.yview
)

details_inner = tk.Frame(
    details_canvas,
    bg=sidebarcolor
)

details_inner.bind(
    "<Configure>",
    lambda event: details_canvas.configure(
        scrollregion=details_canvas.bbox("all")
    )
)

details_window = details_canvas.create_window(
    (0, 0),
    window=details_inner,
    anchor="nw"
)

details_canvas.configure(
    yscrollcommand=details_scrollbar.set
)

details_canvas.pack(
    side="left",
    fill="both",
    expand=True
)

details_scrollbar.pack(
    side="right",
    fill="y"
)
enable_mousewheel_scrolling(details_canvas)


# Adjust inner frame width to canvas width

details_canvas.bind(
    "<Configure>",
    lambda event: details_canvas.itemconfig(
        details_window,
        width=event.width
    )
)


# Email subject

email_details_title = tk.Label(
    details_inner,
    text="SELECT AN EMAIL",
    bg=sidebarcolor,
    fg=gold,
    font=("Arial", 20, "bold"),
    wraplength=650,
    justify="left"
)

email_details_title.pack(
    anchor="w",
    padx=20,
    pady=(25, 15)
)


# Email information and content

email_details_text = tk.Text(
    details_inner,
    bg=sidebarcolor,
    fg=white,
    font=("Arial", 11),
    wrap="word",
    relief="flat",
    borderwidth=0,
    padx=20,
    pady=10,
    height=30,
    state="disabled"
)

email_details_text.pack(
    fill="both",
    expand=True
)

# ============================================================
# LOAD SAVED EMAILS
# ============================================================

# EMAIL CARD HOVER EFFECTS

def update_email_card_hover(card, background_widgets, text_widgets):

    pointer_x = root.winfo_pointerx()
    pointer_y = root.winfo_pointery()

    left = card.winfo_rootx()
    top = card.winfo_rooty()
    right = left + card.winfo_width()
    bottom = top + card.winfo_height()

    is_inside = (
        left <= pointer_x < right
        and top <= pointer_y < bottom
    )

    if is_inside == card.hovered:
        return

    card.hovered = is_inside

    for widget in background_widgets:

        target_color = (
            lightgold if is_inside
            else widget.default_color
        )

        animate_color(
            widget,
            widget.cget("bg"),
            target_color
        )

    for widget in text_widgets:

        target_color = (
            dark if is_inside
            else widget.default_text_color
        )

        widget.config(fg=target_color)

# LOAD MAILS IN INBOX

def email_sort_datetime(value):
    """Parse Gmail's Date header for reliable newest-first ordering."""
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            return datetime.min.replace(tzinfo=timezone.utc)


def format_email_date(value):
    parsed = email_sort_datetime(value)
    if parsed == datetime.min.replace(tzinfo=timezone.utc):
        return "Date unavailable"
    return parsed.astimezone().strftime("%d %b %Y • %I:%M %p")


def load_inbox(priority=None, urgency=None):

    account_email = selected_account.get()

    for widget in email_list_inner.winfo_children():
        widget.destroy()

    if not account_email:

        email_details_title.config(
            text="NO ACCOUNT SELECTED"
        )

        email_details_text.config(state="normal")
        email_details_text.delete("1.0", tk.END)

        email_details_text.insert(
            tk.END,
            "Select a Gmail account from the Dashboard first."
        )

        email_details_text.config(state="disabled")

        return

    emails = get_saved_emails(
        account_email,
        priority=priority,
        urgency=urgency
    )

    if not emails:

        email_details_title.config(
            text="INBOX EMPTY"
        )

        email_details_text.config(state="normal")
        email_details_text.delete("1.0", tk.END)

        if priority == "Important":
            counts = get_email_priority_counts(account_email)
            important_count = counts.get("Important", 0)
            action_count = counts.get("Action Needed", 0)
            normal_count = counts.get("Normal", 0)
            empty_message = (
                "No emails currently have the exact AI priority 'Important'.\n\n"
                f"Saved email classification totals:\n"
                f"• Important: {important_count}\n"
                f"• Action Needed: {action_count}\n"
                f"• Normal: {normal_count}\n\n"
                "'Action Needed' is a separate priority, so those emails are not "
                "placed in Important. They appear in Action Centre only when "
                "the AI also marks action_required as true."
            )
        else:
            empty_message = "No saved emails found for this Gmail account."

        email_details_text.insert(tk.END, empty_message)

        email_details_text.config(state="disabled")

        return

    # Sort all saved messages by the date they were actually received,
    # newest first (not by the date they happened to be fetched).
    emails.sort(key=lambda item: email_sort_datetime(item.get("timestamp")), reverse=True)

    for email in emails:

        email_button = tk.Button(
            email_list_inner,
            text=(
                f"{email['subject'] or 'No Subject'}\n"
                f"{email['sender'] or 'Unknown Sender'}\n"
                f"Date: {format_email_date(email.get('timestamp'))}\n"
                f"Priority: {email['priority']} | "
                f"{email['category']}"
            ),
            bg=buttoncolor,
            fg=white,
            activebackground=lightgold,
            activeforeground=dark,
            relief="flat",
            font=("Arial", 10),
            anchor="w",
            justify="left",
            wraplength=330,
            padx=12,
            pady=12,
            command=lambda email_id=email["email_id"]: show_email_details(email_id)
        )

        email_button.default_color = buttoncolor
        email_button.default_text_color = white

        email_button.bind(
            "<Enter>",
            lambda event, button=email_button: (
                animate_color(
                    button,
                    button.cget("bg"),
                    lightgold
                ),
                button.config(fg=dark)
            )
        )

        email_button.bind(
            "<Leave>",
            lambda event, button=email_button: (
                animate_color(
                    button,
                    button.cget("bg"),
                    button.default_color
                ),
                button.config(fg=button.default_text_color)
            )
        )

        email_button.pack(
            fill="x",
            padx=8,
            pady=5
        )

    email_details_title.config(
        text="SELECT AN EMAIL"
    )

    email_details_text.config(state="normal")
    email_details_text.delete("1.0", tk.END)

    email_details_text.insert(
        tk.END,
        f"{len(emails)} saved email(s) loaded.\n\n"
        "Select an email from the left panel to read it."
    )

    email_details_text.config(state="disabled")


# ============================================================
# EMAIL ANALYZER
# ============================================================

def load_analyzer():

    # Rebuild Analyzer inside a vertically scrollable canvas.
    for widget in analyzer_frame.winfo_children():
        widget.destroy()

    analyzer_canvas = tk.Canvas(
        analyzer_frame,
        bg=bgcolor,
        highlightthickness=0
    )
    analyzer_scrollbar = ttk.Scrollbar(
        analyzer_frame,
        orient="vertical",
        command=analyzer_canvas.yview
    )
    analyzer_content = tk.Frame(analyzer_canvas, bg=bgcolor)
    analyzer_window = analyzer_canvas.create_window(
        (0, 0), window=analyzer_content, anchor="nw"
    )
    analyzer_content.bind(
        "<Configure>",
        lambda event: analyzer_canvas.configure(
            scrollregion=analyzer_canvas.bbox("all")
        )
    )
    analyzer_canvas.bind(
        "<Configure>",
        lambda event: analyzer_canvas.itemconfigure(
            analyzer_window, width=event.width
        )
    )
    analyzer_canvas.configure(yscrollcommand=analyzer_scrollbar.set)
    analyzer_canvas.pack(side="left", fill="both", expand=True)
    analyzer_scrollbar.pack(side="right", fill="y")
    enable_mousewheel_scrolling(analyzer_canvas)

    account_email = selected_account.get()

    # Page heading
    heading = tk.Label(
        analyzer_content,
        text="EMAIL ANALYZER",
        bg=bgcolor,
        fg=gold,
        font=("Arial", 24, "bold")
    )

    heading.pack(
        fill="x",
        pady=(30, 5)
    )

    subtitle = tk.Label(
        analyzer_content,
        text="Your email intelligence overview",
        bg=bgcolor,
        fg=white,
        font=("Arial", 11)
    )

    subtitle.pack(
        fill="x",
        pady=(0, 25)
    )



    # Check account selection
    if not account_email:

        tk.Label(
            analyzer_content,
            text="Please select a Gmail account first.",
            bg=bgcolor,
            fg=white,
            font=("Arial", 14)
        ).pack(pady=50)

        return

    # Retrieve saved emails
    emails = get_saved_emails(account_email)

    # Calculate statistics
    total_emails = len(emails)

    important_count = sum(
        1 for email in emails
        if email["priority"] == "Important"
    )

    urgent_count = sum(
        1 for email in emails
        if email["urgency"] == "High"
    )

    action_count = sum(
        1 for email in emails
        if email["action_required"]
    )

    both_count = sum(
        1 for email in emails
        if email["priority"] == "Important"
        and email["urgency"] == "High"
    )

    # Statistics cards
    stats_frame = tk.Frame(
        analyzer_content,
        bg=bgcolor
    )

    stats_frame.pack(
        fill="x",
        padx=25,
        pady=10
    )

    statistics = [
        ("TOTAL EMAILS", total_emails),
        ("IMPORTANT", important_count),
        ("URGENT", urgent_count),
        ("ACTION REQUIRED", action_count)
    ]

    for index, (title, value) in enumerate(statistics):

        card = tk.Frame(
            stats_frame,
            bg=sidebarcolor,
            padx=20,
            pady=20
        )

        card.grid(
            row=0,
            column=index,
            padx=8,
            sticky="nsew"
        )

        stats_frame.grid_columnconfigure(
            index,
            weight=1
        )

        tk.Label(
            card,
            text=title,
            bg=sidebarcolor,
            fg=gold,
            font=("Arial", 10, "bold")
        ).pack(anchor="w")

        tk.Label(
            card,
            text=str(value),
            bg=sidebarcolor,
            fg=white,
            font=("Arial", 25, "bold")
        ).pack(anchor="w", pady=(10, 0))

    # TWO ANALYZING CHART SIDE BY SIDE

    charts_row = tk.Frame(
        analyzer_content,
        bg=bgcolor
    )

    charts_row.pack(
        fill="x",
        padx=20,
        pady=(18, 22)
    )

    # Priority chart
    priority_values = [
        sum(1 for email in emails if email["priority"] == p)
        for p in ["Action Needed", "Important", "Normal"]
    ]

    create_donut_chart(
        charts_row,
        "PRIORITY DISTRIBUTION",
        ["Action Needed", "Important", "Normal"],
        priority_values
    )

    # Urgency chart
    urgency_values = [
        sum(1 for email in emails if email["urgency"] == u)
        for u in ["High", "Medium", "Low"]
    ]

    create_donut_chart(
        charts_row,
        "URGENCY DISTRIBUTION",
        ["High", "Medium", "Low"],
        urgency_values
    )

    # Build category counts before drawing the category chart.
    categories = {}
    for email in emails:
        category = email["category"] or "Unclassified"
        categories[category] = categories.get(category, 0) + 1

    # Category chart
    create_category_chart(
        analyzer_content,
        categories
    )

    # Classification section
    classification_frame = tk.Frame(
        analyzer_content,
        bg=sidebarcolor,
        padx=25,
        pady=20
    )

    classification_frame.pack(
        fill="x",
        padx=33,
        pady=25
    )

    tk.Label(
        classification_frame,
        text="EMAIL CLASSIFICATION",
        bg=sidebarcolor,
        fg=gold,
        font=("Arial", 15, "bold")
    ).pack(anchor="w", pady=(0, 15))

    # Priority classification
    priorities = ["Action Needed", "Important", "Normal"]

    tk.Label(
        classification_frame,
        text="PRIORITY",
        bg=sidebarcolor,
        fg=white,
        font=("Arial", 11, "bold")
    ).pack(anchor="w")

    for priority in priorities:

        count = sum(
            1 for email in emails
            if email["priority"] == priority
        )

        tk.Label(
            classification_frame,
            text=f"{priority}: {count}",
            bg=sidebarcolor,
            fg=white,
            font=("Arial", 11)
        ).pack(anchor="w", pady=3)

    # Urgency classification
    tk.Label(
        classification_frame,
        text="URGENCY",
        bg=sidebarcolor,
        fg=white,
        font=("Arial", 11, "bold")
    ).pack(anchor="w", pady=(15, 5))

    for urgency in ["High", "Medium", "Low"]:

        count = sum(
            1 for email in emails
            if email["urgency"] == urgency
        )

        tk.Label(
            classification_frame,
            text=f"{urgency}: {count}",
            bg=sidebarcolor,
            fg=white,
            font=("Arial", 11)
        ).pack(anchor="w", pady=3)

    # Category classification
    tk.Label(
        classification_frame,
        text="CATEGORIES",
        bg=sidebarcolor,
        fg=white,
        font=("Arial", 11, "bold")
    ).pack(anchor="w", pady=(15, 5))

    if categories:

        for category, count in sorted(
            categories.items(),
            key=lambda item: item[1],
            reverse=True
        ):

            tk.Label(
                classification_frame,
                text=f"{category}: {count}",
                bg=sidebarcolor,
                fg=white,
                font=("Arial", 11)
            ).pack(anchor="w", pady=3)

    else:

        tk.Label(
            classification_frame,
            text="No categories available.",
            bg=sidebarcolor,
            fg=white
        ).pack(anchor="w")


    # Important + Urgent overlap
    tk.Label(
        analyzer_content,
        text=f"IMPORTANT AND URGENT: {both_count}",
        bg=bgcolor,
        fg=gold,
        font=("Arial", 13, "bold")
    ).pack(anchor="w", padx=35, pady=5)

# DONUT CHART

def create_donut_chart(parent, title, labels, values):

    chart_frame = tk.Frame(
        parent,
        bg=sidebarcolor,
        padx=10,
        pady=10
    )

    chart_frame.pack(
    side="left",
    fill="both",
    expand=True,
    padx=10,
    pady=10
    )

    fig = Figure(
        figsize=(4, 3),
        dpi=100,
        facecolor=sidebarcolor
    )

    ax = fig.add_subplot(111)
    ax.set_facecolor(sidebarcolor)

    # Remove categories with zero emails
    filtered = [
        (label, value)
        for label, value in zip(labels, values)
        if value > 0
    ]

    if filtered:

        filtered_labels, filtered_values = zip(*filtered)

        chart_colors = [
            "#D4AF37",
            "#4A90E2",
            "#50C878",
            "#E57373",
            "#9C7BD1"
        ]

        ax.pie(
            filtered_values,
            labels=filtered_labels,
            autopct="%1.1f%%",
            startangle=90,
            colors=chart_colors[:len(filtered_values)],
            wedgeprops={
                "width": 0.4,
                "edgecolor": sidebarcolor
            },
            textprops={
                "color": "white",
                "fontsize": 9
            }
        )

    else:

        ax.text(
            0,
            0,
            "No data available",
            ha="center",
            va="center",
            color="white"
        )

    ax.set_title(
        title,
        color="white",
        fontsize=12,
        fontweight="bold",
        pad=15
    )

    canvas = FigureCanvasTkAgg(
        fig,
        master=chart_frame
    )

    canvas.draw()

    canvas.get_tk_widget().pack(
        fill="both",
        expand=True
    )

    return canvas

# CATEGORY BAR CHART    

def create_category_chart(parent, categories):

    chart_frame = tk.Frame(
        parent,
        bg=sidebarcolor,
        padx=15,
        pady=15
    )

    chart_frame.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=10
    )

    fig = Figure(
        figsize=(8, 4),
        dpi=100,
        facecolor=sidebarcolor
    )

    ax = fig.add_subplot(111)
    ax.set_facecolor(sidebarcolor)

    if categories:

        names = list(categories.keys())
        counts = list(categories.values())

        ax.barh(
            names,
            counts,
            color="#D4AF37",
            height=0.55
        )

        ax.invert_yaxis()

        ax.set_xlabel(
            "Number of Emails",
            color="white"
        )

        ax.tick_params(
            colors="white",
            labelsize=9
        )

        ax.set_title(
            "EMAIL CATEGORY DISTRIBUTION",
            color="white",
            fontsize=13,
            fontweight="bold",
            pad=15
        )

        ax.spines["bottom"].set_color("white")
        ax.spines["left"].set_color("white")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    else:

        ax.text(
            0.5,
            0.5,
            "No category data available",
            ha="center",
            va="center",
            color="white",
            transform=ax.transAxes
        )

    fig.tight_layout()

    canvas = FigureCanvasTkAgg(
        fig,
        master=chart_frame
    )

    canvas.draw()

    canvas.get_tk_widget().pack(
        fill="both",
        expand=True
    )

    return canvas

# ============================================================
# DISPLAY EMAIL DETAILS
# ============================================================

def show_email_details(email_id):

    email = get_email_by_id(email_id)

    if email is None:

        messagebox.showerror(
            "Email Not Found",
            "This email could not be retrieved from the database.",
            parent=root
        )

        return

    email_details_title.config(
        text=email["subject"] or "No Subject"
    )

    email_details_text.config(state="normal")

    email_details_text.delete("1.0", tk.END)

    # Email information

    email_details_text.insert(
        tk.END,
        f"FROM: {email['sender']}\n"
    )

    email_details_text.insert(
        tk.END,
        f"DATE: {email['timestamp']}\n\n"
    )

    # AI analysis

    email_details_text.insert(
        tk.END,
        "AI ANALYSIS\n",
        "heading"
    )

    email_details_text.insert(
        tk.END,
        f"Summary:\n{email['summary']}\n\n"
    )

    email_details_text.insert(
        tk.END,
        f"Priority: {email['priority']}\n"
        f"Urgency: {email['urgency']}\n"
        f"Category: {email['category']}\n\n"
    )

    # Action information

    email_details_text.insert(
        tk.END,
        "ACTION INFORMATION\n",
        "heading"
    )

    email_details_text.insert(
        tk.END,
        f"Action Required: "
        f"{'Yes' if email['action_required'] else 'No'}\n"
    )

    email_details_text.insert(
        tk.END,
        f"Description: {email['action_description']}\n"
    )

    email_details_text.insert(
        tk.END,
        f"Deadline: {email['deadline'] or 'None'}\n"
    )

    email_details_text.insert(
        tk.END,
        f"Reason: {email['reason']}\n\n"
    )

    # Original email

    email_details_text.insert(
        tk.END,
        "ORIGINAL EMAIL\n",
        "heading"
    )

    email_details_text.insert(
        tk.END,
        email["body"] or "No email body available."
    )

    email_details_text.tag_configure(
        "heading",
        foreground=gold,
        font=("Arial", 13, "bold")
    )

    email_details_text.config(state="disabled")

    details_canvas.yview_moveto(0)


# ============================================================
# ACTION CENTRE / TO-DO
# ============================================================

def load_todo():
    for widget in todo_frame.winfo_children():
        widget.destroy()

    account_email = selected_account.get()

    heading = tk.Label(
        todo_frame,
        text="ACTION CENTRE",
        bg=bgcolor,
        fg=gold,
        font=("Arial", 24, "bold")
    )
    heading.pack(fill="x", pady=(25, 5))

    subtitle = tk.Label(
        todo_frame,
        text="Your email actions, deadlines and personal tasks",
        bg=bgcolor,
        fg=white,
        font=("Arial", 11)
    )
    subtitle.pack(fill="x", pady=(0, 15))

    if not account_email:
        tk.Label(
            todo_frame,
            text="Select a Gmail account from the Dashboard first.",
            bg=bgcolor,
            fg=white,
            font=("Arial", 13)
        ).pack(pady=40)
        return

    # Backfill tasks for previously saved action-required emails and keep
    # pending tasks aligned with the latest email analysis.
    sync_action_tasks(account_email)
    tasks = get_tasks(account_email)
    today = datetime.now().date()

    pending = []
    completed = []
    overdue = []

    for task in tasks:
        if task["status"] == "Completed":
            completed.append(task)
        elif task["deadline"]:
            try:
                if datetime.strptime(task["deadline"], "%Y-%m-%d").date() < today:
                    overdue.append(task)
                else:
                    pending.append(task)
            except ValueError:
                pending.append(task)
        else:
            pending.append(task)

    summary = tk.Frame(todo_frame, bg=bgcolor)
    summary.pack(fill="x", padx=25, pady=(0, 12))

    for label, count in (
        ("PENDING", len(pending)),
        ("OVERDUE", len(overdue)),
        ("COMPLETED", len(completed))
    ):
        card = tk.Frame(summary, bg=sidebarcolor, padx=18, pady=10)
        card.pack(side="left", expand=True, fill="x", padx=6)
        tk.Label(
            card, text=str(count), bg=sidebarcolor,
            fg=gold, font=("Arial", 20, "bold")
        ).pack()
        tk.Label(
            card, text=label, bg=sidebarcolor,
            fg=white, font=("Arial", 9, "bold")
        ).pack()

    toolbar = tk.Frame(todo_frame, bg=bgcolor)
    toolbar.pack(fill="x", padx=32, pady=(0, 10))

    tk.Button(
        toolbar,
        text="+ ADD TASK",
        bg=buttoncolor,
        fg=gold,
        activebackground=lightgold,
        activeforeground=dark,
        relief="flat",
        font=("Arial", 10, "bold"),
        padx=14,
        pady=8,
        command=lambda: create_manual_task(account_email)
    ).pack(side="right")

    body = tk.Frame(todo_frame, bg=bgcolor)
    body.pack(fill="both", expand=True, padx=25, pady=(0, 15))

    task_canvas = tk.Canvas(
        body, bg=bgcolor, highlightthickness=0
    )
    task_scrollbar = ttk.Scrollbar(
        body, orient="vertical", command=task_canvas.yview
    )
    task_inner = tk.Frame(task_canvas, bg=bgcolor)
    task_window = task_canvas.create_window(
        (0, 0), window=task_inner, anchor="nw"
    )

    task_inner.bind(
        "<Configure>",
        lambda event: task_canvas.configure(
            scrollregion=task_canvas.bbox("all")
        )
    )
    task_canvas.bind(
        "<Configure>",
        lambda event: task_canvas.itemconfigure(
            task_window, width=event.width
        )
    )
    task_canvas.configure(yscrollcommand=task_scrollbar.set)
    task_canvas.pack(side="left", fill="both", expand=True)
    task_scrollbar.pack(side="right", fill="y")
    enable_mousewheel_scrolling(task_canvas)

    def add_section(title, items, section_color=None):
        tk.Label(
            task_inner,
            text=title,
            bg=bgcolor,
            fg=section_color or gold,
            font=("Arial", 14, "bold")
        ).pack(anchor="w", padx=8, pady=(12, 7))

        if not items:
            tk.Label(
                task_inner,
                text="Nothing here.",
                bg=bgcolor,
                fg="#999999",
                font=("Arial", 10)
            ).pack(anchor="w", padx=12, pady=(0, 8))
            return

        for task in items:
            card = tk.Frame(
                task_inner, bg=sidebarcolor, padx=14, pady=12
            )
            card.pack(fill="x", padx=5, pady=5)

            top = tk.Frame(card, bg=sidebarcolor)
            top.pack(fill="x")

            checked = tk.BooleanVar(
                value=(task["status"] == "Completed")
            )
            check = tk.Checkbutton(
                top,
                text=task["task_description"],
                variable=checked,
                onvalue=True,
                offvalue=False,
                bg=sidebarcolor,
                fg=white,
                selectcolor=buttoncolor,
                activebackground=sidebarcolor,
                activeforeground=gold,
                font=("Arial", 11, "bold"),
                wraplength=650,
                justify="left",
                command=lambda task_id=task["task_id"], var=checked:
                    update_task_status(
                        account_email,
                        task_id,
                        "Completed" if var.get() else "Pending"
                    )
            )
            check.pack(side="left", fill="x", expand=True)

            details = (
                f"From: {task['source_sender'] or 'Personal task'}    "
                f"Deadline: {task['deadline'] or 'Not specified'}    "
                f"Priority: {task['priority']}"
            )
            priority_color = {
                "Critical": "#FF7777",
                "Important": gold,
                "Normal": "#8BCB9B"
            }.get(task["priority"], "#BBBBBB")
            tk.Label(
                card,
                text=details,
                bg=sidebarcolor,
                fg=priority_color,
                font=("Arial", 9, "bold"),
                anchor="w"
            ).pack(fill="x", padx=(28, 0), pady=(4, 7))

            if task["source_subject"]:
                tk.Label(
                    card,
                    text=f"Email: {task['source_subject']}",
                    bg=sidebarcolor,
                    fg="#999999",
                    font=("Arial", 9),
                    anchor="w",
                    wraplength=750,
                    justify="left"
                ).pack(fill="x", padx=(28, 0), pady=(0, 6))

            actions = tk.Frame(card, bg=sidebarcolor)
            actions.pack(fill="x", padx=(28, 0))

            if task["email_id"]:
                tk.Button(
                    actions,
                    text="VIEW EMAIL",
                    bg=buttoncolor,
                    fg=gold,
                    relief="flat",
                    command=lambda email_id=task["email_id"]:
                        (show_page("Inbox"), show_email_details(email_id))
                ).pack(side="left")

            tk.Button(
                actions,
                text="DELETE TASK",
                bg="#713333",
                fg=white,
                relief="flat",
                command=lambda task_id=task["task_id"]:
                    confirm_delete_task(account_email, task_id)
            ).pack(side="right")

    add_section("OVERDUE", overdue, "#FF7777")
    add_section("PENDING", pending)
    add_section("COMPLETED", completed, "#8BCB9B")


def update_task_status(account_email, task_id, status):
    set_task_status(task_id, account_email, status)
    load_todo()


def confirm_delete_task(account_email, task_id):
    if messagebox.askyesno(
        "Delete Task",
        "Delete this task? The original email will not be deleted.",
        parent=root
    ):
        delete_task(task_id, account_email)
        load_todo()


def create_manual_task(account_email):
    description = simpledialog.askstring(
        "Add Personal Task", "What do you need to do?", parent=root
    )
    if description is None:
        return
    description = description.strip()
    if not description:
        messagebox.showwarning("Missing Task", "Enter a task description.", parent=root)
        return

    date_window = tk.Toplevel(root)
    date_window.title("Task Deadline")
    date_window.configure(bg=sidebarcolor)
    date_window.transient(root)
    date_window.grab_set()
    date_window.resizable(False, False)

    tk.Label(
        date_window, text="DEADLINE (DD-MM-YYYY)",
        bg=sidebarcolor, fg=gold, font=("Arial", 10, "bold")
    ).pack(anchor="w", padx=18, pady=(18, 7))

    date_row = tk.Frame(date_window, bg=sidebarcolor)
    date_row.pack(fill="x", padx=18)

    deadline_entry = tk.Entry(
        date_row, width=20, font=("Arial", 11),
        bg="#20242C", fg=white, insertbackground=white, relief="flat"
    )
    deadline_entry.pack(side="left", ipady=7)
    deadline_entry.insert(0, "DD-MM-YYYY")

    tk.Button(
        date_row, text="📅", bg=buttoncolor, fg=gold, relief="flat",
        activebackground=lightgold,
        command=lambda: open_calendar(deadline_entry, date_window)
    ).pack(side="left", padx=(8, 0))

    tk.Label(
        date_window, text="Leave blank if there is no deadline.",
        bg=sidebarcolor, fg="#AAAAAA", font=("Arial", 9)
    ).pack(anchor="w", padx=18, pady=(7, 14))

    def save_task():
        entered_date = deadline_entry.get().strip()
        deadline_iso = None
        if entered_date and entered_date != "DD-MM-YYYY":
            try:
                deadline_iso = datetime.strptime(
                    entered_date, "%d-%m-%Y"
                ).strftime("%Y-%m-%d")
            except ValueError:
                messagebox.showerror(
                    "Invalid Date", "Use DD-MM-YYYY.", parent=date_window
                )
                return
        try:
            add_manual_task(account_email, description, deadline_iso)
        except ValueError as error:
            messagebox.showerror(
                "Could Not Add Task", str(error), parent=date_window
            )
            return
        date_window.destroy()
        load_todo()

    buttons = tk.Frame(date_window, bg=sidebarcolor)
    buttons.pack(fill="x", padx=18, pady=(0, 18))
    tk.Button(
        buttons, text="CANCEL", bg=buttoncolor, fg=white,
        relief="flat", command=date_window.destroy
    ).pack(side="right", padx=(8, 0))
    tk.Button(
        buttons, text="SAVE TASK", bg=gold, fg=dark,
        relief="flat", command=save_task
    ).pack(side="right")
    deadline_entry.focus_set()


# SIDEBAR
# ============================================================

sidebar = tk.Frame(
    root,
    bg=sidebarcolor,
    width=200
)

sidebar.place(
    x=0,
    y=0,
    width=200,
    relheight=1
)

# SIDEBAR TITLE

sidebar_title = tk.Label(
    sidebar,
    text="MAIL MIND",
    bg=sidebarcolor,
    fg=gold,
    font=("Arial", 20, "bold")
)

sidebar_title.pack(
    pady=(65, 30)
)

# SIDEBAR NAVIGATION BUTTONS

navigation_buttons = [
    "Dashboard",
    "Inbox",
    "Important",
    "Urgent",
    "Analyzer",
    "Action Centre"
]

for names in navigation_buttons:

    button = tk.Button(
        sidebar,
        text=names,
        bg=sidebarcolor,
        fg=white,
        activebackground=lightgold,
        activeforeground=dark,
        relief="flat",
        font=("Arial", 11),
        anchor="w",
        padx=20,
        pady=12,
        command=lambda page=names: show_page(page)
    )


    button.default_color = sidebarbuttoncolor
    button.default_text_color = white

    button.pack(
        fill="x",
        padx=10,
        pady=5
    )


    button.bind("<Enter>", on_hover)
    button.bind("<Leave>", on_leave)

# DIM OVERLAY

overlay = tk.Toplevel(root)

overlay.overrideredirect(True)
overlay.configure(bg=overlaycolor)

overlay.attributes("-alpha", 0.55)
overlay.attributes("-topmost", True)

overlay.withdraw()


def position_overlay(event=None):

    x = main_area.winfo_rootx() + 200
    y = main_area.winfo_rooty()

    width = main_area.winfo_width() - 200
    height = main_area.winfo_height()

    if width > 0 and height > 0:

        overlay.geometry(
            f"{width}x{height}+{x}+{y}"
        )

main_area.bind(
    "<Configure>",
    position_overlay
)

# SIDEBAR ANIMATION VARIABLES

sidebar_x = 0
sidebar_target_x = 0
animation_job = None

def animate_sidebar():

    global sidebar_x, animation_job


    if sidebar_x == sidebar_target_x:

        animation_job = None
        return


    if sidebar_x < sidebar_target_x:

        sidebar_x = min(
            sidebar_x + 20,
            sidebar_target_x
        )

    else:

        sidebar_x = max(
            sidebar_x - 20,
            sidebar_target_x
        )


    sidebar.place_configure(
        x=sidebar_x
    )

    animation_job = root.after(
        10,
        animate_sidebar
    )


# SIDEBAR TOGGLE

def toggle_sidebar():

    global sidebar_target_x, animation_job

    if animation_job is not None:

        root.after_cancel(animation_job)
        animation_job = None    

    # CLOSE SIDEBAR
    if sidebar_target_x == 0:

        sidebar_target_x = -200

        overlay.withdraw()
        overlay.attributes("-topmost",True)

        menu_button.config(
            text="☰"
        )

    # OPEN SIDEBAR
    else:

        sidebar_target_x = 0

        menu_button.config(
            text="←"
        )

        position_overlay()

        overlay.attributes("-topmost", True)
        overlay.deiconify()
        overlay.lift()

    animate_sidebar()

# CLICK OUTSIDE TO CLOSE SIDEBAR


def close_sidebar(event):

    if sidebar_target_x == 0:

        toggle_sidebar()


overlay.bind(
    "<Button-1>",
    close_sidebar
)


# ============================================================
# MENU BUTTON
# ============================================================

menu_button = tk.Button(
    root,
    text="←",

    bg=buttoncolor,
    fg=gold,

    activebackground=lightgold,
    activeforeground=dark,

    relief="flat",

    font=("Arial", 18, "bold"),

    command=toggle_sidebar
)

menu_button.default_color = buttoncolor
menu_button.default_text_color = gold

menu_button.bind("<Enter>", on_hover)
menu_button.bind("<Leave>", on_leave)

menu_button.place(
    x=15,
    y=15,
    width=40,
    height=40
)


# ============================================================
# INITIAL APPLICATION STATE
# ============================================================

# SIDEBAR OPEN AS DEFAULT
sidebar_x = 0
sidebar_target_x = 0

#POSITION AND DISPLAY OVERLAY
root.update_idletasks()

position_overlay()

overlay.deiconify()
overlay.lift()

#INITIAL BUTTON SYMBOL SS
menu_button.config(
    text="←"
)

#ESTABLISHING TEH STACKING ORDER
sidebar.lift()
menu_button.lift()


# ============================================================
# APPLICATION START
# ============================================================


initialize_database()
show_page("Dashboard")
load_accounts()
root.mainloop()

