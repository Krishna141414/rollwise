from django.urls import NoReverseMatch, reverse

from accounts.models import User

# Label, URL name, Bootstrap icon. Order is the order in the sidebar.
ADMIN_PAGES = [
    ("Dashboard", "admin_dashboard", "grid-1x2"),
    ("Students", "student_list", "people"),
    ("Academics", "academics", "mortarboard"),
    ("Attendance", "attendance", "calendar-check"),
    ("Fees", "fees", "cash-stack"),
    ("Question bank", "question_bank", "patch-question"),
    ("Question papers", "paper_list", "file-earmark-text"),
    ("Results", "results", "award"),
    ("Feedback", "feedback", "chat-square-text"),
    ("Reports", "reports", "bar-chart"),
    ("How it works", "how_it_works", "play-circle"),
]
STUDENT_PAGES = [
    ("Dashboard", "student_dashboard", "grid-1x2"),
    ("Attendance", "my_attendance", "calendar-check"),
    ("Fees", "my_fees", "cash-stack"),
    ("Results", "my_results", "award"),
    ("Feedback", "my_feedback", "chat-square-text"),
    ("Profile", "profile", "person"),
]


def build_navigation(pages: list[tuple[str, str, str]], path: str) -> list[dict]:
    items = []
    for label, url_name, icon in pages:
        try:
            url = reverse(url_name)
        except NoReverseMatch:
            url = ""  # the page belongs to a later phase, so the sidebar shows it without a link
        items.append({"label": label, "url": url, "icon": icon, "active": False})

    # Every page starts with the dashboard's URL, so the longest match is the right one.
    matches = [item for item in items if item["url"] and path.startswith(item["url"])]
    if matches:
        best = max(matches, key=lambda item: len(item["url"]))
        best["active"] = best is not items[0] or path == best["url"]
    return items


def navigation(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"nav_items": []}
    pages = ADMIN_PAGES if user.user_type == User.Type.ADMIN else STUDENT_PAGES
    return {"nav_items": build_navigation(pages, request.path)}
